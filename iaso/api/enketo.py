from __future__ import annotations

import contextlib
import os

from logging import getLogger
from urllib.parse import urlparse
from uuid import uuid4

from bs4 import BeautifulSoup as Soup  # type: ignore
from django.contrib.auth import get_user_model
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseRedirect,
    JsonResponse,
    StreamingHttpResponse,
)
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_noop
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.views import APIView

from hat.audit.models import INSTANCE_API, log_modification
from iaso.api.common import HasPermission
from iaso.api.query_params import APP_ID
from iaso.dhis2.datavalue_exporter import InstanceExportError
from iaso.enketo import (
    EnketoError,
    enketo_settings,
    enketo_url_for_edition,
    extract_xml_instance_from_form_xml,
    inject_instance_id_in_form,
    to_xforms_xml,
)
from iaso.enketo.enketo_url import generate_signed_url
from iaso.enketo.enketo_xml import collect_values, inject_xml_find_uuid, parse_to_structured_dict
from iaso.models import Form, Instance, InstanceFile, OrgUnit, Profile, Project
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_UPDATE_PERMISSION
from iaso.utils.encryption import calculate_md5
from iaso.webforms.session import WebFormSession, uses_webforms


logger = getLogger(__name__)

User = get_user_model()


def is_allowed_return_url(return_url: object) -> bool:
    """The form page sends the browser to return_url after submit: an http(s) url only, never javascript: or data:,
    which would run on the form page's domain. http stays allowed for callers (DHIS2, a self-hosted dashboard)
    served without TLS."""
    if not isinstance(return_url, str):  # a JSON body can send a number or a list
        return False
    try:
        url = urlparse(return_url)
    except ValueError:  # e.g. "http://[::1": invalid IPv6 host
        return False
    return url.scheme in ("https", "http") and bool(url.netloc)


def invalid_return_url_response(return_url: object) -> JsonResponse | None:
    if return_url not in (None, "") and not is_allowed_return_url(return_url):
        return JsonResponse({"error": "return_url must be an http(s) url"}, status=400)
    return None


def public_url_for_enketo(request: HttpRequest, path):
    """Utility function, used for giving Enketo an url by which they can contact our Iaso server,
    so they can download form definitions"""

    return _rewrite_host_for_enketo_dev(request.build_absolute_uri(path))


def _rewrite_host_for_enketo_dev(url: str) -> str:
    """In local dev, Enketo runs in docker and can't reach Iaso through the host the browser uses
    (e.g. localhost:8081), so we swap it for ENKETO_DEV_IASO_HOST (e.g. iaso:8081 or host.docker.internal:8081)."""
    settings = enketo_settings()
    if not settings.get("ENKETO_DEV"):
        return url
    iaso_host = settings["ENKETO_DEV_IASO_HOST"]
    return url.replace("localhost:8081", iaso_host).replace("127.0.0.1:8081", iaso_host)


NO_FORM_VERSION_MESSAGE = gettext_noop("This form has no version yet: upload an XLSForm first")


# it's now actually an edition, we extract a fresh "data" xml from the form definition
# and inject special variables like current_ou_name as described in iaso_special_question_names doc in the xml
# that will get edited by enketo and the enduser
def _enketo_url_for_creation(form, instance, request, return_url):
    user_id = None
    profile = request.user.iaso_profile if request.user and not request.user.is_anonymous else None
    if profile:
        user_id = profile.user.id
    instance_xml = extract_xml_instance_from_form_xml(form.latest_version.file.read(), instance.uuid)

    version_id = instance.form.latest_version.version_id
    instance_uuid, new_xml = inject_xml_find_uuid(
        instance_xml, instance_id=instance.id, version_id=version_id, user_id=user_id, instance=instance
    )

    edit_url = enketo_url_for_edition(
        public_url_for_enketo(request, "/api/enketo"),
        form_id_string=instance.uuid,
        instance_xml=new_xml,
        instance_id=instance_uuid,
        return_url=return_url,
        instance=instance,
    )
    return edit_url


