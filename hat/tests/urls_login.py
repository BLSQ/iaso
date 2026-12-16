"""URLconf used by the login page SSO tests.

The real URLs (``hat.urls``, for ``/login/`` and the URLs its template reverses), plus the SSO provider URLs built
from the overridden ``SSO_PROVIDERS`` (see ``hat.tests.urls``), plus the login page used when password logins are
disabled (``DISABLE_PASSWORD_LOGINS`` is forced to ``False`` in tests).
"""

from django.urls import path

from hat import urls as hat_urls
from hat.urls import TemplateLoginView, get_sso_urlpatterns


urlpatterns = [
    path(
        "disabled-password-login/",
        TemplateLoginView.as_view(template_name="iaso/disabled_password_login.html"),
        name="test_disabled_password_login",
    ),
    *get_sso_urlpatterns(),
    *hat_urls.urlpatterns,
]
