import base64
import copy
import hashlib

from unittest.mock import patch
from urllib.parse import parse_qs

import responses

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers import registry
from django.contrib import auth
from django.contrib.auth import get_user_model
from django.http import HttpRequest
from django.test import override_settings
from django.urls import reverse
from rest_framework import status

from hat.provider import get_provider_class
from hat.sso_views import get_adapter_class
from hat.tests.test_sso_auth import SSO_TEST_CONFIG, make_test_token
from iaso.test import APITestCase


User = get_user_model()

# allauth reads the client id, secret, PKCE and scope settings from `SOCIALACCOUNT_PROVIDERS` (derived from
# `SSO_PROVIDERS` in `hat/settings.py` at startup, so empty outside SSO deployments, e.g. in CI).
SOCIALACCOUNT_TEST_CONFIG = {
    "who": {
        "APP": {"client_id": "test-client-id", "secret": "test-secret"},
        "OAUTH_PKCE_ENABLED": True,
        "SCOPE": ["openid", "profile", "email"],
    },
}

CALLBACK_URL = "http://testserver/polio/login/callback/"

JANE = {"email": "jane@who.int", "sub": "abc-123-def", "given_name": "Jane", "family_name": "Doe"}


def parse_query(query) -> dict:
    """Parse a query string or a form-encoded body into a dict of single values."""
    if isinstance(query, bytes):
        query = query.decode()
    return {key: values[0] for key, values in parse_qs(query).items()}