# Used by Create submission in Iaso Dashboard
@extend_schema(tags=["Enketo"])
@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def enketo_create_url(request):
    form_id = request.data.get("form_id")
    period = request.data.get("period", None)
    org_unit_id = request.data.get("org_unit_id")
    return_url = request.data.get("return_url", None)
    if error_response := invalid_return_url_response(return_url):
        return error_response
    if org_unit_id is not None and not (
        str(org_unit_id).isdigit() and OrgUnit.objects.filter_for_user(request.user).filter(id=org_unit_id).exists()
    ):
        # another account's or outside the user's part of the tree
        return JsonResponse({"error": "No such org unit or not allowed"}, status=404)

    account = request.user.iaso_profile.account
    if uses_webforms(account, request.user):
        form = get_object_or_404(Form.objects.filter(projects__account=account).distinct(), id=form_id)
        project = form.projects.filter(account=account).order_by("id").first()
        session = WebFormSession(
            form_id=form.id,
            org_unit_id=org_unit_id,
            period=period,
            project_id=project.id if project else None,
            user_id=request.user.id,
            return_url=return_url,
        )
        return JsonResponse({"edit_url": session.page_url(request)}, status=201)

    uuid = str(uuid4())
    now = timezone.now()
    form = get_object_or_404(Form, id=form_id)
    if form.latest_version is None:
        return JsonResponse({"error": _(NO_FORM_VERSION_MESSAGE)}, status=400)

    instance = Instance(
        form_id=form_id,
        name=form.name,
        period=period,
        uuid=uuid,
        org_unit_id=org_unit_id,
        project=form.projects.first(),
        file_name=str(uuid) + "xml",
        created_by=request.user,
        last_modified_by=request.user,
        source_created_at=now,
        source_updated_at=now,
    )  # warning for access rights here
    instance.save()

    try:
        if not return_url:
            return_url = request.build_absolute_uri(f"/dashboard/forms/submission/instanceId/{instance.id}")

        edit_url = _enketo_url_for_creation(form=form, instance=instance, request=request, return_url=return_url)

        return JsonResponse({"edit_url": edit_url}, status=201)
    except EnketoError as error:
        return JsonResponse({"error": str(error)}, status=409)


@extend_schema(tags=["Enketo"])
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def enketo_public_create_url(request):
    """This endpoint is used by web page outside of IASO to fill a form for an org unit and period.

    See iaso/enketo/README.md for more information on the flow and how to test.

    Return an url to Enketo"""

    token = request.GET.get("token")
    form_id = request.GET.get("form_id")
    period = request.GET.get("period", None)
    source_ref = request.GET.get("external_org_unit_id")
    to_export = request.GET.get("to_export", False)
    return_url = request.GET.get("return_url", None)
    if error_response := invalid_return_url_response(return_url):
        return error_response

    external_user_id = request.GET.get("external_user_id")
    try:
        project = Project.objects.get(external_token=token)
    except Project.DoesNotExist:
        return JsonResponse({"error": "Not Found", "message": "Project not found"}, status=400)
    try:
        form = Form.objects.get(form_id=form_id, projects=project)
    except Form.DoesNotExist:
        return JsonResponse({"error": "Not Found", "message": f"Form not found in project {project.name}"}, status=400)
    try:
        org_unit = OrgUnit.objects.get(source_ref=source_ref, version=project.account.default_version)
    except OrgUnit.DoesNotExist:
        return JsonResponse(
            {"error": "Not Found", "message": f"OrgUnit {source_ref} not found in project {project.name}"}, status=400
        )

    if form not in project.forms.all():
        return JsonResponse({"error": _("Unauthorized")}, status=401)

    if external_user_id:
        if external_user_id.strip() == "":
            return JsonResponse({"error": "Unauthorized", "message": "Empty external user id"}, status=401)
        profiles = Profile.objects.filter(external_user_id=external_user_id)
        if profiles.count() == 1:
            profile = profiles.first()
            if profile.account_id != project.account_id:
                return JsonResponse({"error": _("Unauthorized")}, status=401)
        else:
            account = project.account
            user = User.objects.create(username=f"external-{external_user_id}")
            user.save()
            profile = Profile.objects.create(external_user_id=external_user_id, user=user, account=account)
    else:
        profile = None

    instances = (
        Instance.objects.filter(form_id=form.id, period=period, org_unit_id=org_unit.id)
        .exclude(file="")
        .exclude(deleted=True)
    )
    if instances.count() > 1 and form.single_per_period:
        return JsonResponse(
            {
                "error": "Ambiguous request",
                "message": _(
                    "There are multiple submissions for this period and organizational unit, please log in the dashboard to fix."
                ),
            },
            status=400,
        )

    # no Iaso user on public links (at most a DHIS2 one): the account decides
    if uses_webforms(project.account):
        existing = instances.order_by("id").first() if form.single_per_period else None
        session = WebFormSession(
            form_id=form.id,
            instance_id=existing.id if existing else None,
            org_unit_id=org_unit.id,
            period=period,
            project_id=project.id,
            user_id=profile.user.id if profile else None,
            return_url=return_url,
            to_export=to_export == "true",
        )
        return JsonResponse({"url": session.page_url(request)}, status=201)

    if instances.count() == 1 and form.single_per_period:  # edition
        instance = instances.first()

        instance.to_export = to_export == "true"
        instance.save()
        user_id = None
        if profile:
            user_id = profile.user.id
        url_for_edition = _build_url_for_edition(request, instance, user_id)
        return JsonResponse({"url": url_for_edition}, status=201)
    # creation
    if form.latest_version is None:
        return JsonResponse({"error": "No form version", "message": _(NO_FORM_VERSION_MESSAGE)}, status=400)
    uuid = str(uuid4())
    now = timezone.now()
    instance = Instance.objects.create(
        form_id=form.id,
        name=form.name,
        period=period,
        uuid=uuid,
        org_unit_id=org_unit.id,
        project=project,
        file_name=uuid + "xml",
        to_export=(to_export == "true"),
        source_created_at=now,
        source_updated_at=now,
    )

    try:
        if not return_url:
            return_url = request.build_absolute_uri(f"/dashboard/forms/submission/instanceId/{instance.id}")

        edit_url = _enketo_url_for_creation(form=form, instance=instance, request=request, return_url=return_url)

        return JsonResponse({"url": edit_url}, status=201)
    except EnketoError as error:
        return JsonResponse({"error": str(error)}, status=409)


