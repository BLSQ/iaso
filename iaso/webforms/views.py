from __future__ import annotations

import re

from urllib.parse import urlencode
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render

from iaso.models import Form, Instance, OrgUnit
from iaso.periods import (
    PERIOD_TYPE_DAY,
    PERIOD_TYPE_FINANCIAL_NOV,
    PERIOD_TYPE_MONTH,
    PERIOD_TYPE_QUARTER,
    PERIOD_TYPE_QUARTER_NOV,
    PERIOD_TYPE_SIX_MONTH,
    PERIOD_TYPE_WEEK,
    PERIOD_TYPE_YEAR,
)
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_UPDATE_PERMISSION
from iaso.webforms.session import WebFormSession, is_allowed_return_url, uses_webforms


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


def user_instances(user):
    """The submissions a user may open: their account and part of the tree, their projects, not deleted"""
    return Instance.non_deleted_objects.filter_for_user(user).filter_on_user_projects(user)


# DHIS2 period formats, by form period type
PERIOD_FORMATS = {
    PERIOD_TYPE_DAY: re.compile(r"\d{4}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])"),
    PERIOD_TYPE_WEEK: re.compile(r"\d{4}W([1-9]|[1-4]\d|5[0-3])"),
    PERIOD_TYPE_MONTH: re.compile(r"\d{4}(0[1-9]|1[0-2])"),
    PERIOD_TYPE_QUARTER: re.compile(r"\d{4}Q[1-4]"),
    PERIOD_TYPE_QUARTER_NOV: re.compile(r"\d{4}NovQ[1-4]"),
    PERIOD_TYPE_SIX_MONTH: re.compile(r"\d{4}S[12]"),
    PERIOD_TYPE_YEAR: re.compile(r"\d{4}"),
    PERIOD_TYPE_FINANCIAL_NOV: re.compile(r"\d{4}Nov"),
}


class PageError(Exception):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def submission_page_path(instance_uuid: str, **params) -> str:
    query = urlencode({name: value for name, value in params.items() if value is not None})
    path = f"/dashboard/webforms/submissions/{instance_uuid}/"
    return f"{path}?{query}" if query else path


def submission_page_url(request: HttpRequest, instance_uuid: str, **params) -> str:
    return request.build_absolute_uri(submission_page_path(instance_uuid, **params))


def _return_url(request: HttpRequest) -> str | None:
    """Same rule as the signed links: an http(s) url only, never javascript: or data:"""
    return_url = request.GET.get("return_url") or None
    if return_url and not is_allowed_return_url(return_url):
        raise PageError("return_url must be an http(s) url", 400)
    return return_url


def _edit_session(request: HttpRequest, instance: Instance, return_url: str | None) -> WebFormSession:
    if not request.user.has_perm(CORE_SUBMISSIONS_UPDATE_PERMISSION.full_name()):
        raise PageError("You are not allowed to edit submissions", 403)
    form_version_id = request.GET.get("form_version_id")
    if form_version_id and (
        not form_version_id.isdigit() or not instance.form.form_versions.filter(id=form_version_id).exists()
    ):
        raise PageError("form_version_id is not a version of this form", 400)
    return WebFormSession(
        form_id=instance.form_id,
        instance_id=instance.id,
        form_version_id=int(form_version_id) if form_version_id else None,
        org_unit_id=instance.org_unit_id,
        period=instance.period,
        project_id=instance.project_id,
        user_id=request.user.id,
        return_url=return_url,
    )


def _check_period(form: Form, period: str | None) -> None:
    """A given period must be of the form's period type. None stays allowed, as with Enketo: the registry creates
    without one."""
    if period is None:
        return
    if not form.period_type:
        raise PageError("This form has no period", 400)
    period_format = PERIOD_FORMATS.get(form.period_type)
    if period_format and not period_format.fullmatch(period):
        raise PageError(f"period must be a {form.period_type} period", 400)


def _form_and_org_unit_to_create(request: HttpRequest) -> tuple[Form, OrgUnit]:
    form_id = request.GET.get("form_id", "")
    forms = Form.objects.filter_for_user_and_app_id(request.user).filter_on_user_projects(request.user)
    form = forms.filter(id=form_id).first() if form_id.isdigit() else None
    if form is None:
        raise PageError("No such form", 404)
    org_unit_id = request.GET.get("org_unit_id", "")
    org_unit = (
        OrgUnit.objects.filter_for_user(request.user).filter(id=org_unit_id).first() if org_unit_id.isdigit() else None
    )
    if org_unit is None:
        # another account's or outside the user's part of the tree
        raise PageError("No such org unit or not allowed", 404)
    org_unit_type_ids = set(form.org_unit_types.values_list("id", flat=True))
    if org_unit_type_ids and org_unit.org_unit_type_id not in org_unit_type_ids:
        raise PageError("This form can't be filled for this type of org unit", 400)
    return form, org_unit


def _submission_page(request: HttpRequest, instance_uuid: str) -> HttpResponse:
    profile = getattr(request.user, "iaso_profile", None)
    if profile is None or not uses_webforms(profile.account, request.user):
        raise PageError("Web-forms are not enabled for your account", 403)
    account = profile.account
    return_url = _return_url(request)

    found = list(user_instances(request.user).filter(uuid=instance_uuid).order_by("id")[:2])
    if len(found) > 1:
        raise PageError("Several submissions have this id, open it from the submission page", 409)
    if found:
        session = _edit_session(request, found[0], return_url)
    elif Instance.objects.filter(uuid=instance_uuid).exists():
        # out of the user's reach (or deleted): the same answer as an unknown id, and never a second one with it
        raise PageError("No such submission", 404)
    else:
        try:
            UUID(instance_uuid)
        except ValueError:
            raise PageError("No such submission", 404) from None
        form, org_unit = _form_and_org_unit_to_create(request)
        period = request.GET.get("period") or None
        _check_period(form, period)
        if form.single_per_period:
            existing = (
                user_instances(request.user)
                .filter(form=form, org_unit=org_unit, period=period)
                .exclude(file="")
                .order_by("id")
                .first()
            )
            if existing:
                return HttpResponseRedirect(submission_page_path(existing.uuid, return_url=return_url))
        project = form.projects.filter(account=account).order_by("id").first()
        session = WebFormSession(
            form_id=form.id,
            org_unit_id=org_unit.id,
            period=period,
            project_id=project.id if project else None,
            user_id=request.user.id,
            return_url=return_url,
            instance_uuid=instance_uuid,
        )
    token = session.sign()
    return render(request, "iaso/webforms/fill.html", {"token": token, "api_url": f"/api/webforms/{token}/"})


@login_required
def webforms_submission_page(request: HttpRequest, instance_uuid: str) -> HttpResponse:
    """Readable address of the web-forms page for a logged-in user. It edits the submission with this uuid, or creates
    it when there is none yet (form_id, org_unit_id and period in the query). The dashboard picks the uuid before
    filling, so reloading or opening the address again after sending edits that submission instead of making another
    one. A fresh signed session is put in the page on each load, for its API calls."""
    try:
        return _submission_page(request, instance_uuid)
    except PageError as error:
        return render(request, "iaso/webforms/fill.html", {"error": str(error)}, status=error.status)
