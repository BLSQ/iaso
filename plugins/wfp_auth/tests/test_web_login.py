from unittest.mock import patch

import responses

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers import registry
from django.contrib import auth
from django.contrib.auth import get_user_model
from django.http import HttpRequest
from django.test import override_settings
from django.urls import reverse
from rest_framework import status

from hat.tests.test_sso_web_login import parse_query, pkce_challenge
from iaso.test import APITestCase
from plugins.wfp_auth.provider import WFPProvider
from plugins.wfp_auth.views import WFP2Adapter


User = get_user_model()

CIAM_URL = "https://ciam.test/oauth2"

# allauth reads the client id and PKCE setting from `SOCIALACCOUNT_PROVIDERS`, only set in `hat/settings.py` when
# `WFP_AUTH_CLIENT_ID` is (not in CI).
SOCIALACCOUNT_TEST_CONFIG = {
    "wfp": {
        "APP": {"client_id": "test-wfp-client", "secret": None},
        "OAUTH_PKCE_ENABLED": True,
    },
}

JOHN = {"email": "john@doe.com", "sub": "john@doe.com", "given_name": "John", "family_name": "Doe"}


@override_settings(SOCIALACCOUNT_PROVIDERS=SOCIALACCOUNT_TEST_CONFIG)
class WFPWebLoginTestCase(APITestCase):
    """Web (browser) login through the WFP provider: login view → CIAM → callback.

    Unlike `WFPAuthTestCase` (mobile `/token/` endpoint), these tests go through the token exchange, PKCE and the
    session. CIAM's token and userinfo endpoints are mocked with `responses`, at the transport level.
    """

    @classmethod
    def setUpTestData(cls):
        cls.account, cls.data_source, cls.version, cls.project = cls.create_account_datasource_version_project(
            source_name="Data source", account_name="Account", project_name="Project", app_id="test_app_id"
        )

    def setUp(self):
        super().setUp()
        # `WFP2Adapter` reads its settings and builds its endpoint URLs at import, from `SOCIALACCOUNT_PROVIDERS`.
        adapter_patch = patch.multiple(
            WFP2Adapter,
            settings={"IASO_ACCOUNT_NAME": "Account", "EMAIL_RECIPIENTS_NEW_ACCOUNT": []},
            authorize_url=f"{CIAM_URL}/authorize",
            access_token_url=f"{CIAM_URL}/token",
            profile_url=f"{CIAM_URL}/userinfo",
        )
        adapter_patch.start()
        self.addCleanup(adapter_patch.stop)

        # Registered by allauth only when `plugins.wfp_auth` is an installed app.
        registry.load()
        registry_patch = patch.dict(registry.provider_map, {"wfp": WFPProvider})
        registry_patch.start()
        self.addCleanup(registry_patch.stop)

        self.callback_url = f"http://testserver{reverse('wfp_callback')}"
        self.http_mock = responses.RequestsMock(assert_all_requests_are_fired=False)
        self.http_mock.start()
        self.addCleanup(self.http_mock.stop)
        self.addCleanup(self.http_mock.reset)

    def start_login(self) -> dict:
        """POST the login view, return the query parameters of the redirect to CIAM."""
        response = self.client.post(reverse("wfp_login"))
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        _, _, query = response.url.partition("?")
        return parse_query(query)

    def mock_ciam(
        self,
        extra_data: dict,
        token_status=status.HTTP_200_OK,
        userinfo_status=status.HTTP_200_OK,
    ):
        """Mock CIAM's token and userinfo endpoints."""
        token_payload = {"access_token": "test-access-token", "token_type": "Bearer", "expires_in": 3600}
        if token_status != status.HTTP_200_OK:
            token_payload = {"error": "invalid_grant"}
        self.http_mock.add(responses.POST, f"{CIAM_URL}/token", json=token_payload, status=token_status)
        self.http_mock.add(responses.GET, f"{CIAM_URL}/userinfo", json=extra_data, status=userinfo_status)

    def complete_login(self, auth_params: dict):
        """GET the callback like CIAM redirects the browser after a successful sign-in."""
        return self.client.get(reverse("wfp_callback"), {"code": "test-code", "state": auth_params["state"]})

    def get_session_user(self):
        """The user of the test client's session, as Django resolves it on the next request.

        `auth.get_user()` also checks the password hash stored in the session at login, and flushes the
        session when it no longer matches (what logs users out).
        """
        request = HttpRequest()
        request.session = self.client.session
        return auth.get_user(request)

    def test_login_redirects_to_ciam(self):
        response = self.client.post(reverse("wfp_login"))

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        authorize_url, _, query = response.url.partition("?")
        params = parse_query(query)
        self.assertEqual(authorize_url, f"{CIAM_URL}/authorize")
        self.assertEqual(params["client_id"], "test-wfp-client")
        self.assertEqual(params["redirect_uri"], self.callback_url)
        scopes = set(params["scope"].split())
        self.assertEqual(scopes, {"openid", "profile", "email"})
        self.assertEqual(params["response_type"], "code")
        self.assertEqual(params["code_challenge_method"], "S256")
        self.assertIn("code_challenge", params)
        self.assertIn("state", params)

    def test_login_new_user(self):
        """A first login creates the user, its profile and social account, and keeps the user logged in."""
        auth_params = self.start_login()
        self.mock_ciam(JOHN)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(response.url, "/")

        self.assertEqual(User.objects.count(), 1)
        new_user = User.objects.get(email="john@doe.com")
        self.assertEqual(new_user.username, "john@doe.com")
        self.assertEqual(new_user.first_name, "John")
        self.assertEqual(new_user.last_name, "Doe")
        self.assertFalse(new_user.has_usable_password())
        # No `app_id` on the web flow: the account comes from `IASO_ACCOUNT_NAME`.
        self.assertEqual(new_user.iaso_profile.account, self.account)

        social_account = SocialAccount.objects.get(provider="wfp")
        # No `app_id` on the web flow: the uid isn't prefixed with `<app_id>_`.
        self.assertEqual(social_account.uid, "john@doe.com")
        self.assertEqual(social_account.extra_data, JOHN)
        self.assertEqual(social_account.user, new_user)

        token_request = parse_query(self.http_mock.calls[0].request.body)
        self.assertEqual(token_request["grant_type"], "authorization_code")
        self.assertEqual(token_request["code"], "test-code")
        self.assertEqual(token_request["redirect_uri"], self.callback_url)
        self.assertEqual(token_request["client_id"], "test-wfp-client")
        # Public client: PKCE replaces the client secret.
        self.assertNotIn("client_secret", token_request)
        challenge = pkce_challenge(token_request["code_verifier"])
        self.assertEqual(challenge, auth_params["code_challenge"])

        userinfo_request = self.http_mock.calls[1].request
        self.assertEqual(userinfo_request.headers["Authorization"], "Bearer test-access-token")

        # Regression test: the first login used to log the new user out on the next request.
        session_user = self.get_session_user()
        self.assertEqual(session_user.pk, new_user.pk)

    def test_login_existing_user_with_same_email(self):
        """A user of the account with the same email is linked to the social account, not duplicated."""
        existing_user = self.create_user_with_profile(username="john", email="john@doe.com", account=self.account)
        auth_params = self.start_login()
        self.mock_ciam(JOHN)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(User.objects.count(), 1)
        social_account = SocialAccount.objects.get(provider="wfp")
        self.assertEqual(social_account.user, existing_user)
        session_user = self.get_session_user()
        self.assertEqual(session_user.pk, existing_user.pk)

    def test_login_returning_user(self):
        """A user who already has a social account is logged in and its `extra_data` is refreshed."""
        existing_user = self.create_user_with_profile(username="john", email="john@doe.com", account=self.account)
        SocialAccount.objects.create(
            provider="wfp", uid="john@doe.com", user=existing_user, extra_data={"email": "old@doe.com"}
        )
        auth_params = self.start_login()
        self.mock_ciam(JOHN)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(SocialAccount.objects.count(), 1)
        social_account = SocialAccount.objects.get(provider="wfp")
        self.assertEqual(social_account.extra_data, JOHN)
        session_user = self.get_session_user()
        self.assertEqual(session_user.pk, existing_user.pk)

    def test_login_mixed_case_sub_and_email(self):
        """The `sub` (stored as the social account uid) and the email are lowercased."""
        auth_params = self.start_login()
        self.mock_ciam({**JOHN, "sub": "John@Doe.com", "email": "John@Doe.com"})

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        social_account = SocialAccount.objects.get(provider="wfp")
        self.assertEqual(social_account.uid, "john@doe.com")
        self.assertEqual(social_account.user.email, "john@doe.com")

    def test_login_token_endpoint_error(self):
        auth_params = self.start_login()
        self.mock_ciam(JOHN, token_status=status.HTTP_400_BAD_REQUEST)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(response, "socialaccount/authentication_error.html")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)
        session_user = self.get_session_user()
        self.assertFalse(session_user.is_authenticated)

    def test_login_userinfo_error(self):
        auth_params = self.start_login()
        self.mock_ciam({"error": "invalid_token"}, userinfo_status=status.HTTP_401_UNAUTHORIZED)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(response, "socialaccount/authentication_error.html")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)
        session_user = self.get_session_user()
        self.assertFalse(session_user.is_authenticated)


class WFPLoginPageTestCase(APITestCase):
    def test_login_page_shows_wfp_button(self):
        registry.load()
        with patch.dict(registry.provider_map, {"wfp": WFPProvider}, clear=True):
            response = self.client.get("/login/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, f'action="{reverse("wfp_login")}"')