def form_account_org_units(form: Form):
    """The org units of the pyramids (data sources) of the form's account"""
    account_ids = form.projects.values("account_id")
    return OrgUnit.objects.filter(version__data_source__projects__account_id__in=account_ids).distinct()


# TODO : Check if this is used
def enketo_public_launch(request, form_uuid, org_unit_id, period=None):
    form = get_object_or_404(Form, uuid=form_uuid)

    # anonymous: no user to restrict to a part of the tree, but never an org unit of another account
    org_unit = get_object_or_404(form_account_org_units(form), id=org_unit_id)
    project = form.projects.order_by("id").first()
    if project and uses_webforms(project.account):
        session = WebFormSession(form_id=form.id, org_unit_id=org_unit.id, period=period, project_id=project.id)
        return HttpResponseRedirect(session.page_url(request))
    uuid = str(uuid4())
    now = timezone.now()
    i = Instance(
        form_id=form.id,
        name=form.name,
        period=period,
        uuid=uuid,
        org_unit=org_unit,
        project=form.projects.first(),
        file_name=str(uuid) + "xml",
        source_created_at=now,
        source_updated_at=now,
    )  # warning for access rights here
    i.save()

    try:
        # return_url with just tell enketo to show a thank you page
        edit_url = _enketo_url_for_creation(form=form, instance=i, request=request, return_url="")

        return HttpResponseRedirect(edit_url)
    except EnketoError as error:
        return HttpResponse(str(error), status=409)


def _build_url_for_edition(request, instance, user_id=None):
    # Construct a modified XML from the initial one, with some custom value we want Enketo to pass around
    # then send it as POST to enketo that will return an url for us
    instance_xml = instance.file.read()
    version_id = instance.form.latest_version.version_id
    instance_uuid, new_xml = inject_xml_find_uuid(
        instance_xml, instance_id=instance.id, version_id=version_id, user_id=user_id, instance=instance
    )

    def generate_url_for_enketo(url_with_secret):
        # in S3 based environnement we will return
        #    m.InstanceFile.objects.last().file.url
        #    'https://iaso-prod.s3.amazonaws.com/ihp_1/instance_files/2025_10/sample.jpg?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIAS4KZU3S6EZUNRWR7%2F20251008%2Feu-central-1%2Fs3%2Faws4_request&X-Amz-Date=20251008T133515Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host&X-Amz-Signature=9a6cba802e94c7b3db1b8276fadb408d1055857fa16335c2a15f85b578e0b990'
        #
        # but in development
        #   the file.url is just a path
        #    we use the current request to resolve the host and swap to iaso internal name
        return _rewrite_host_for_enketo_dev(request.build_absolute_uri(url_with_secret))

    edit_url = enketo_url_for_edition(
        public_url_for_enketo(request, "/api/enketo"),
        form_id_string=instance.uuid,
        instance_xml=new_xml,
        instance_id=instance_uuid,
        return_url=request.GET.get("return_url", public_url_for_enketo(request, "")),
        instance=instance,
        generate_url_for_enketo=generate_url_for_enketo,
    )
    return edit_url


