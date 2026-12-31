"""Endpoints used by the ODK web-forms page (/dashboard/webforms/<token>/), the replacement of the Enketo wiring.

The signed token in the url is the only credential: it is minted by /api/enketo/create/, /api/enketo/edit/,
/api/enketo/public_create_url/ or /api/fill/ for accounts without the ENKETO feature flag.
"""

from __future__ import annotations

import mimetypes
import os

from django.core import signing
from django.db.models import QuerySet
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from iaso.api.org_unit_tree.filters import OrgUnitTreeFilter
from iaso.api.org_unit_tree.views import OrgUnitTreeViewSet
from iaso.dhis2.datavalue_exporter import InstanceExportError
from iaso.models import Form, FormVersion, Instance, InstanceFile, OrgUnit, OrgUnitType, Project
from iaso.webforms.session import WebFormSession, account_has_webforms_flag
from iaso.webforms.submissions import INSTANCE_FILE_FIELD, SubmissionConflict, save_submission
from iaso.webforms.xml import (
    OrgUnitPicker,
    descriptor_has_org_unit_picker,
    prefill_instance_xml,
    prepare_form_xml,
)


def load_session(token: str) -> WebFormSession:
    try:
        return WebFormSession.load(token)
    except signing.SignatureExpired:
        raise PermissionDenied("This link has expired, please open the form again") from None
    except signing.BadSignature:
        raise PermissionDenied("Invalid link") from None


def session_instance(session: WebFormSession) -> Instance:
    return get_object_or_404(Instance.non_deleted_objects.select_related("org_unit"), id=session.instance_id)


# the page reads files with fetch() and web-forms previews them itself: only media keep their type, anything else
# (html, svg, xml, ...) is opaque, and a file opened directly is a download, so nobody's upload runs on Iaso's domain
# (SecurityMiddleware adds nosniff)
PREVIEWED_CONTENT_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp", "audio/", "video/")


def stream_file(file_field, file_name: str) -> FileResponse:
    name = os.path.basename(file_name)
    content_type, _ = mimetypes.guess_type(name)
    if not content_type or not content_type.startswith(PREVIEWED_CONTENT_TYPES):
        content_type = "application/octet-stream"
    try:
        response = FileResponse(file_field.open("rb"), as_attachment=True, filename=name, content_type=content_type)
    except FileNotFoundError:
        raise Http404 from None
    response["Content-Security-Policy"] = "sandbox"
    return response


def version_mismatch(instance: Instance | None, form_version) -> dict | None:
    if instance is None or instance.form_version_id in (None, form_version.id):
        return None
    return {"submission_version": instance.form_version.version_id, "form_version": form_version.version_id}


class WebFormSessionView(APIView):
    authentication_classes: list = []  # the signed token is the credential, no session cookie => no CSRF
    permission_classes = [permissions.AllowAny]


@extend_schema(tags=["Web forms"])
class WebFormDefinitionView(WebFormSessionView):
    def get(self, request, token):
        """What the page needs to render the form: definition, existing answers and attachment names"""
        session = load_session(token)
        form = get_object_or_404(Form.objects.prefetch_related("attachments"), id=session.form_id)
        if session.form_version_id:
            form_version = get_object_or_404(form.form_versions, id=session.form_version_id)
        else:
            form_version = form.latest_version
        if form_version is None:
            raise ValidationError("This form has no version")

        instance = session_instance(session) if session.is_edit else None
        org_unit = instance.org_unit if instance else OrgUnit.objects.filter(id=session.org_unit_id).first()
        instance_xml = None
        instance_files = []
        if instance:
            instance_xml = prefill_instance_xml(instance.file.read(), form_version.version_id, org_unit)
            instance_files = list(
                instance.instancefile_set.filter(deleted=False).order_by("id").values_list("name", flat=True)
            )

        prepared_form = prepare_form_xml(form_version.file.read(), None if instance else org_unit)
        account = session_account(session)
        return Response(
            {
                "title": form.name,
                "form_xml": prepared_form.xml,
                "org_unit_pickers": [
                    {**picker.as_dict(), "allowed_type_ids": picker_allowed_type_ids(picker, account)}
                    for picker in prepared_form.org_unit_pickers
                ],
                "barcode_questions": prepared_form.barcode_questions,
                "instance_xml": instance_xml,
                "form_attachments": [attachment.name for attachment in form.attachments.all()],
                "instance_files": instance_files,
                "is_edit": session.is_edit,
                # set when editing with another version than the submission's: answers may be dropped
                "version_mismatch": version_mismatch(instance, form_version),
                # a tester given the iaso_webforms permission, the rest of the account still uses Enketo
                "is_preview": not account_has_webforms_flag(account),
            }
        )


def session_account(session: WebFormSession):
    projects = Project.objects.select_related("account")
    project = projects.filter(id=session.project_id).first() if session.project_id else None
    return (project or projects.filter(forms__id=session.form_id).order_by("id").first()).account


def load_picker_session(token: str) -> WebFormSession:
    """The org unit endpoints only serve the pickers: a form without one (an anonymous survey, ...) can't list the
    account's org units"""
    session = load_session(token)
    form_versions = FormVersion.objects.filter(form_id=session.form_id)
    if session.form_version_id:
        form_versions = form_versions.filter(id=session.form_version_id)
    form_version = form_versions.order_by("-created_at").only("form_descriptor").first()
    if form_version is None or not descriptor_has_org_unit_picker(form_version.form_descriptor):
        raise Http404
    return session


def session_org_units(session: WebFormSession) -> QuerySet:
    """What the org unit pickers of a session can show: the account's default version, within the user's org units
    when the session has a user"""
    account = session_account(session)
    org_units = OrgUnit.objects.filter(version_id=account.default_version_id)
    if session.user_id:
        user_roots = OrgUnit.objects.filter(iaso_profile__user_id=session.user_id)
        if user_roots.exists():
            org_units = org_units.hierarchy(user_roots)
    return org_units


