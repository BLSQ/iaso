from __future__ import annotations

import jwt

from django.test import override_settings
from rest_framework import status
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from iaso import models as m
from iaso.test import APITestCase, AuthTokenTestCaseMixin


OLD_KEY = "old-secret-key-for-tests-0123456789abcdef0123456789abcdef0123456789"
OLDER_KEY = "older-secret-key-for-tests-0123456789abcdef0123456789abcdef0123456789"
UNKNOWN_KEY = "unknown-secret-key-for-tests-0123456789abcdef0123456789abcdef0123456789"
ME_URL = "/api/profiles/me/"
REFRESH_URL = "/api/token/refresh/"


class BlacklistedAccessTokenAPITestCase(APITestCase, AuthTokenTestCaseMixin):
    """Access tokens on API endpoints: current and fallback signing keys, blacklisted jtis."""

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account name")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        super().setUp()
        self.token = AccessToken.for_user(self.user)

    def get_me(self, raw_token: str):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")
        return self.client.get(ME_URL)

    def blacklist(self, token):
        m.BlacklistedAccessToken.objects.create(jti=token["jti"], user_id=self.user.id)

    def test_current_key_not_blacklisted_is_accepted(self):
        raw_token = str(self.token)
        response = self.get_me(raw_token)
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.user.id, data["user_id"])

    def test_current_key_blacklisted_is_refused(self):
        self.blacklist(self.token)
        raw_token = str(self.token)
        response = self.get_me(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_fallback_key_not_blacklisted_is_accepted(self):
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_me(raw_token)
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.user.id, data["user_id"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLDER_KEY, OLD_KEY])
    def test_any_fallback_key_is_accepted(self):
        raw_token = self.sign(self.token, OLDER_KEY)
        response = self.get_me(raw_token)
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.user.id, data["user_id"])

        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_me(raw_token)
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.user.id, data["user_id"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_fallback_key_blacklisted_is_refused(self):
        self.blacklist(self.token)
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_me(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[])
    def test_old_key_is_refused_without_fallback_keys(self):
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_me(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_unknown_key_is_refused(self):
        raw_token = self.sign(self.token, UNKNOWN_KEY)
        response = self.get_me(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_expired_token_signed_with_fallback_key_is_refused(self):
        self.token.payload["exp"] = self.token.payload["iat"] - 60
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_me(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_other_token_of_blacklisted_user_is_accepted(self):
        self.blacklist(self.token)
        other_token = AccessToken.for_user(self.user)
        raw_token = str(other_token)
        response = self.get_me(raw_token)
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.user.id, data["user_id"])

    def test_refresh_token_is_refused_as_access_token(self):
        refresh = RefreshToken.for_user(self.user)
        raw_token = str(refresh)
        response = self.get_me(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_inactive_user_with_valid_token_is_refused(self):
        self.user.is_active = False
        self.user.save()
        raw_token = str(self.token)
        response = self.get_me(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)


class RefreshTokenWithFallbackKeysAPITestCase(APITestCase, AuthTokenTestCaseMixin):
    """`/api/token/refresh/` accepts refresh tokens signed with a fallback key and issues tokens signed with the current key."""

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account name")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        super().setUp()
        self.refresh = RefreshToken.for_user(self.user)

    def post_refresh(self, raw_token: str):
        return self.client.post(REFRESH_URL, data={"refresh": raw_token}, format="json")

    def assert_signed_with_current_key_only(self, raw_token: str, old_key: str = OLD_KEY) -> dict:
        payload = self.decode_with(raw_token, api_settings.SIGNING_KEY)
        with self.assertRaises(jwt.InvalidSignatureError):
            self.decode_with(raw_token, old_key)
        return payload

    def test_current_key_is_accepted(self):
        raw_token = str(self.refresh)
        response = self.post_refresh(raw_token)
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        access = self.decode_with(data["access"], api_settings.SIGNING_KEY)
        new_refresh = self.decode_with(data["refresh"], api_settings.SIGNING_KEY)
        expected = {"access_user_id": str(self.user.id), "refresh_user_id": str(self.user.id)}
        result = {"access_user_id": access["user_id"], "refresh_user_id": new_refresh["user_id"]}
        self.assertEqual(expected, result)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_fallback_key_is_accepted_and_new_tokens_use_current_key(self):
        raw_token = self.sign(self.refresh, OLD_KEY)
        response = self.post_refresh(raw_token)
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        access = self.assert_signed_with_current_key_only(data["access"])
        new_refresh = self.assert_signed_with_current_key_only(data["refresh"])
        expected = {
            "access": {"user_id": str(self.user.id), "token_type": "access"},
            "refresh": {"user_id": str(self.user.id), "token_type": "refresh"},
        }
        result = {
            "access": {"user_id": access["user_id"], "token_type": access["token_type"]},
            "refresh": {"user_id": new_refresh["user_id"], "token_type": new_refresh["token_type"]},
        }
        self.assertEqual(expected, result)
        self.assertNotEqual(self.refresh["jti"], new_refresh["jti"])

        # The new access token works on the API.
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
        response = self.client.get(ME_URL)
        me = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.user.id, me["user_id"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLDER_KEY, OLD_KEY])
    def test_any_fallback_key_is_accepted(self):
        raw_token = self.sign(self.refresh, OLDER_KEY)
        response = self.post_refresh(raw_token)
        self.assertJSONResponse(response, status.HTTP_200_OK)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[])
    def test_old_key_is_refused_without_fallback_keys(self):
        raw_token = self.sign(self.refresh, OLD_KEY)
        response = self.post_refresh(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_unknown_key_is_refused(self):
        raw_token = self.sign(self.refresh, UNKNOWN_KEY)
        response = self.post_refresh(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_expired_refresh_token_signed_with_fallback_key_is_refused(self):
        self.refresh.payload["exp"] = self.refresh.payload["iat"] - 60
        raw_token = self.sign(self.refresh, OLD_KEY)
        response = self.post_refresh(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_access_token_is_refused_as_refresh_token(self):
        access = AccessToken.for_user(self.user)
        raw_token = str(access)
        response = self.post_refresh(raw_token)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_token_is_not_checked_against_the_blacklist(self):
        m.BlacklistedAccessToken.objects.create(jti=self.refresh["jti"], user_id=self.user.id)
        raw_token = str(self.refresh)
        response = self.post_refresh(raw_token)
        self.assertJSONResponse(response, status.HTTP_200_OK)


class TokenAuthLinkAPITestCase(APITestCase, AuthTokenTestCaseMixin):
    """`/api/token_auth/` (auto-login links sent by email) uses the same access token checks."""

    BASE_URL = "/api/token_auth/"

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account name")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        super().setUp()
        self.token = AccessToken.for_user(self.user)

    def get_link(self, raw_token: str):
        return self.client.get(self.BASE_URL, {"token": raw_token, "next": "/dashboard/"})

    def assert_logged_in(self, response):
        expected = {"status_code": status.HTTP_302_FOUND, "location": "/dashboard/", "user_id": self.user.id}
        result = {
            "status_code": response.status_code,
            "location": response["Location"],
            "user_id": int(self.client.session["_auth_user_id"]),
        }
        self.assertEqual(expected, result)

    def assert_refused(self, response):
        self.assertEqual(status.HTTP_401_UNAUTHORIZED, response.status_code)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_current_key_logs_in(self):
        raw_token = str(self.token)
        response = self.get_link(raw_token)
        self.assert_logged_in(response)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_fallback_key_logs_in(self):
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_link(raw_token)
        self.assert_logged_in(response)

    def test_blacklisted_token_is_refused(self):
        m.BlacklistedAccessToken.objects.create(jti=self.token["jti"], user_id=self.user.id)
        raw_token = str(self.token)
        response = self.get_link(raw_token)
        self.assert_refused(response)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_blacklisted_token_signed_with_fallback_key_is_refused(self):
        m.BlacklistedAccessToken.objects.create(jti=self.token["jti"], user_id=self.user.id)
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_link(raw_token)
        self.assert_refused(response)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[])
    def test_old_key_is_refused_without_fallback_keys(self):
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.get_link(raw_token)
        self.assert_refused(response)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_unknown_key_is_refused(self):
        raw_token = self.sign(self.token, UNKNOWN_KEY)
        response = self.get_link(raw_token)
        self.assert_refused(response)

    def test_malformed_token_is_refused(self):
        response = self.get_link("not-a-jwt")
        self.assert_refused(response)

    def test_missing_token_is_a_bad_request(self):
        response = self.client.get(self.BASE_URL, {"next": "/dashboard/"})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)


class FormUploadAPITestCase(APITestCase, AuthTokenTestCaseMixin):
    """`/sync/form_upload/` can be called anonymously, uses the access token to find the user, refuses blacklisted ones."""

    BASE_URL = "/sync/form_upload/"
    FILE_NAME = "land_speeder.xml"

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account name")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        super().setUp()
        self.token = AccessToken.for_user(self.user)

    def upload(self, authorization: str | None = None):
        if authorization:
            self.client.credentials(HTTP_AUTHORIZATION=authorization)
        with open(f"iaso/tests/fixtures/{self.FILE_NAME}") as fp:
            return self.client.post(self.BASE_URL, {"xml_submission_file": fp}, format="multipart")

    def assert_uploaded_by(self, response, user):
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        instance = m.Instance.objects.get(file_name=self.FILE_NAME)
        self.assertEqual(user, instance.created_by)

    def assert_refused(self, response):
        self.assertEqual(status.HTTP_401_UNAUTHORIZED, response.status_code)
        self.assertFalse(m.Instance.objects.filter(file_name=self.FILE_NAME).exists())

    def test_anonymous_upload(self):
        response = self.upload()
        self.assert_uploaded_by(response, None)

    def test_current_key_sets_the_user(self):
        raw_token = str(self.token)
        response = self.upload(f"Bearer {raw_token}")
        self.assert_uploaded_by(response, self.user)

    def test_non_bearer_header_is_anonymous(self):
        raw_token = str(self.token)
        response = self.upload(f"Token: {raw_token}")
        self.assert_uploaded_by(response, None)

    def test_bearer_without_token_is_anonymous(self):
        response = self.upload("Bearer")
        self.assert_uploaded_by(response, None)

    def test_bearer_with_extra_values_is_anonymous(self):
        raw_token = str(self.token)
        response = self.upload(f"Bearer {raw_token} extra")
        self.assert_uploaded_by(response, None)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_fallback_key_sets_the_user(self):
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.upload(f"Bearer {raw_token}")
        self.assert_uploaded_by(response, self.user)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[])
    def test_old_key_without_fallback_keys_is_anonymous(self):
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.upload(f"Bearer {raw_token}")
        self.assert_uploaded_by(response, None)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_unknown_key_is_anonymous(self):
        raw_token = self.sign(self.token, UNKNOWN_KEY)
        response = self.upload(f"Bearer {raw_token}")
        self.assert_uploaded_by(response, None)

    def test_malformed_token_is_anonymous(self):
        response = self.upload("Bearer not-a-jwt")
        self.assert_uploaded_by(response, None)

    def test_valid_refresh_token_is_anonymous(self):
        """Only access tokens identify the user (before, the token type wasn't checked and refresh tokens worked)."""
        refresh = RefreshToken.for_user(self.user)
        raw_token = str(refresh)
        response = self.upload(f"Bearer {raw_token}")
        self.assert_uploaded_by(response, None)

    def test_token_of_deleted_user_is_anonymous(self):
        other_user = self.create_user_with_profile(username="other", account=self.account)
        other_token = AccessToken.for_user(other_user)
        raw_token = str(other_token)
        other_user.delete()
        response = self.upload(f"Bearer {raw_token}")
        self.assert_uploaded_by(response, None)

    def test_blacklisted_token_is_refused(self):
        m.BlacklistedAccessToken.objects.create(jti=self.token["jti"], user_id=self.user.id)
        raw_token = str(self.token)
        response = self.upload(f"Bearer {raw_token}")
        self.assert_refused(response)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_blacklisted_token_signed_with_fallback_key_is_refused(self):
        m.BlacklistedAccessToken.objects.create(jti=self.token["jti"], user_id=self.user.id)
        raw_token = self.sign(self.token, OLD_KEY)
        response = self.upload(f"Bearer {raw_token}")
        self.assert_refused(response)
