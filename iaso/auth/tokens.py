"""JWT classes that accept tokens signed with a previous secret key and refuse blacklisted access tokens.

simplejwt verifies HS256 tokens with a single key (`SIMPLE_JWT["SIGNING_KEY"]`, which defaults to `SECRET_KEY`),
so rotating `SECRET_KEY` would invalidate every token handed out to the mobile app and scripts.
`JWT_SECRET_KEY_FALLBACKS` (same value as `SECRET_KEY_FALLBACKS`) lists previous keys that are still accepted
for verification. New tokens are always signed with the current key.

Access tokens whose `jti` is in `BlacklistedAccessToken` are refused, whichever key signed them.

The fallback keys are read each time a token is decoded (not once at import like simplejwt's own settings),
so `override_settings` works in tests.
"""

import logging

from typing import Any

from django.conf import settings
from django.utils.translation import gettext_lazy as _
from rest_framework_simplejwt.backends import TokenBackend
from rest_framework_simplejwt.exceptions import TokenBackendError, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from iaso.models import BlacklistedAccessToken, Profile


logger = logging.getLogger(__name__)


class IasoTokenBackend(TokenBackend):
    """simplejwt's backend, configured from `SIMPLE_JWT` like its own one (`rest_framework_simplejwt.state`),
    with the given signing key."""

    def __init__(self, signing_key: str):
        super().__init__(
            api_settings.ALGORITHM,
            signing_key,
            api_settings.VERIFYING_KEY,
            api_settings.AUDIENCE,
            api_settings.ISSUER,
            api_settings.JWK_URL,
            api_settings.LEEWAY,
            api_settings.JSON_ENCODER,
        )


class FallbackKeysTokenBackend(IasoTokenBackend):
    """Signs with the current key, verifies with the current key then with each fallback key.

    The fallback keys are read from the settings on each call; a backend is only built for them
    when the current key fails.
    """

    def __init__(self):
        super().__init__(api_settings.SIGNING_KEY)

    def decode(self, token, verify: bool = True) -> dict[str, Any]:
        try:
            return super().decode(token, verify=verify)
        except TokenBackendError as current_key_error:
            for key in settings.JWT_SECRET_KEY_FALLBACKS:
                try:
                    return IasoTokenBackend(key).decode(token, verify=verify)
                except TokenBackendError:
                    continue
            raise current_key_error


fallback_keys_token_backend = FallbackKeysTokenBackend()


class FallbackKeysTokenMixin:
    # Overrides simplejwt's `Token.token_backend` property, which returns the backend built once at import.
    token_backend = fallback_keys_token_backend


def log_blacklisted_access_token_use(payload: dict[str, Any]) -> None:
    user_id = payload.get(api_settings.USER_ID_CLAIM)
    account = (
        Profile.objects.filter(user_id=user_id).values("account_id", "account__name").first()
        if user_id is not None
        else None
    )
    logger.error(
        "Blacklisted access token used: jti=%s user_id=%s account_id=%s account_name=%s",
        payload.get(api_settings.JTI_CLAIM),
        user_id,
        account["account_id"] if account else None,
        account["account__name"] if account else None,
    )


class BlacklistedAccessTokenError(TokenError):
    """Raised for a valid access token whose `jti` is in `BlacklistedAccessToken`."""


class IasoAccessToken(FallbackKeysTokenMixin, AccessToken):
    """Access token verified with the current or a fallback key, refused if its `jti` is blacklisted."""

    def verify(self) -> None:
        super().verify()
        self.check_blacklist()

    def check_blacklist(self) -> None:
        jti = self.payload[api_settings.JTI_CLAIM]
        if BlacklistedAccessToken.objects.filter(jti=jti).exists():
            log_blacklisted_access_token_use(self.payload)
            raise BlacklistedAccessTokenError(_("Token is blacklisted"))


class IasoRefreshToken(FallbackKeysTokenMixin, RefreshToken):
    """Refresh token verified with the current or a fallback key."""

    access_token_class = IasoAccessToken


class IasoTokenRefreshSerializer(TokenRefreshSerializer):
    """Accepts refresh tokens signed with a fallback key; the new tokens are signed with the current key."""

    token_class = IasoRefreshToken