def picker_allowed_type_ids(picker: OrgUnitPicker, account) -> list:
    """The org unit types the picker can select (as the mobile app: ou_type / filter_out_ou_types are type names),
    empty when any type can be selected"""
    if not picker.ou_types and not picker.excluded_ou_types:
        return []
    org_unit_types = OrgUnitType.objects.filter(projects__account=account).distinct()
    if picker.ou_types:
        org_unit_types = org_unit_types.filter(name__in=picker.ou_types)
    org_unit_types = org_unit_types.exclude(name__in=picker.excluded_ou_types)
    return sorted(org_unit_types.values_list("id", flat=True))


class SessionOrgUnitTreeFilter(OrgUnitTreeFilter):
    @property
    def qs(self):
        # the session already scoped the org units to the account's default version: skip the user's
        return super(OrgUnitTreeFilter, self).qs


@extend_schema(tags=["Web forms"])
class WebFormOrgUnitTreeViewSet(OrgUnitTreeViewSet):
    """The org unit tree of the dashboard's picker (list level by level, search), scoped by the session's token"""

    authentication_classes: list = []
    permission_classes = [permissions.AllowAny]
    http_method_names = ["get"]
    filterset_class = SessionOrgUnitTreeFilter

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.session = load_picker_session(kwargs["token"])

    def get_scoped_queryset(self, force_full_tree: bool) -> QuerySet:
        return session_org_units(self.session)

    def filter_root_level(self, qs: QuerySet, force_full_tree: bool) -> QuerySet:
        if self.session.user_id:
            user_roots = OrgUnit.objects.filter(iaso_profile__user_id=self.session.user_id)
            if user_roots.exists():
                return qs.filter(id__in=user_roots)
        return qs.filter(parent__isnull=True)

    def search(self, request, token=None):
        return super().search(request)


TREE_ORG_UNIT_FIELDS = ("id", "name", "validation_status", "org_unit_type_id", "org_unit_type__name", "path")


@extend_schema(tags=["Web forms"])
class WebFormOrgUnitView(WebFormSessionView):
    def get(self, request, token, org_unit_id):
        """An org unit with its ancestors (nested `parent`), what the picker needs to expand the tree to it"""
        session = load_picker_session(token)
        org_unit = get_object_or_404(session_org_units(session).values(*TREE_ORG_UNIT_FIELDS), id=org_unit_id)
        ancestor_ids = [int(ancestor_id) for ancestor_id in str(org_unit["path"]).split(".")[:-1]]
        ancestors = {
            ancestor["id"]: ancestor
            for ancestor in OrgUnit.objects.filter(id__in=ancestor_ids).values(*TREE_ORG_UNIT_FIELDS)
        }

        def as_tree_node(values: dict, parent: dict | None) -> dict:
            return {
                "id": values["id"],
                "name": values["name"],
                "validation_status": values["validation_status"],
                "org_unit_type_id": values["org_unit_type_id"],
                "org_unit_type_name": values["org_unit_type__name"],
                "parent": parent,
            }

        node = None
        for ancestor_id in ancestor_ids:
            if ancestor_id in ancestors:
                node = as_tree_node(ancestors[ancestor_id], node)
        return Response(as_tree_node(org_unit, node))


@extend_schema(tags=["Web forms"])
class WebFormAttachmentView(WebFormSessionView):
    def get(self, request, token, file_name):
        """A media file of the form (images, csv for select_from_file / pulldata, ...)"""
        session = load_session(token)
        attachment = get_object_or_404(Form.objects.get(id=session.form_id).attachments, name=file_name)
        return stream_file(attachment.file, attachment.name)


@extend_schema(tags=["Web forms"])
class WebFormInstanceFileView(WebFormSessionView):
    def get(self, request, token, file_name):
        """A file of the edited submission (photo, signature, ...)"""
        session = load_session(token)
        if not session.is_edit:
            raise Http404
        instance_file = (
            InstanceFile.objects.filter(instance_id=session.instance_id, name=file_name, deleted=False)
            .order_by("-id")
            .first()
        )
        if instance_file is None:
            raise Http404
        return stream_file(instance_file.file, instance_file.name)


@extend_schema(tags=["Web forms"])
class WebFormSubmissionView(WebFormSessionView):
    def post(self, request, token):
        """The OpenRosa-like multipart payload built by web-forms: xml_submission_file + attachments"""
        session = load_session(token)
        xml_file = request.FILES.get(INSTANCE_FILE_FIELD)
        if xml_file is None:
            raise ValidationError({INSTANCE_FILE_FIELD: "required"})
        attachments = {name: file for name, file in request.FILES.items() if name != INSTANCE_FILE_FIELD}
        try:
            instance = save_submission(session, xml_file, attachments)
        except SubmissionConflict as error:
            return Response({"error": str(error)}, status=status.HTTP_409_CONFLICT)
        except Instance.DoesNotExist:
            raise Http404 from None

        return_url = session.return_url
        if not return_url and session.user_id:
            return_url = f"/dashboard/forms/submission/instanceId/{instance.id}"
        result = {"instance_id": instance.id, "return_url": return_url}

        if instance.to_export:
            try:
                instance.export(force_export=True)
            except InstanceExportError as error:
                # the submission is saved, only the export to DHIS2 failed (same as the Enketo flow)
                result.update({"export_error": error.message, "export_descriptions": error.descriptions})
                return Response(result, status=status.HTTP_409_CONFLICT)
        return Response(result, status=status.HTTP_201_CREATED)
