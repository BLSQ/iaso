"""Signed links to the ODK web-forms page (replacement for the Enketo urls).

A session is the capability given to the browser: it says which form to fill (create) or which submission to edit,
for which org unit / period, on behalf of which user (None = anonymous). It is signed with SECRET_KEY and expires
after settings.WEBFORMS_SESSION_MAX_AGE, so nothing is stored server side and no Instance is created before the
user actually submits.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from django.conf import settings
from django.core import signing
from django.http import HttpRequest

from iaso.models import Account


ENKETO_FEATURE_FLAG = "ENKETO"
SESSION_SALT = "iaso.webforms.session"


@dataclass(frozen=True)
class WebFormSession:
    form_id: int
    instance_id: int | None = None  # set: edit this submission, None: create a new one
    form_version_id: int | None = None  # None: latest version of the form
    org_unit_id: int | None = None
    period: str | None = None
    project_id: int | None = None
    user_id: int | None = None  # None: anonymous
    return_url: str | None = None
    to_export: bool = False

    @property
    def is_edit(self) -> bool:
        return self.instance_id is not None

    def sign(self) -> str:
        return signing.dumps(asdict(self), salt=SESSION_SALT, compress=True)

    @classmethod
    def load(cls, token: str) -> WebFormSession:
        """Raises signing.BadSignature (or its subclass SignatureExpired) when the token is invalid or too old"""
        return cls(**signing.loads(token, salt=SESSION_SALT, max_age=settings.WEBFORMS_SESSION_MAX_AGE))

    def page_url(self, request: HttpRequest) -> str:
        return request.build_absolute_uri(f"/dashboard/webforms/{self.sign()}/")


def account_uses_enketo(account: Account) -> bool:
    return account.feature_flags.filter(code=ENKETO_FEATURE_FLAG).exists()
