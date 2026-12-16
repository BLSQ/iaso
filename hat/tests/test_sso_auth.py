import base64
import copy
import json
import logging

from unittest.mock import patch

from allauth.socialaccount.models import SocialAccount
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework_simplejwt.tokens import AccessToken

from hat.sso_views import ExtraData, SSOBaseAdapter, SSOCallbackView
from iaso import models as m
from iaso.models.tenant_users import UserCreationData, UsernameAlreadyExistsError
from iaso.test import APITestCase


User = get_user_model()


def make_test_token(app_id="test-client-id", tenant_id="test-tenant"):
    """Build a fake (unsigned) JWT whose payload carries the given ``appid`` and ``tid``.

    ``complete_login`` only decodes the payload to check the ``appid`` and ``tid`` claims;
    it does not verify the signature (the Graph userinfo call, which is mocked in these
    tests, is what proves authenticity), so an unsigned token is enough for testing.
    """

    def _b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    header = _b64({"alg": "none", "typ": "JWT"})
    payload = _b64({"appid": app_id, "tid": tenant_id})
    return f"{header}.{payload}.sig"


# Self-contained SSO config for the tests. It is injected via ``override_settings``
# together with a dedicated ``ROOT_URLCONF`` (see ``plugins/sso/tests/urls.py``) so the
# provider URLs are registered even when SSO is not configured in the environment (e.g. CI).
# ``account_id`` is set dynamically in ``setUp`` from the account created in
# ``setUpTestData``, since its real pk isn't stable across ``--keepdb`` runs.
SSO_TEST_CONFIG = {
    "who": {
        "name": "WHO",
        "client_id": "test-client-id",
        "tenant_id": "test-tenant",
        "client_secret": "test-secret",
        "authorize_url": "https://login.microsoftonline.com/test-tenant/oauth2/v2.0/authorize",
        "token_url": "https://login.microsoftonline.com/test-tenant/oauth2/v2.0/token",
        "userinfo_url": "https://graph.microsoft.com/oidc/userinfo",
        "login_path": "polio/login/",
        "callback_path": "polio/login/callback/",
        "token_path": "polio/token/",
        "email_recipients_new_account": [],
    },
}


