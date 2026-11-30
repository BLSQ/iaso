from django.contrib.auth.models import User
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, permissions, serializers, status
from rest_framework.response import Response

import iaso.models.base as base

from iaso.api.common import HasPermission, ModelViewSet, Paginator, TimestampField
from iaso.api.deduplication.filters import (
    AnalysesAlgorithmFilterBackend,
    AnalysesStartDateEndDateFilterBackend,
    AnalysesStatusFilterBackend,
    AnalysesUsersFilterBackend,
)
from iaso.models import EntityDuplicateAnalyzis, EntityType
from iaso.models.deduplication import PossibleAlgorithms
from iaso.permissions.core_permissions import (
    CORE_ENTITIES_DUPLICATES_READ_PERMISSION,
    CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION,
)
from iaso.tasks.run_deduplication_algo import (
    get_deduplication_aglo_default_parameters,
    run_deduplication_algo,
)


class AnalyzePostBodySerializer(serializers.Serializer):
    algorithm = serializers.ChoiceField(choices=PossibleAlgorithms.choices)
    entity_type_id = serializers.CharField()
    fields = serializers.ListField(child=serializers.CharField())  # type: ignore
    parameters = serializers.ListField(child=serializers.DictField())

    def validate(self, data):
        data = super().validate(data)

        try:
            e_type = EntityType.objects.select_related("reference_form").get(pk=data["entity_type_id"])
        except EntityType.DoesNotExist:
            raise serializers.ValidationError("Entity type does not exist.") from None

        possible_fields = e_type.reference_form.possible_fields

        for f_name in data["fields"]:
            field = next((f for f in possible_fields if f["name"] == f_name), None)
            if not field:
                raise serializers.ValidationError(f"Field `{f_name}` does not exist on reference form.")

            if field["type"] not in EntityDuplicateAnalyzis.SUPPORTED_FIELD_TYPES:
                raise serializers.ValidationError(f"Field `{f_name}` has an unsupported type `{field['type']}`.")

        return data


class EntityDuplicateAnalyzisSerializer(serializers.ModelSerializer):
    class Meta:
        model = EntityDuplicateAnalyzis
        fields = "__all__"


class UserNestedSerializer(serializers.ModelSerializer):
    class Meta:
        model = User

        fields = ["id", "username"]


class EntityDuplicateAnalyzisDetailSerializer(serializers.ModelSerializer):
    status = serializers.ChoiceField(source="task.status", choices=base.STATUS_TYPE_CHOICES)
    started_at = TimestampField(read_only=True, source="task.started_at")
    created_by = UserNestedSerializer(source="task.launcher")
    task_id = serializers.IntegerField(source="task.id")
    result_message = serializers.CharField(source="task.progress_message")
    entity_type_id = serializers.SerializerMethodField()
    fields = serializers.SerializerMethodField(method_name="get_the_fields")  # type: ignore
    parameters = serializers.SerializerMethodField()
    created_at = TimestampField(read_only=True, source="task.created_at")

    def get_entity_type_id(self, obj):
        return obj.metadata["entity_type_id"]

    def get_parameters(self, obj):
        return obj.metadata.get("parameters", {})

    def get_the_fields(self, obj):
        return obj.metadata.get("fields", [])

    class Meta:
        model = EntityDuplicateAnalyzis
        fields = [
            "id",
            "status",
            "started_at",
            "created_by",
            "algorithm",
            "entity_type_id",
            "fields",
            "parameters",
            "finished_at",
            "created_at",
            "finished_at",
            "task_id",
            "result_message",
        ]


