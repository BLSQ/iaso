import contextlib
import logging

from django.contrib.auth.models import User
from django.http import HttpResponse, JsonResponse
from django.http.request import HttpRequest
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings

from hat.audit.models import log_modification
from iaso.auth.tokens import BlacklistedAccessTokenError, IasoAccessToken
from iaso.models import FeatureFlag, Instance, InstanceFile


logger = logging.getLogger(__name__)


def detect_user_request(request):
    """Check if we can infer a user from the Authorization header of the upload request.

    Only `Bearer <access token>` headers are used, the token is checked like on the rest of the API (current or
    fallback signing keys). Returns None when there's no header, the header isn't a Bearer token, the token is
    invalid or its user doesn't exist: the upload is then anonymous.
    Raises `BlacklistedAccessTokenError` when the token is blacklisted.
    """
    jwt_authentication = JWTAuthentication()
    header = jwt_authentication.get_header(request)
    if not header:
        return None

    try:
        raw_token = jwt_authentication.get_raw_token(header)
    except AuthenticationFailed:  # `Bearer` not followed by exactly one value.
        return None
    if raw_token is None:  # Not a Bearer token.
        return None

    try:
        token = IasoAccessToken(raw_token)
    except BlacklistedAccessTokenError:
        raise
    except TokenError:
        return None

    return User.objects.filter(pk=token.get(api_settings.USER_ID_CLAIM)).first()


def process_instance_file(instance, file, user, xml_content=None, form_versions_cache=None):
    """
    `xml_content`: the raw bytes of `file`, when the caller already has them in memory - see
    `Instance.get_and_save_json_of_xml()`.
    """
    instance.file = file
    instance.created_by = user
    instance.last_modified_by = user
    # This save must happen before get_and_save_json_of_xml(): without `xml_content`, on S3
    # storage, that method fetches the file back via its .url (urlopen) - it has to already be
    # uploaded, which only happens here, in the FileField's own save.
    instance.save()

    instance.get_and_save_json_of_xml(save=False, xml_content=xml_content, form_versions_cache=form_versions_cache)
    try:
        instance.convert_location_from_field(save=False)
        instance.convert_device(save=False)
        instance.convert_correlation(save=False)
    except ValueError as error:
        logger.exception(error)
    finally:
        # Whatever succeeded before a conversion raised should still be persisted, exactly
        # like when each convert_* method saved itself individually. Also covers the json/
        # form_version set by get_and_save_json_of_xml(save=False) above - one save for both.
        instance.save()

    return instance


def create_instance_file(instance, file_name, file):
    fi = InstanceFile()
    fi.file = file
    fi.instance_id = instance.id
    fi.name = file_name
    fi.save()
    return fi


@csrf_exempt
@api_view(http_method_names=["POST"])
@authentication_classes([])
@permission_classes([])
def form_upload(request: HttpRequest) -> HttpResponse:
    """
    This endpoint is called when uploading instances "manually" (not in bulk).
    It should be the second call (after POST /api/instances/) but sometimes, it is not (network error...).
    This endpoint takes the empty instance (no actual files) created by the previous call and fills it with missing data.
    It can be called anonymously, but a blacklisted access token is refused.
    """
    try:
        user = request.user if not request.user.is_anonymous else detect_user_request(request)
    except BlacklistedAccessTokenError:
        return JsonResponse({"detail": "your token was blacklisted"}, status=status.HTTP_401_UNAUTHORIZED)

    main_file = request.FILES["xml_submission_file"]
    instances = Instance.objects.filter(file_name=main_file.name)
    i: Instance

    # TODO: investigate: can we have an empty QS here?
    i = instances.first() if instances else Instance(file_name=main_file.name)

    with contextlib.suppress(Exception):
        i = process_instance_file(i, request.FILES["xml_submission_file"], user)

    for file_name in request.FILES:
        if file_name != "xml_submission_file":
            create_instance_file(i, file_name, request.FILES[file_name])

    if i.project and i.project.has_feature(FeatureFlag.INSTANT_EXPORT):
        i.export()

    log_modification(v1=None, v2=i, source="SYNC FORM UPLOAD", user=user)

    return JsonResponse({"result": "success"}, status=201)