@override_settings(ROOT_URLCONF="hat.tests.urls")
class SSOAuthTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account, cls.data_source, cls.version, cls.project = cls.create_account_datasource_version_project(
            source_name="Data source", account_name="Account", project_name="Project", app_id="test_app_id"
        )

    def setUp(self):
        super().setUp()
        config = copy.deepcopy(SSO_TEST_CONFIG)
        config["who"]["account_id"] = self.account.id
        override = override_settings(SSO_PROVIDERS=config)
        override.enable()
        self.addCleanup(override.disable)

    @patch("requests.get")
    def test_complete_login_ok(self, mock_get):
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(User.objects.count(), 1)
        new_user = User.objects.get(email="jane@who.int")
        self.assertEqual(new_user.username, "jane@who.int")
        self.assertEqual(new_user.first_name, "Jane")
        self.assertEqual(new_user.last_name, "Doe")

        new_profile = m.Profile.objects.get(user=new_user)
        self.assertEqual(new_profile.account, self.account)

        new_social_account = SocialAccount.objects.get(uid="abc-123-def")
        self.assertEqual(new_social_account.provider, "who")
        self.assertEqual(new_social_account.extra_data, extra_data)
        self.assertEqual(new_social_account.user, new_user)

    @patch("requests.get")
    def test_complete_login_existing_user(self, mock_get):
        """When a user with the same email already exists in the account, link to that user."""
        existing_user = self.create_user_with_profile(
            username="jane@who.int", email="jane@who.int", account=self.account
        )

        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        # Should not create a new user, but link the social account to the existing one
        social_account = SocialAccount.objects.get(uid="abc-123-def")
        self.assertEqual(social_account.user, existing_user)

    @patch("requests.get")
    def test_token_missing(self, mock_get):
        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}",
            format="json",
            data={},
        )
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(data["message"], "missing token")

    @patch("requests.get")
    def test_complete_login_wrong_app_id(self, mock_get):
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            "/polio/token/?app_id=wrong_app_id&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            data,
            {"details": "Invalid app id", "message": "Invalid app id", "result": "error"},
        )
        # Nothing should be provisioned for an invalid app id.
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(m.Profile.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)

    @override_settings(
        SSO_PROVIDERS={
            "who": {
                "name": "WHO",
                "client_id": "test-client-id",
                "tenant_id": "test-tenant",
                "client_secret": "test-secret",
                "authorize_url": "https://login.microsoftonline.com/test-tenant/oauth2/v2.0/authorize",
                "token_url": "https://login.microsoftonline.com/test-tenant/oauth2/v2.0/token",
                "userinfo_url": "https://graph.microsoft.com/oidc/userinfo",
                "login_path": "polio/login/",
                "callback_path": "polio/login/callback/",
                "token_path": "polio/token/",
                "account_id": 100000,
                "email_recipients_new_account": [],
            },
        }
    )
    @patch("requests.get")
    def test_complete_login_wrong_account_in_settings(self, mock_get):
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            "/polio/token/",
            format="json",
            data={"token": make_test_token()},
        )
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            data,
            {
                "details": "Invalid configuration. Please contact the administrator",
                "message": "Invalid configuration. Please contact the administrator",
                "result": "error",
            },
        )
        # Nothing should be provisioned when the account is misconfigured.
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(m.Profile.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)

    @patch("requests.get")
    def test_complete_login_wrong_token_app_id(self, mock_get):
        """A token issued for a different Azure app registration is rejected with 401."""
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token(app_id="some-other-app")},
        )
        data = self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(data["message"], "Token was not issued for this application")
        # Nothing is provisioned for a token that was not issued for our app.
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)

    @patch("requests.get")
    def test_complete_login_wrong_token_tenant(self, mock_get):
        """A token with the right appid but from a different tenant is rejected with 401.

        This is the nOAuth guard: even a token carrying our own appid must originate from
        our configured tenant, otherwise an attacker could forge an email in their own tenant.
        """
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token(app_id="test-client-id", tenant_id="attacker-tenant")},
        )
        data = self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(data["message"], "Token was not issued for this application")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)

    @patch("requests.get")
    def test_complete_login_malformed_token(self, mock_get):
        """A token that is not a decodable JWT is rejected with 401."""
        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": "not-a-jwt"},
        )
        data = self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(data["message"], "Token was not issued for this application")
        self.assertEqual(SocialAccount.objects.count(), 0)

    @patch("requests.get")
    def test_complete_login_multiple_users_same_email(self, mock_get):
        """When several users share the email in the account, login fails instead of picking one."""
        self.create_user_with_profile(username="jane1", email="jane@who.int", account=self.account)
        self.create_user_with_profile(username="jane2", email="jane@who.int", account=self.account)

        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        data = self.assertJSONResponse(response, status.HTTP_409_CONFLICT)
        self.assertEqual(data["message"], "Could not log you in. Please contact the administrator")
        # Ambiguous match must not create a social account or log anyone in.
        self.assertEqual(SocialAccount.objects.count(), 0)

    @patch("requests.get")
    def test_complete_login_multiple_unlinked_users_across_accounts(self, mock_get):
        """Fail when the email maps to unlinked users in more than one account."""
        other_account, _, _, _ = self.create_account_datasource_version_project(
            source_name="Other source", account_name="Other account", project_name="Other project", app_id="other_app"
        )
        self.create_user_with_profile(username="jane_who", email="jane@who.int", account=self.account)
        self.create_user_with_profile(username="jane_other", email="jane@who.int", account=other_account)

        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        data = self.assertJSONResponse(response, status.HTTP_409_CONFLICT)
        self.assertEqual(data["message"], "Could not log you in. Please contact the administrator")
        self.assertEqual(SocialAccount.objects.count(), 0)

    @patch("requests.get")
    def test_complete_login_tenant_user_resolves_to_main_user(self, mock_get):
        """A tenant user (same email across accounts) resolves to their main_user, not a failure."""
        other_account, _, _, _ = self.create_account_datasource_version_project(
            source_name="Other source", account_name="Other account", project_name="Other project", app_id="other_app"
        )
        # jane starts in self.account...
        self.create_user_with_profile(username="jane@who.int", email="jane@who.int", account=self.account)
        # ...and is added to a second account, turning her into a tenant user (main_user + account_users).
        _, main_user, account_user_other = m.TenantUser.objects.create_user_or_tenant_user(
            data=UserCreationData(
                username="jane@who.int",
                email="jane@who.int",
                first_name="Jane",
                last_name="Doe",
                account=other_account,
            ),
            allow_link=True,
        )
        m.Profile.objects.create(account=other_account, user=account_user_other)

        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        # The social account links to the tenant main_user, not one of the account users.
        social_account = SocialAccount.objects.get(uid="abc-123-def")
        self.assertEqual(social_account.user, main_user)

    @patch("requests.get")
    def test_complete_login_links_user_of_another_account(self, mock_get):
        """A user of another account logging in through SSO is linked to this account (multi-account)."""
        other_account, _, _, _ = self.create_account_datasource_version_project(
            source_name="France source", account_name="France", project_name="France project", app_id="france_app"
        )
        self.create_user_with_profile(username="jane@who.int", email="jane@who.int", account=other_account)

        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_get.return_value.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )

        self.assertEqual(response.status_code, 200)
        main_user = User.objects.get(username="jane@who.int")
        self.assertCountEqual(
            main_user.tenant_users.values_list("account_user__iaso_profile__account", flat=True),
            [other_account.pk, self.account.pk],
        )

    @patch("requests.get")
    def test_complete_login_never_links_superuser(self, mock_get):
        """An SSO email equal to the username of a superuser without profile must not log into that superuser."""
        superuser = User.objects.create(username="admin@who.int", email="admin@who.int", is_superuser=True)
        superuser.set_password("admin_password")
        superuser.save()

        extra_data: ExtraData = {
            "email": "admin@who.int",
            "sub": "abc-123-def",
            "given_name": "Admin",
            "family_name": "Belgium",
        }
        mock_get.return_value.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(SocialAccount.objects.count(), 0)
        self.assertFalse(m.TenantUser.objects.exists())
        superuser.refresh_from_db()
        self.assertTrue(superuser.check_password("admin_password"))

    @patch.object(SSOBaseAdapter, "complete_login", side_effect=UsernameAlreadyExistsError("Username already exists."))
    @patch.object(SSOBaseAdapter, "parse_token")
    @patch.object(SSOBaseAdapter, "get_access_token_data", return_value={})
    @patch.object(SSOCallbackView, "get_client")
    @patch.object(SSOBaseAdapter, "get_provider")
    def test_web_callback_refused_link_renders_error_page(
        self, _get_provider, _get_client, _get_token, _parse_token, _complete_login
    ):
        """A refused link on the web (browser) callback renders the SSO error page, not 500."""
        response = self.client.get("/polio/login/callback/?code=abc")

        self.assertEqual(response.status_code, 200)
        _complete_login.assert_called_once()

    def test_web_callback_cancelled_login_does_not_crash(self):
        """The provider's own 'user cancelled' error (?error=access_denied) must redirect
        cleanly, not 500.

        Regression test: allauth's render_authentication_error() reverses the URL name
        'socialaccount_login_cancelled' for this case, which this project never registered
        (it has its own login system, not allauth's account/socialaccount urls), causing a
        NoReverseMatch crash instead of a redirect.
        """
        # hat.tests.urls (see its docstring) only registers the SSO provider urls, not
        # the full app (e.g. no /login), so we only assert on the first redirect hop
        # here rather than following the chain all the way to the login page.
        response = self.client.get("/polio/login/callback/?error=access_denied")
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(response.url, reverse("socialaccount_login_cancelled"))

    def test_web_callback_error_page_renders_without_crashing(self):
        """Any other SSO error on the web (browser) callback must render a page, not 500.

        Regression test for a NoReverseMatch crash: allauth's default error page
        template chain references 'account_login'/'account_signup' etc., which this
        project never registers (it has its own login system, not allauth's). This
        made every SSO error page crash instead of showing a message. Using an error
        code other than the provider's cancelled-login one (?error=server_error)
        reaches the template-rendering branch without needing to mock the OAuth2
        token exchange.
        """
        response = self.client.get("/polio/login/callback/?error=server_error")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @patch("requests.get")
    def test_complete_login_returning_user(self, mock_get):
        """A user who already has a social account gets a JWT for that user, and its `extra_data` is refreshed."""
        existing_user = self.create_user_with_profile(
            username="jane@who.int", email="jane@who.int", account=self.account
        )
        SocialAccount.objects.create(
            provider="who", uid="abc-123-def", user=existing_user, extra_data={"email": "old@who.int"}
        )
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(SocialAccount.objects.count(), 1)
        social_account = SocialAccount.objects.get(uid="abc-123-def")
        self.assertEqual(social_account.extra_data, extra_data)
        access_token = AccessToken(data["access"])
        self.assertEqual(access_token["user_id"], existing_user.id)

    @patch("requests.get")
    def test_complete_login_username_taken_in_another_account(self, mock_get):
        """The email is the username of a user of another account: it becomes a tenant user (multi-account)."""
        other_account = m.Account.objects.create(name="Other account")
        self.create_user_with_profile(username="jane@who.int", email="foo@bar.com", account=other_account)
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(User.objects.count(), 3)
        main_user = User.objects.get(username="jane@who.int")
        other_account_user = User.objects.get(username="jane@who.int_other_account")
        account_user = User.objects.get(username="jane@who.int_account")
        self.assertFalse(hasattr(main_user, "iaso_profile"))
        self.assertEqual(other_account_user.iaso_profile.account, other_account)
        self.assertEqual(account_user.iaso_profile.account, self.account)
        self.assertEqual(m.TenantUser.objects.filter(main_user=main_user).count(), 2)

        social_account = SocialAccount.objects.get(uid="abc-123-def")
        self.assertEqual(social_account.user, account_user)

    @patch("requests.get")
    def test_complete_login_username_taken_in_same_account(self, mock_get):
        """The email is the username of another user (other email) of the same account: the login fails."""
        self.create_user_with_profile(username="jane@who.int", email="foo@bar.com", account=self.account)
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        response = self.client.post(
            f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
            format="json",
            data={"token": make_test_token()},
        )
        data = self.assertJSONResponse(response, status.HTTP_409_CONFLICT)
        self.assertEqual(data["message"], "Username already exists for this account.")
        self.assertEqual(SocialAccount.objects.count(), 0)

    @patch("requests.get")
    def test_complete_login_new_user_notifies_recipients(self, mock_get):
        """A new user triggers one email per configured recipient (blank entries are skipped)."""
        config = copy.deepcopy(SSO_TEST_CONFIG)
        config["who"]["account_id"] = self.account.id
        config["who"]["email_recipients_new_account"] = ["admin1@example.com", " admin2@example.com ", ""]
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with override_settings(SSO_PROVIDERS=config):
            response = self.client.post(
                f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={"token": make_test_token()},
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        recipients = [email.to for email in mail.outbox]
        self.assertEqual(recipients, [["admin1@example.com"], ["admin2@example.com"]])
        self.assertIn("jane@who.int", mail.outbox[0].subject)
        self.assertIn("jane@who.int", mail.outbox[0].body)

    @patch("requests.get")
    def test_complete_login_new_user_without_recipients(self, mock_get):
        """Without recipients, no email is sent and a warning is logged."""
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, logging.CRITICAL)
        extra_data: ExtraData = {
            "email": "jane@who.int",
            "sub": "abc-123-def",
            "given_name": "Jane",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with self.assertLogs("hat.sso_views", level="WARNING") as logs:
            response = self.client.post(
                f"/polio/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={"token": make_test_token()},
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(mail.outbox, [])
        self.assertIn("not sending new account mail", logs.output[0])


@override_settings(SSO_PROVIDERS={})
class SocialAccountCancelledUrlTestCase(APITestCase):
    def test_cancelled_url_registered_when_sso_providers_empty(self):
        """WFP is configured via WFP_AUTH_CLIENT_ID, not SSO_PROVIDERS.

        Cancelling a WFP login still goes through allauth's render_authentication_error(),
        which reverses socialaccount_login_cancelled. That name must exist even when
        SSO_PROVIDERS is empty (WFP-only deployments).
        """
        from hat.urls import get_sso_urlpatterns

        names = [getattr(pattern, "name", None) for pattern in get_sso_urlpatterns()]
        self.assertIn("socialaccount_login_cancelled", names)
