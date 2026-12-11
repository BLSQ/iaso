import jwt

from django.test import override_settings
from rest_framework_simplejwt.exceptions import TokenBackendError, TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken

from iaso.auth.tokens import (
    IasoAccessToken,
    IasoRefreshToken,
    IasoTokenRefreshSerializer,
    fallback_keys_token_backend,
)
from iaso.models import Account, BlacklistedAccessToken
from iaso.test import TestCase


OLD_KEY = "old-secret-key-for-tests"
OLDER_KEY = "older-secret-key-for-tests"
UNKNOWN_KEY = "unknown-secret-key-for-tests"


def sign(token, key: str) -> str:
    raw = jwt.encode(token.payload, key, algorithm="HS256")
    return raw.decode() if isinstance(raw, bytes) else raw  # PyJWT < 2 returns bytes


def decode_with(raw_token: str, key: str) -> dict:
    return jwt.decode(raw_token, key, algorithms=["HS256"])


class FallbackKeysTokenBackendTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = Account.objects.create(name="Account")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        self.payload = AccessToken.for_user(self.user).payload

    def test_decodes_token_signed_with_current_key(self):
        raw = jwt.encode(self.payload, api_settings.SIGNING_KEY, algorithm="HS256")
        payload = fallback_keys_token_backend.decode(raw)
        self.assertEqual(self.payload["jti"], payload["jti"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_decodes_token_signed_with_fallback_key(self):
        raw = jwt.encode(self.payload, OLD_KEY, algorithm="HS256")
        payload = fallback_keys_token_backend.decode(raw)
        self.assertEqual(self.payload["jti"], payload["jti"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLDER_KEY, OLD_KEY])
    def test_decodes_token_signed_with_any_fallback_key(self):
        raw = jwt.encode(self.payload, OLD_KEY, algorithm="HS256")
        payload = fallback_keys_token_backend.decode(raw)
        self.assertEqual(self.payload["jti"], payload["jti"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[])
    def test_refuses_token_signed_with_old_key_when_no_fallback_keys(self):
        raw = jwt.encode(self.payload, OLD_KEY, algorithm="HS256")
        with self.assertRaises(TokenBackendError):
            fallback_keys_token_backend.decode(raw)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_refuses_token_signed_with_unknown_key(self):
        raw = jwt.encode(self.payload, UNKNOWN_KEY, algorithm="HS256")
        with self.assertRaises(TokenBackendError):
            fallback_keys_token_backend.decode(raw)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_refuses_expired_token_signed_with_fallback_key(self):
        self.payload["exp"] = self.payload["iat"] - 60
        raw = jwt.encode(self.payload, OLD_KEY, algorithm="HS256")
        with self.assertRaises(TokenBackendError):
            fallback_keys_token_backend.decode(raw)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_encodes_with_current_key(self):
        raw = fallback_keys_token_backend.encode(self.payload)
        payload = decode_with(raw, api_settings.SIGNING_KEY)
        self.assertEqual(self.payload["jti"], payload["jti"])
        with self.assertRaises(jwt.InvalidSignatureError):
            decode_with(raw, OLD_KEY)

    def test_reads_fallback_keys_from_settings_each_time(self):
        raw = jwt.encode(self.payload, OLD_KEY, algorithm="HS256")
        with self.assertRaises(TokenBackendError):
            fallback_keys_token_backend.decode(raw)
        with self.settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY]):
            payload = fallback_keys_token_backend.decode(raw)
            self.assertEqual(self.payload["jti"], payload["jti"])


class IasoAccessTokenTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = Account.objects.create(name="Account")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        self.token = AccessToken.for_user(self.user)
        self.jti = self.token["jti"]

    def test_accepts_token_signed_with_current_key(self):
        raw_token = str(self.token)
        token = IasoAccessToken(raw_token)
        self.assertEqual(self.jti, token["jti"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_accepts_token_signed_with_fallback_key(self):
        raw_token = sign(self.token, OLD_KEY)
        token = IasoAccessToken(raw_token)
        self.assertEqual(self.jti, token["jti"])

    def test_refuses_blacklisted_token_signed_with_current_key(self):
        BlacklistedAccessToken.objects.create(jti=self.jti, user_id=self.user.id)
        raw_token = str(self.token)
        with self.assertRaisesMessage(TokenError, "Token is blacklisted"):
            IasoAccessToken(raw_token)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_refuses_blacklisted_token_signed_with_fallback_key(self):
        BlacklistedAccessToken.objects.create(jti=self.jti, user_id=self.user.id)
        raw_token = sign(self.token, OLD_KEY)
        with self.assertRaisesMessage(TokenError, "Token is blacklisted"):
            IasoAccessToken(raw_token)

    def test_blacklisting_a_token_does_not_affect_other_tokens_of_the_same_user(self):
        BlacklistedAccessToken.objects.create(jti=self.jti, user_id=self.user.id)
        other_token = AccessToken.for_user(self.user)
        raw_token = str(other_token)
        token = IasoAccessToken(raw_token)
        self.assertEqual(other_token["jti"], token["jti"])

    def test_does_not_query_blacklist_for_invalid_token(self):
        raw_token = sign(self.token, UNKNOWN_KEY)
        with self.assertNumQueries(0), self.assertRaises(TokenError):
            IasoAccessToken(raw_token)

    def test_checks_blacklist_with_one_query(self):
        raw_token = str(self.token)
        with self.assertNumQueries(1):
            IasoAccessToken(raw_token)

    def test_refuses_refresh_token(self):
        refresh = IasoRefreshToken.for_user(self.user)
        raw_token = str(refresh)
        with self.assertRaisesMessage(TokenError, "Token has wrong type"):
            IasoAccessToken(raw_token)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_new_token_is_signed_with_current_key(self):
        token = IasoAccessToken.for_user(self.user)
        raw = str(token)
        decode_with(raw, api_settings.SIGNING_KEY)
        with self.assertRaises(jwt.InvalidSignatureError):
            decode_with(raw, OLD_KEY)


class IasoRefreshTokenTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = Account.objects.create(name="Account")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        self.refresh = IasoRefreshToken.for_user(self.user)

    def test_accepts_token_signed_with_current_key(self):
        raw_token = str(self.refresh)
        token = IasoRefreshToken(raw_token)
        self.assertEqual(self.refresh["jti"], token["jti"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_accepts_token_signed_with_fallback_key(self):
        raw_token = sign(self.refresh, OLD_KEY)
        token = IasoRefreshToken(raw_token)
        self.assertEqual(self.refresh["jti"], token["jti"])

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_refuses_token_signed_with_unknown_key(self):
        raw_token = sign(self.refresh, UNKNOWN_KEY)
        with self.assertRaises(TokenError):
            IasoRefreshToken(raw_token)

    def test_is_not_checked_against_the_access_token_blacklist(self):
        BlacklistedAccessToken.objects.create(jti=self.refresh["jti"], user_id=self.user.id)
        raw_token = str(self.refresh)
        token = IasoRefreshToken(raw_token)
        self.assertEqual(self.refresh["jti"], token["jti"])

    def test_access_token_class_checks_the_blacklist(self):
        self.assertIs(IasoRefreshToken.access_token_class, IasoAccessToken)


class IasoTokenRefreshSerializerTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = Account.objects.create(name="Account")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    @override_settings(JWT_SECRET_KEY_FALLBACKS=[OLD_KEY])
    def test_refresh_token_signed_with_fallback_key_gives_tokens_signed_with_current_key(self):
        refresh = IasoRefreshToken.for_user(self.user)
        raw_token = sign(refresh, OLD_KEY)
        serializer = IasoTokenRefreshSerializer(data={"refresh": raw_token})
        is_valid = serializer.is_valid()
        self.assertTrue(is_valid, serializer.errors)

        access = decode_with(serializer.validated_data["access"], api_settings.SIGNING_KEY)
        new_refresh = decode_with(serializer.validated_data["refresh"], api_settings.SIGNING_KEY)
        expected = {"access_user_id": self.user.id, "refresh_user_id": self.user.id}
        result = {"access_user_id": access["user_id"], "refresh_user_id": new_refresh["user_id"]}
        self.assertEqual(expected, result)
        self.assertNotEqual(refresh["jti"], new_refresh["jti"])

    def test_refresh_token_signed_with_old_key_is_refused_without_fallback_keys(self):
        refresh = IasoRefreshToken.for_user(self.user)
        raw_token = sign(refresh, OLD_KEY)
        serializer = IasoTokenRefreshSerializer(data={"refresh": raw_token})
        with self.assertRaises(TokenError):
            serializer.is_valid()
