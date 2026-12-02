from django.utils.datastructures import MultiValueDictKeyError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from iaso.api.permission_checks import AuthenticationEnforcedPermission
from iaso.api.query_params import APP_ID, APP_VERSION
from iaso.models import Project


@extend_schema(tags=["Mobile", "Check version"])
class CheckVersionViewSet(ViewSet):
    """Check Version API

    This API is open to anonymous users:

    /api/mobile/checkversion/

    `GET /api/mobile/checkversion/?app_id=some.app.id&app_version=1234`
    """

    permission_classes = [AuthenticationEnforcedPermission, permissions.IsAuthenticatedOrReadOnly]
    http_method_names = ["get", "head", "options"]
    lookup_url_kwarg = [APP_ID, APP_VERSION]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name=APP_ID,
                description="Application id",
                required=True,
                type=str,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name=APP_VERSION,
                description="Version to be tested",
                required=True,
                type=int,
                location=OpenApiParameter.QUERY,
            ),
        ],
        responses={
            204: "version provided for given app id is valid",
            400: f"parameters '{APP_ID}' or '{APP_VERSION}' were not provided or '{APP_VERSION}' is not an integer",
            404: "project for given app id doesn't exist",
            426: "version provided for given app id is **not** valid",
        },
    )
    def list(self, request: Request, *args, **kwargs):
        # region input validation
        try:
            app_id = request.GET[APP_ID]
            if app_id is None or app_id == "":
                raise ValidationError(f"parameters '{APP_ID}' is required")
        except MultiValueDictKeyError:
            raise ValidationError(f"parameters '{APP_ID}' is required") from None
        try:
            app_version = int(request.GET[APP_VERSION])
        except MultiValueDictKeyError:
            raise ValidationError(f"parameters '{APP_VERSION}' is required") from None
        except ValueError as e:
            raise ValidationError(f"parameters '{APP_VERSION}' must be an integer") from e
        # endregion

        project = get_object_or_404(Project, app_id=app_id)
        project_min_version = project.min_version

        if project_min_version is not None and app_version < project_min_version:
            return Response(data={"min_version": project_min_version}, status=status.HTTP_426_UPGRADE_REQUIRED)

        return Response(status=status.HTTP_204_NO_CONTENT)