@extend_schema(tags=["Entity duplicates", "Entity duplicates analysis"])
class EntityDuplicateAnalyzisViewSet(ModelViewSet):
    """
    Entity Duplicates API

    GET /api/entityduplicates/analyzes : Provides an API to retrieve the list of running and finished analyzes
    POST /api/entityduplicates/analyzes : Provides an API to launch a duplicate analyzes
    GET /api/entityduplicates/analyzes/{id} : Provides an API to retrieve the status of an analyze
    PATCH /api/entityduplicates/analyzes/{id} : Provides an API to change the status of an analyze
    DELETE /api/entityduplicates/analyzes/{id} : Provides an API to delete the possible duplicates of an analyze
    """

    filter_backends = [
        filters.OrderingFilter,
        AnalysesAlgorithmFilterBackend,
        DjangoFilterBackend,
        AnalysesStartDateEndDateFilterBackend,
        AnalysesStatusFilterBackend,
        AnalysesUsersFilterBackend,
    ]
    ordering_fields = ["created_at", "finished_at", "id"]
    results_key = "results"
    pagination_class = Paginator

    def get_queryset(self):
        user_account = self.request.user.iaso_profile.account
        return EntityDuplicateAnalyzis.objects.filter(task__account=user_account).select_related("task").all()

    def get_permissions(self):
        permission_classes = [permissions.IsAuthenticated, HasPermission(CORE_ENTITIES_DUPLICATES_READ_PERMISSION)]
        if self.action in ["partial_update", "destroy", "create"]:
            permission_classes += [HasPermission(CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION)]
        return [permission() for permission in permission_classes]

    def get_serializer_class(self):
        if self.action == "retrieve" or self.action == "list":
            return EntityDuplicateAnalyzisDetailSerializer
        return EntityDuplicateAnalyzisSerializer

    def partial_update(self, request, pk=None, *args, **kwargs):
        """
        PATCH /api/entityduplicates_analyzes/{id}/
        Provides an API to change the status of an analyze
        Send {"status": "QUEUED"} or {"status": "KILLED"} to change the status of the analyze
        Only allowed transitions are "KILLED" -> "QUEUED" and "QUEUED", "RUNNING" -> "KILLED"
        Needs iaso_entity_duplicates_write permission
        """

        if not request.user.has_perm(CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION.full_name()):
            return Response(status=status.HTTP_403_FORBIDDEN)

        try:
            eda = EntityDuplicateAnalyzis.objects.get(pk=pk)
        except:
            return Response(status=status.HTTP_404_NOT_FOUND)

        if eda.task.status == base.KILLED and request.data["status"] == base.QUEUED:
            eda.task.status = base.QUEUED
            eda.task.save()
            return Response(status=status.HTTP_200_OK)

        if eda.task.status in [base.QUEUED, base.RUNNING] and request.data["status"] == base.KILLED:
            eda.task.status = base.KILLED
            eda.task.save()
            return Response(status=status.HTTP_200_OK)

        return Response(
            status=status.HTTP_400_BAD_REQUEST,
            data={
                "error": "Invalid status transition, only allowed are KILLED -> QUEUED and QUEUED, RUNNING -> KILLED"
            },
        )

    def destroy(self, request, pk=None, *args, **kwargs):
        """
        DELETE /api/entityduplicates_analyzes/{id}/
        Provides an API to delete the possible duplicates of an analyze
        Needs iaso_entity_duplicates_write permission
        """
        if not request.user.has_perm(CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION.full_name()):
            return Response(status=status.HTTP_403_FORBIDDEN)

        try:
            obj = EntityDuplicateAnalyzis.objects.get(pk=pk)

        except EntityDuplicateAnalyzis.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

        obj.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=AnalyzePostBodySerializer,
    )
    def create(self, request, *args, **kwargs):
        """
        POST /api/entityduplicates_analyzes/
        example body:
        {
            "algorithm": "namesim", "invert"
            "entity_type_id": String,
            "fields": String[],
            "parameters": {}, #vary for each algorithm
        }
        Provides an API to launch a duplicate analyzes
        Needs iaso_entity_duplicates_write permission
        """

        if not request.user.has_perm(CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION.full_name()):
            return Response(status=status.HTTP_403_FORBIDDEN)

        serializer = AnalyzePostBodySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        algo_name = data["algorithm"]
        default_parameters = get_deduplication_aglo_default_parameters(algo_name=algo_name)
        algo_params = {
            "entity_type_id": data["entity_type_id"],
            "fields": data["fields"],
            "parameters": default_parameters | {param["name"]: param["value"] for param in data["parameters"]},
        }

        task = run_deduplication_algo(algo_name=algo_name, algo_params=algo_params, user=request.user)

        analyze = EntityDuplicateAnalyzis.objects.create(algorithm=algo_name, metadata=algo_params, task=task)
        analyze.save()

        return Response({"analyze_id": analyze.pk}, status=status.HTTP_201_CREATED)