def pkce_challenge(code_verifier: str) -> str:
    """The S256 PKCE challenge of a verifier (RFC 7636)."""
    digest = hashlib.sha256(code_verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


@override_settings(ROOT_URLCONF="hat.tests.urls", SOCIALACCOUNT_PROVIDERS=SOCIALACCOUNT_TEST_CONFIG)
class SSOWebLoginTestCase(APITestCase):
    """Web (browser) login through the WHO provider: login view → provider → callback.

    Unlike `SSOAuthTestCase` (mobile `/token/` endpoint), these tests go through the token exchange, PKCE and the
    session. The provider's token and userinfo endpoints are mocked with `responses`, at the transport level, so
    the tests don't depend on how the views call `requests`.
    """

    @classmethod
    def setUpTestData(cls):
        cls.account, cls.data_source, cls.version, cls.project = cls.create_account_datasource_version_project(
            source_name="Data source", account_name="Account", project_name="Project", app_id="test_app_id"
        )

    def setUp(self):
        super().setUp()
        config = copy.deepcopy(SSO_TEST_CONFIG)
        config["who"]["account_id"] = self.account.id
        settings_override = override_settings(SSO_PROVIDERS=config)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

        # `hat.provider` builds its provider classes from `SSO_PROVIDERS` at import, so "who" isn't registered
        # outside SSO deployments (e.g. in CI).
        registry.load()
        registry_patch = patch.dict(registry.provider_map, {"who": get_provider_class("who")})
        registry_patch.start()
        self.addCleanup(registry_patch.stop)

        # The adapter class (with its endpoint URLs) is cached when the URLconf is built: mock the URLs it uses.
        self.adapter_class = get_adapter_class("who")
        self.http_mock = responses.RequestsMock(assert_all_requests_are_fired=False)
        self.http_mock.start()
        self.addCleanup(self.http_mock.stop)
        self.addCleanup(self.http_mock.reset)

    def start_login(self) -> dict:
        """POST the login view, return the query parameters of the redirect to the provider."""
        response = self.client.post(reverse("who_login"))
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        _, _, query = response.url.partition("?")
        return parse_query(query)

    def mock_provider(
        self,
        extra_data: dict,
        access_token=None,
        token_status=status.HTTP_200_OK,
        userinfo_status=status.HTTP_200_OK,
    ):
        """Mock the provider's token endpoint and the userinfo endpoint (Microsoft Graph)."""
        token_payload = {"access_token": access_token or make_test_token(), "token_type": "Bearer", "expires_in": 3600}
        if token_status != status.HTTP_200_OK:
            token_payload = {"error": "invalid_grant"}
        self.http_mock.add(responses.POST, self.adapter_class.access_token_url, json=token_payload, status=token_status)
        self.http_mock.add(responses.GET, self.adapter_class.profile_url, json=extra_data, status=userinfo_status)

    def complete_login(self, auth_params: dict):
        """GET the callback like the provider redirects the browser after a successful sign-in."""
        return self.client.get(reverse("who_callback"), {"code": "test-code", "state": auth_params["state"]})

    def get_session_user(self):
        """The user of the test client's session, as Django resolves it on the next request.

        `auth.get_user()` also checks the password hash stored in the session at login, and flushes the
        session when it no longer matches (what logs users out).
        """
        request = HttpRequest()
        request.session = self.client.session
        return auth.get_user(request)

    def test_login_redirects_to_provider(self):
        response = self.client.post(reverse("who_login"))

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        authorize_url, _, query = response.url.partition("?")
        params = parse_query(query)
        self.assertEqual(authorize_url, self.adapter_class.authorize_url)
        self.assertEqual(params["client_id"], "test-client-id")
        self.assertEqual(params["redirect_uri"], CALLBACK_URL)
        scopes = set(params["scope"].split())
        self.assertEqual(scopes, {"openid", "profile", "email"})
        self.assertEqual(params["response_type"], "code")
        self.assertEqual(params["code_challenge_method"], "S256")
        self.assertIn("code_challenge", params)
        self.assertIn("state", params)

    def test_login_new_user(self):
        """A first login creates the user, its profile and social account, and keeps the user logged in."""
        auth_params = self.start_login()
        access_token = make_test_token()
        self.mock_provider(JANE, access_token=access_token)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(response.url, "/")

        self.assertEqual(User.objects.count(), 1)
        new_user = User.objects.get(email="jane@who.int")
        self.assertEqual(new_user.username, "jane@who.int")
        self.assertEqual(new_user.first_name, "Jane")
        self.assertEqual(new_user.last_name, "Doe")
        self.assertFalse(new_user.has_usable_password())
        # No `app_id` on the web flow: the account comes from the provider config.
        self.assertEqual(new_user.iaso_profile.account, self.account)

        social_account = SocialAccount.objects.get(provider="who")
        self.assertEqual(social_account.uid, "abc-123-def")
        self.assertEqual(social_account.extra_data, JANE)
        self.assertEqual(social_account.user, new_user)

        token_request = parse_query(self.http_mock.calls[0].request.body)
        self.assertEqual(token_request["grant_type"], "authorization_code")
        self.assertEqual(token_request["code"], "test-code")
        self.assertEqual(token_request["redirect_uri"], CALLBACK_URL)
        self.assertEqual(token_request["client_id"], "test-client-id")
        self.assertEqual(token_request["client_secret"], "test-secret")
        challenge = pkce_challenge(token_request["code_verifier"])
        self.assertEqual(challenge, auth_params["code_challenge"])

        userinfo_request = self.http_mock.calls[1].request
        self.assertEqual(userinfo_request.headers["Authorization"], f"Bearer {access_token}")

        # Regression test: the first login used to log the new user out on the next request.
        session_user = self.get_session_user()
        self.assertEqual(session_user.pk, new_user.pk)

    def test_login_existing_user_with_same_email(self):
        """A user of the account with the same email is linked to the social account, not duplicated."""
        existing_user = self.create_user_with_profile(username="jane", email="jane@who.int", account=self.account)
        auth_params = self.start_login()
        self.mock_provider(JANE)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(User.objects.count(), 1)
        social_account = SocialAccount.objects.get(provider="who")
        self.assertEqual(social_account.user, existing_user)
        session_user = self.get_session_user()
        self.assertEqual(session_user.pk, existing_user.pk)

    def test_login_returning_user(self):
        """A user who already has a social account is logged in and its `extra_data` is refreshed."""
        existing_user = self.create_user_with_profile(username="jane", email="jane@who.int", account=self.account)
        SocialAccount.objects.create(
            provider="who", uid="abc-123-def", user=existing_user, extra_data={"email": "old@who.int"}
        )
        auth_params = self.start_login()
        self.mock_provider(JANE)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(SocialAccount.objects.count(), 1)
        social_account = SocialAccount.objects.get(provider="who")
        self.assertEqual(social_account.extra_data, JANE)
        session_user = self.get_session_user()
        self.assertEqual(session_user.pk, existing_user.pk)

    def test_login_mixed_case_sub_and_email(self):
        """The `sub` (stored as the social account uid) and the email are lowercased."""
        auth_params = self.start_login()
        self.mock_provider({**JANE, "sub": "AbC-123-DeF", "email": "Jane@WHO.int"})

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        social_account = SocialAccount.objects.get(provider="who")
        self.assertEqual(social_account.uid, "abc-123-def")
        self.assertEqual(social_account.user.email, "jane@who.int")

    def test_login_token_endpoint_error(self):
        auth_params = self.start_login()
        self.mock_provider(JANE, token_status=status.HTTP_400_BAD_REQUEST)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(response, "socialaccount/authentication_error.html")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)
        session_user = self.get_session_user()
        self.assertFalse(session_user.is_authenticated)

    def test_login_userinfo_error(self):
        auth_params = self.start_login()
        self.mock_provider({"error": "invalid_token"}, userinfo_status=status.HTTP_401_UNAUTHORIZED)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(response, "socialaccount/authentication_error.html")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)
        session_user = self.get_session_user()
        self.assertFalse(session_user.is_authenticated)

    def test_login_token_for_another_app(self):
        auth_params = self.start_login()
        access_token = make_test_token(app_id="some-other-app")
        self.mock_provider(JANE, access_token=access_token)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(response, "socialaccount/authentication_error.html")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)
        # Rejected before calling userinfo: only the token request was made
        self.assertEqual(len(self.http_mock.calls), 1)
        session_user = self.get_session_user()
        self.assertFalse(session_user.is_authenticated)

    def test_login_token_from_another_tenant(self):
        auth_params = self.start_login()
        access_token = make_test_token(tenant_id="attacker-tenant")
        self.mock_provider(JANE, access_token=access_token)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(response, "socialaccount/authentication_error.html")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)
        # Rejected before calling userinfo: only the token request was made
        self.assertEqual(len(self.http_mock.calls), 1)
        session_user = self.get_session_user()
        self.assertFalse(session_user.is_authenticated)

    def test_login_multiple_users_with_same_email(self):
        """Several users of the account with the email: the login fails instead of picking one."""
        self.create_user_with_profile(username="jane1", email="jane@who.int", account=self.account)
        self.create_user_with_profile(username="jane2", email="jane@who.int", account=self.account)
        auth_params = self.start_login()
        self.mock_provider(JANE)

        response = self.complete_login(auth_params)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(response, "socialaccount/authentication_error.html")
        self.assertEqual(SocialAccount.objects.count(), 0)
        session_user = self.get_session_user()
        self.assertFalse(session_user.is_authenticated)


@override_settings(ROOT_URLCONF="hat.tests.urls_login")
class SSOLoginPageTestCase(APITestCase):
    """The login pages show one button per SSO provider (`_sso_providers()` in `hat/urls.py`)."""

    def setUp(self):
        super().setUp()
        settings_override = override_settings(SSO_PROVIDERS=copy.deepcopy(SSO_TEST_CONFIG))
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        registry.load()

    def test_login_page_shows_who_button(self):
        with patch.dict(registry.provider_map, {"who": get_provider_class("who")}, clear=True):
            response = self.client.get("/login/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, 'action="/polio/login/"')
        self.assertContains(response, "WHO")

    def test_login_page_without_sso_provider(self):
        with patch.dict(registry.provider_map, {}, clear=True):
            response = self.client.get("/login/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotContains(response, 'action="/polio/login/"')

    def test_disabled_password_login_page_shows_who_button(self):
        with patch.dict(registry.provider_map, {"who": get_provider_class("who")}, clear=True):
            response = self.client.get(reverse("test_disabled_password_login"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, 'action="/polio/login/"')