@extend_schema(tags=["Enketo"])
@api_view(["GET"])
@permission_classes([HasPermission(CORE_SUBMISSIONS_UPDATE_PERMISSION)])  # type: ignore
def enketo_edit_url(request, instance_uuid):
    """Used by Edit submission feature in Iaso Dashboard.
    Restricted to user with the `update submission` permission, to submissions in their account.

    Return an url  in the Enketo service that the front end will redirect to."""
    instance = Instance.objects.filter(uuid=instance_uuid, project__account=request.user.iaso_profile.account).first()

    if instance is None:
        return JsonResponse({"error": "No such instance or not allowed"}, status=404)
    if error_response := invalid_return_url_response(request.GET.get("return_url")):
        return error_response
    if uses_webforms(request.user.iaso_profile.account, request.user):
        # latest version by default; another version of the same form on request (e.g. the submission's own,
        # editing with the latest drops answers to questions removed, renamed or moved since)
        form_version_id = request.GET.get("form_version_id")
        if form_version_id and (
            not form_version_id.isdigit() or not instance.form.form_versions.filter(id=form_version_id).exists()
        ):
            return JsonResponse({"error": "form_version_id is not a version of this form"}, status=400)
        session = WebFormSession(
            form_id=instance.form_id,
            instance_id=instance.id,
            form_version_id=int(form_version_id) if form_version_id else None,
            org_unit_id=instance.org_unit_id,
            period=instance.period,
            project_id=instance.project_id,
            user_id=request.user.id,
            return_url=request.GET.get("return_url"),
        )
        return JsonResponse({"edit_url": session.page_url(request)}, status=201)
    try:
        instance.to_export = False  # could be controlled but, by default, for a normal edit, no auto export
        edit_url = _build_url_for_edition(request, instance, request.user.id)
    except EnketoError as error:
        return JsonResponse({"error": str(error)}, status=409)

    return JsonResponse({"edit_url": edit_url}, status=201)


@extend_schema(tags=["Enketo"])
@api_view(["GET", "HEAD"])
@permission_classes([permissions.AllowAny])
def enketo_form_list(request):
    """Called by Enketo to get the list of form.

    Implement https://docs.getodk.org/openrosa-form-list/#the-manifest-document

    Require a param `formID` which is actually an Instance UUID"""
    if not request.GET.get("formID"):
        return HttpResponseBadRequest("formID is required")

    form_id_str = request.GET["formID"]
    try:
        i = Instance.objects.exclude(deleted=True).get(uuid=form_id_str)
    except Instance.MultipleObjectsReturned:
        logger.exception("Instance duplicate  uuid when editing")
        # Prioritize instance with a json content, and then the more recently updated
        i = Instance.objects.exclude(deleted=True).filter(uuid=form_id_str).order_by("json", "-updated_at").first()
    assert i is not None

    latest_form_version = i.form.latest_version
    downloadurl = public_url_for_enketo(request, f"/api/enketo/formDownload/?uuid={i.uuid}")
    # Only add a manifest if we actually have attachment so it doesn't make more unecessary request
    if i.form.attachments.exists():
        # pass the app_id so it can be accessed anonymously from Enketo
        project = i.form.projects.first()
        app_id = project.app_id if project else ""
        url = f"/api/forms/{i.form_id}/manifest_enketo/"
        secret = enketo_settings("ENKETO_SIGNING_SECRET")
        url_with_secret = generate_signed_url(path=url, secret=secret, extra_params={APP_ID: app_id})
        manifest_url = public_url_for_enketo(request, url_with_secret)
    else:
        manifest_url = None

    if request.method == "GET":
        xforms = to_xforms_xml(
            i.form,
            download_url=downloadurl,
            version=latest_form_version.version_id,
            manifest_url=manifest_url,
            md5checksum=calculate_md5(latest_form_version.file),
            new_form_id=form_id_str,
        )

        return HttpResponse(xforms, content_type="application/xml")
    return HttpResponse(content_type="application/xml")


