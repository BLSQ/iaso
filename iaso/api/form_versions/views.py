from django.db.models import BooleanField, CharField, Count, Exists, F, OuterRef, Q, TextField, Value
from django.db.models.expressions import Case, When
from django.db.models.functions import Concat
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, parsers
from rest_framework.decorators import action
from rest_framework.response import Response

from dynamic_fields.filter_backends import DynamicFieldsFilterBackendBackwardCompatible
from iaso.api.common import ModelViewSet
from iaso.api.form_versions.configuration_impacts import compute_configuration_impacts
from iaso.api.form_versions.permissions import HasFormVersionPermission
from iaso.api.form_versions.serializers import (
    FormVersionDiffSerializer,
    FormVersionPreviewSerializer,
    FormVersionSerializer,
)
from iaso.api.query_params import APP_ID
from iaso.api.serializers import AppIdSerializer
from iaso.models import FeatureFlag, FormVersion, Project
from iaso.odk.diff import compute_form_version_diff
from iaso.utils.dates import get_beginning_of_day, get_end_of_day
from iaso.utils.doc import format_doc


@extend_schema(tags=["Form versions"])
@format_doc(APP_ID=APP_ID, REQUIRE_AUTHENTICATION=FeatureFlag.REQUIRE_AUTHENTICATION)
class FormVersionsViewSet(ModelViewSet):
    """Form versions API

    This API is open to anonymous users only if `{REQUIRE_AUTHENTICATION}` is not set and an `{APP_ID}`
    parameter is given.

    GET /api/formversions/
    GET /api/formversions/<id>
    POST /api/formversions/
    PUT /api/formversions/<id>  -- can only update start_period and end_period
    PATCH /api/formversions/<id>  -- can only update start_period and end_period
    """

    serializer_class = FormVersionSerializer
    permission_classes = [HasFormVersionPermission]
    results_key = "form_versions"
    queryset = FormVersion.objects.all()
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser)
    http_method_names = ["get", "put", "post", "head", "options", "trace", "patch"]
    filter_backends = [DjangoFilterBackend, DynamicFieldsFilterBackendBackwardCompatible]

    def get_serializer_class(self):
        if self.action == "preview":
            return FormVersionPreviewSerializer
        return FormVersionSerializer

    def get_queryset(self):
        orders = self.request.query_params.get("order", "full_name").split(",")
        mapped_filter = self.request.query_params.get("mapped", "")

        app_id = AppIdSerializer(data=self.request.query_params).get_app_id(raise_exception=False)
        if app_id is not None:
            try:
                Project.objects.get_for_user_and_app_id(user=self.request.user, app_id=app_id)
            except Project.DoesNotExist:
                if self.request.user.is_anonymous:
                    raise exceptions.NotAuthenticated from None
                raise exceptions.NotFound(f"Project not found for {app_id}") from None
            queryset = FormVersion.objects.filter(
                Exists(Project.objects.filter(app_id=app_id, forms=OuterRef("form_id"))),
                form__derived=False,
            )
        elif self.request.user.is_anonymous:
            raise exceptions.NotAuthenticated
        else:
            profile = self.request.user.iaso_profile
            queryset = FormVersion.objects.filter(
                Exists(Project.objects.filter(account=profile.account, forms=OuterRef("form_id")))
            )

        # We don't send versions for deleted forms
        queryset = queryset.filter(form__deleted_at=None)
        search_name = self.request.query_params.get("search_name", None)
        if search_name:
            queryset = queryset.annotate(
                full_name=Concat(
                    F("form__name"),
                    Value(" - "),
                    F("version_id"),
                    output_field=CharField(),
                )
            ).filter(full_name__icontains=search_name)

        form_id = self.request.query_params.get("form_id", None)
        if form_id:
            queryset = queryset.filter(form__id=form_id)
        form_ids = self.request.query_params.get("form_ids", None)
        if form_ids:
            queryset = queryset.filter(form_id__in=form_ids.split(","))
        version_id = self.request.query_params.get("version_id", None)
        if version_id:
            queryset = queryset.filter(version_id=version_id)
        queryset = self._filter_by_authors_and_dates(queryset)

        queryset = queryset.annotate(
            full_name=Concat("form__name", Value(" - V"), "version_id", output_field=TextField())
        )

        queryset = queryset.annotate(mapping_versions_count=Count("mapping_versions"))

        queryset = queryset.annotate(
            mapped=Case(When(mapping_versions_count__gt=0, then=True), default=False, output_field=BooleanField())
        )

        if mapped_filter:
            queryset = queryset.filter(mapped=(mapped_filter == "true"))

        queryset = queryset.select_related("form", "created_by", "updated_by").prefetch_related("mapping_versions")

        queryset = queryset.order_by(*orders)

        return queryset

    def _filter_by_authors_and_dates(self, queryset):
        """Filters of the versions table: `created_by_ids` (comma separated user ids) and `created_in` (yyyy-MM-dd):
        the versions created or updated that day."""
        query_params = self.request.query_params
        created_by_ids = query_params.get("created_by_ids")
        if created_by_ids:
            try:
                user_ids = [int(user_id) for user_id in created_by_ids.split(",")]
            except ValueError:
                raise exceptions.ValidationError(
                    f"Parameter 'created_by_ids' must be a comma separated list of ids, received '{created_by_ids}'"
                ) from None
            queryset = queryset.filter(created_by_id__in=user_ids)

        created_in = query_params.get("created_in")
        if created_in:
            day_start = get_beginning_of_day(created_in, "created_in")
            day_end = get_end_of_day(created_in, "created_in")
            queryset = queryset.filter(
                Q(created_at__range=(day_start, day_end)) | Q(updated_at__range=(day_start, day_end))
            )
        return queryset

    @extend_schema(responses={200: FormVersionDiffSerializer})
    @action(detail=False, methods=["post"], url_path="preview")
    def preview(self, request, *args, **kwargs):
        """Return a diff of questions added/removed compared to the latest version without saving, and the
        configuration reading the removed or modified ones."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        previous_form_version = serializer.validated_data["previous_form_version"]
        diff = compute_form_version_diff(
            previous_form_version=previous_form_version,
            survey=serializer.validated_data["survey"],
        )
        diff["configuration_impacts"] = (
            compute_configuration_impacts(
                previous_form_version,
                removed_question_names={q["name"] for q in diff["removed_questions"]},
                modified_question_names={q["name"] for q in diff["modified_questions"]},
            )
            if previous_form_version
            else []
        )
        return Response(FormVersionDiffSerializer(diff).data)
