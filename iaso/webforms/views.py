from django.core import signing
from django.shortcuts import render

from iaso.webforms.session import WebFormSession


def webforms_page(request, token):
    """Standalone page hosting ODK web-forms; it reads the form through /api/webforms/<token>/"""
    try:
        WebFormSession.load(token)
        error = None
    except signing.SignatureExpired:
        error = "This link has expired, please open the form again."
    except signing.BadSignature:
        error = "Invalid link."
    return render(
        request,
        "iaso/webforms/fill.html",
        {"token": token, "error": error, "api_url": f"/api/webforms/{token}/"},
        status=403 if error else 200,
    )