@extend_schema(tags=["Enketo"])
@api_view(["GET", "HEAD"])
@permission_classes([permissions.AllowAny])
def enketo_form_download(request):
    """Called by Enketo to Download the form definition as an XML file (the list of question and so on)

    Require a param `formID` which is actually an Instance UUID.
    We insert the instance Id In the form definition so the "Form" is unique per instance.
    """
    uuid = request.GET.get("uuid")
    if not uuid:
        return HttpResponseBadRequest("uuid is required")

    try:
        i = Instance.objects.get(uuid=uuid)
    except Instance.MultipleObjectsReturned:
        logger.exception("Instance duplicate  uuid when editing")
        # Prioritize instance with a json content, and then the more recently updated
        i = Instance.objects.filter(uuid=uuid).order_by("json", "-updated_at").first()
    xml_string = i.form.latest_version.file.read().decode("utf-8")
    injected_xml = inject_instance_id_in_form(xml_string, i.id)
    return HttpResponse(injected_xml, content_type="application/xml")


@extend_schema(tags=["Enketo"])
@api_view(["GET", "HEAD"])
@permission_classes([permissions.AllowAny])
def enketo_instance_files(request, instance_file_id, file_name):
    instance_file = get_object_or_404(InstanceFile, pk=instance_file_id)
    file_field = instance_file.file

    filename = os.path.basename(file_field.name)
    if file_name != filename:
        return HttpResponse("File not found with that file name.", status=404)

    # Using file_field.open() is storage-agnostic
    try:
        file_iterator = file_field.open("rb")
    except FileNotFoundError:
        return HttpResponse("File not found", status=404)

    response = StreamingHttpResponse(file_iterator, content_type="application/octet-stream")

    # Set Content-Disposition header to suggest a filename to the browser.
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    # For some storage backends (like S3), the file size is available.
    if hasattr(file_field, "size"):
        response["Content-Length"] = file_field.size

    return response


@extend_schema(tags=["Enketo"])
class EnketoSubmissionAPIView(APIView):
    permission_classes = [permissions.AllowAny]
    http_method_names = ["post", "head", "get"]

    def head(self, request, format=None):
        """HEAD call to no max content size"""

        resp = HttpResponse("", status=status.HTTP_204_NO_CONTENT)
        resp["x-openrosa-accept-content-length"] = 100000000

        return resp

    get = head

    def post(self, request, format=None):
        """UPDATE"""
        if request.FILES:
            main_file = request.FILES["xml_submission_file"]
            xml = main_file.read()
            soup = Soup(xml, "xml")
            # should we add form_id criteria or instanceID is enough ?

            for c in soup:
                if c.attrs.get("iasoInstance", None):
                    instanceid = c.attrs["iasoInstance"]

            try:
                user_id = soup.meta.editUserID.contents[0].strip()
                user = User.objects.filter(id=user_id).first()
            except Exception:
                user = None
            original = Instance.objects.get(id=instanceid)
            instance = Instance.objects.get(id=instanceid)

            if user:
                instance.last_modified_by = user
                if not instance.file:
                    instance.created_by = user

            instance.file = main_file
            instance.name = instance.form.name
            instance.json = {}
            instance.source_updated_at = timezone.now()
            instance.save()

            # copy-pasted from the "create" code
            with contextlib.suppress(Exception):
                instance.get_and_save_json_of_xml()
                try:
                    instance.convert_location_from_field(save=False)
                    instance.convert_device(save=False)
                except ValueError as error:
                    print(error)
                finally:
                    # Whatever succeeded before a conversion raised should still be persisted,
                    # exactly like when each convert_* method saved itself individually.
                    instance.save()

            used_files = collect_values(parse_to_structured_dict(xml))
            deprecated_files = instance.instancefile_set.exclude(name__in=used_files)

            for file_name in request.FILES:
                if file_name != "xml_submission_file":
                    fi = InstanceFile()
                    fi.file = request.FILES[file_name]
                    fi.instance_id = instance.id
                    fi.name = file_name
                    fi.save()

            for deprecated_file in deprecated_files:
                deprecated_file.deleted = True
                deprecated_file.save()

            log_modification(original, instance, source=INSTANCE_API, user=user)
            if instance.to_export:
                try:
                    instance.export(force_export=True)
                except InstanceExportError as error:
                    return Response(
                        {
                            "result": "error",
                            "step": "export",
                            "message": error.message,
                            "description": error.descriptions,
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

            return Response({"result": "success"}, status=status.HTTP_201_CREATED)
        return Response()
