from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from iaso.exports.cleaning_file_response import CleaningFileResponse
from iaso.models import DataSource, SourceVersion
from iaso.permissions.core_permissions import (
    CORE_LINKS_PERMISSION,
    CORE_MAPPINGS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION,
    CORE_ORG_UNITS_READ_PERMISSION,
    CORE_SOURCE_PERMISSION,
    CORE_SOURCE_WRITE_PERMISSION,
)

from ..utils.doc import format_doc
from .common import HasPermission, ModelViewSet
from .source_versions_serializers import DiffSerializer, ExportSerializer
from .tasks.serializers import TaskSerializer


class SourceVersionSerializer(serializers.ModelSerializer):
    """Source versions API

    This API is restricted to authenticated users (no specific permission check)

    GET /api/sourceversions/
    """

    data_source_name: serializers.SlugRelatedField = serializers.SlugRelatedField(
        source="data_source", slug_field="name", read_only=True
    )

    # Default version for source not global
    is_default = serializers.SerializerMethodField()

    def get_is_default(self, source_version: SourceVersion) -> bool:
        return source_version.data_source.default_version == source_version

    tree_config_status_fields = serializers.ListField(
        child=serializers.CharField(), source="data_source.tree_config_status_fields", read_only=True
    )

    class Meta:
        model = SourceVersion
        fields = [
            "id",
            "data_source",
            "number",
            "description",
            "created_at",
            "updated_at",
            "data_source_name",
            "is_default",
            "org_units_count",
            "tree_config_status_fields",
        ]

    def validate_data_source(self, value):
        """
        Check that data source belongs to the account
        """
        account = self.context["request"].user.iaso_profile.account
        sources = DataSource.objects.filter(projects__account=account)

        if value not in sources:
            raise serializers.ValidationError("Source does not belong to this account ")
        return value

    org_units_count = serializers.SerializerMethodField()

    def get_org_units_count(self, source_version: SourceVersion):
        return source_version.orgunit_set.count()


class SourceVersionsDropdownSerializer(serializers.ModelSerializer):
    data_source_name: serializers.SlugRelatedField = serializers.SlugRelatedField(
        source="data_source", slug_field="name", read_only=True
    )

    class Meta:
        model = SourceVersion
        fields = ["id", "data_source", "number", "data_source_name"]
        read_only_fields = ["id", "data_source", "number", "data_source_name"]


@extend_schema(tags=["Source versions"])
@format_doc(
    CORE_MAPPINGS_PERMISSION=CORE_MAPPINGS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION=CORE_ORG_UNITS_PERMISSION,
    CORE_ORG_UNITS_READ_PERMISSION=CORE_ORG_UNITS_READ_PERMISSION,
    CORE_LINKS_PERMISSION=CORE_LINKS_PERMISSION,
)
class SourceVersionViewSet(ModelViewSet):
    """Data source API

    This API is restricted to authenticated users having at least one of the "{CORE_MAPPINGS_PERMISSION}",
    "{CORE_ORG_UNITS_PERMISSION}","{CORE_ORG_UNITS_READ_PERMISSION}", and "{CORE_LINKS_PERMISSION}" permissions

    GET /api/sourceversions/
    GET /api/sourceversions/<id>
    """

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [permissions.IsAuthenticated(), HasPermission(CORE_SOURCE_WRITE_PERMISSION)()]

        source_id = self.kwargs.get("pk", None)
        # a public source's versions can be read by anyone (writes are handled above)
        if source_id and SourceVersion.objects.filter(id=source_id, data_source__public=True).exists():
            return []

        return [permission() for permission in self.permission_classes]

    permission_classes = [
        permissions.IsAuthenticated,
        HasPermission(
            CORE_MAPPINGS_PERMISSION,
            CORE_ORG_UNITS_PERMISSION,
            CORE_ORG_UNITS_READ_PERMISSION,
            CORE_LINKS_PERMISSION,
            CORE_SOURCE_PERMISSION,
        ),
    ]
    serializer_class = SourceVersionSerializer
    results_key = "versions"
    queryset = DataSource.objects.all()
    http_method_names = ["get", "post", "put", "head", "options", "trace", "delete"]

    def get_queryset(self):
        profile = self.request.user.iaso_profile if not self.request.user.is_anonymous else None

        if profile:
            versions = SourceVersion.objects.filter(data_source__projects__account=profile.account).prefetch_related(
                "data_source"
            )
        else:
            versions = SourceVersion.objects.filter(data_source__public=True).prefetch_related("data_source")

        source_id = self.kwargs.get("source", None)
        if source_id:
            versions = versions.filter(data_source_id=source_id)

        return versions.order_by("id").distinct()

    def create(self, request, *args, **kwargs):
        """Create a new source version

        The version number is obtained from the latest version number by adding 1
        When the is not yet source version, the new one will get 1 as number

        POST /api/sourceversions/
        """
        version_data = request.data
        description = version_data["description"]
        data_source_id = version_data["data_source_id"]

        account = request.user.iaso_profile.account
        data_source = get_object_or_404(
            DataSource.objects.filter(projects__account=account).distinct(), id=data_source_id
        )
        try:
            latest_version_number = SourceVersion.objects.filter(data_source_id=data_source).latest("number").number
        except SourceVersion.DoesNotExist:
            latest_version_number = None

        new_version_number = latest_version_number + 1 if latest_version_number else 1
        new_source_version = SourceVersion.objects.create(
            data_source=data_source, number=new_version_number, description=description
        )

        new_source_version.save()

        serializer = SourceVersionSerializer(new_source_version)

        return Response(serializer.data)

    @action(methods=["GET", "POST"], detail=False, serializer_class=DiffSerializer, url_path="diff.csv")
    def diff_csv(self, request):
        serializer: DiffSerializer = self.get_serializer(
            data=request.data if request.method == "POST" else request.query_params
        )
        serializer.is_valid(raise_exception=True)
        filename = "comparison.csv"
        tmp = serializer.generate_csv()
        response = CleaningFileResponse(tmp.name, as_attachment=True, filename=filename)
        return response

    @action(methods=["POST"], detail=False, serializer_class=ExportSerializer)
    def export_dhis2(self, request):
        """Export diff between two source to the DHIS2 server"""
        serializer: ExportSerializer = self.get_serializer(
            data=request.data if request.method == "POST" else request.query_params
        )

        serializer.is_valid(raise_exception=True)
        task = serializer.launch_export(user=request.user)
        return Response({"task": TaskSerializer(instance=task).data})

    @action(methods=["GET"], detail=False, serializer_class=SourceVersionsDropdownSerializer)
    def dropdown(self, request, *args):
        """To be used in dropdowns (filters)

        * Read only
        """

        queryset = self.get_queryset()
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
