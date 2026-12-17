from django.db import models

from iaso.models.common import CreatedAndUpdatedModel


class BlacklistedAccessToken(CreatedAndUpdatedModel):
    """A JWT access token that must be refused even though its signature is valid.

    Only the token's `jti` claim is stored, never the token itself, so the table holds no credential.
    Entries are added by hand in the Django admin, e.g. for tokens known to have leaked.
    """

    jti = models.CharField(max_length=255, unique=True, help_text="The `jti` claim of the access token.")
    user_id = models.IntegerField(help_text="The `user_id` claim of the access token.")

    class Meta:
        verbose_name = "blacklisted access token"
        verbose_name_plural = "blacklisted access tokens"

    def __str__(self):
        return f"{self.jti} (user {self.user_id})"
