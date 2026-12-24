"""Signed links to the ODK web-forms page (replacement for the Enketo urls).

A session is the capability given to the browser: it says which form to fill (create) or which submission to edit,
for which org unit / period, on behalf of which user (None = anonymous). It is signed with SECRET_KEY and expires
after settings.WEBFORMS_SESSION_MAX_AGE, so nothing is stored server side and no Instance is created before the
user actually submits.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.core import signing
from django.db.models import Q
from django.http import HttpRequest

from iaso.models import Account
from iaso.permissions.core_permissions import CORE_WEBFORMS_PERMISSION


WEBFORMS_FEATURE_FLAG = "WEBFORMS"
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
    # create: the submission's uuid, chosen before filling (readable page address), None: the instanceID web-forms
    # generates
    instance_uuid: str | None = None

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


def is_allowed_return_url(return_url: object) -> bool:
    """The form page (Enketo or web-forms) sends the browser to return_url after submit: an http(s) url only, never
    javascript: or data:, which would run on the form page's domain. http stays allowed for callers (DHIS2, a
    self-hosted dashboard) served without TLS."""
    if not isinstance(return_url, str):  # a JSON body can send a number or a list
        return False
    try:
        url = urlparse(return_url)
    except ValueError:  # e.g. "http://[::1": invalid IPv6 host
        return False
    return url.scheme in ("https", "http") and bool(url.netloc)


def account_has_webforms_flag(account: Account) -> bool:
    return account.feature_flags.filter(code=WEBFORMS_FEATURE_FLAG).exists()


def uses_webforms(account: Account, user: User | None = None) -> bool:
    """ODK web-forms instead of Enketo, opt-in: for the whole account (WEBFORMS feature flag), or for a user given the
    iaso_webforms permission directly or through a user role, to test it before the account switches. Only an
    explicit grant counts: a superuser implicitly has every permission and stays on Enketo."""
    if account_has_webforms_flag(account):
        return True
    if user is None or not user.is_authenticated:
        return False
    return (
        Permission.objects.filter(content_type__app_label="iaso", codename=CORE_WEBFORMS_PERMISSION.codename)
        .filter(Q(user=user) | Q(group__user=user))
        .exists()
    )
