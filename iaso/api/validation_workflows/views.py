from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.renderers import BrowsableAPIRenderer, JSONRenderer
from rest_framework.response import Response

from iaso.api.common import ModelViewSet
from iaso.api.common.permissions import HasModulePermission
from iaso.api.validation_workflows.filters import ValidationWorkflowListFilter
from iaso.api.validation_workflows.pagination import ValidationWorkflowPagination
from iaso.api.validation_workflows.permissions import HasSubmissionPermission, HasValidationWorkflowPermission
from iaso.api.validation_workflows.serializers.create import ValidationWorkflowCreateSerializer
from iaso.api.validation_workflows.serializers.dropdown import ValidationWorkflowDropdownSerializer
from iaso.api.validation_workflows.serializers.duplicate import ValidationWorkflowDuplicateSerializer
from iaso.api.validation_workflows.serializers.list import ValidationWorkflowListSerializer
from iaso.api.validation_workflows.serializers.retrieve import ValidationWorkflowRetrieveSerializer
from iaso.api.validation_workflows.serializers.update import ValidationWorkflowUpdateSerializer
from iaso.models import ValidationNode, ValidationNodeTemplate, ValidationWorkflow
from iaso.modules import MODULE_VALIDATION_WORKFLOW


@extend_schema(tags=["Validation workflows"])
class ValidationWorkflowViewSet(ModelViewSet):
    permission_classes = [
        permissions.IsAuthenticated,
        HasValidationWorkflowPermission,
        HasModulePermission(MODULE_VALIDATION_WORKFLOW),
    ]
    filter_backends = [OrderingFilter, DjangoFilterBackend]
    pagination_class = ValidationWorkflowPagination
    http_method_names = ["get", "post", "put", "patch", "delete"]
    lookup_field = "slug"
    lookup_url_kwarg = "slug"
    filterset_class = ValidationWorkflowListFilter
    renderer_classes = [JSONRenderer, BrowsableAPIRenderer]

    def get_serializer_class(self):
        if self.action == "list":
            return ValidationWorkflowListSerializer
        if self.action == "dropdown":
            return ValidationWorkflowDropdownSerializer
        if self.action == "duplicate":
            return ValidationWorkflowDuplicateSerializer
        if self.action == "create":
            return ValidationWorkflowCreateSerializer
        if self.action == "retrieve":
            return ValidationWorkflowRetrieveSerializer
        if self.action in ["update", "partial_update"]:
            return ValidationWorkflowUpdateSerializer
        raise NotImplementedError(f"Serializer not implemented for action {self.action}")

    def get_queryset(self):
        account = self.request.user.iaso_profile.account
        qs = ValidationWorkflow.objects.filter(account=account).select_related("account")
        if self.action == "list":
            qs = (
                qs.prefetch_related(
                    "form_set",
                    Prefetch(
                        "node_templates",
                        ValidationNodeTemplate.objects.prefetch_related(
                            "next_node_templates", "previous_node_templates", "roles_required__group"
                        ),
                    ),
                )
                .select_related("created_by", "updated_by")
                .annotate(
                    form_count=Count(
                        "form_set__instances",
                        filter=Q(form_set__validation_workflow__account=account, form_set__deleted_at__isnull=True),
                        distinct=True,
                    ),
                    linked_forms_count=Count("form_set", filter=Q(form_set__deleted_at__isnull=True), distinct=True),
                )
            )
        if self.action == "duplicate":
            qs = qs.prefetch_related(
                Prefetch(
                    "node_templates",
                    ValidationNodeTemplate.objects.prefetch_related("roles_required", "next_node_templates"),
                )
            )
        if self.action == "retrieve":
            qs = (
                qs.prefetch_related(
                    Prefetch(
                        "node_templates",
                        ValidationNodeTemplate.objects.prefetch_related(
                            "next_node_templates", "previous_node_templates", "roles_required", "roles_required__group"
                        ),
                    ),
                    "form_set",
                )
                .select_related("created_by", "updated_by")
                .annotate(
                    has_processes=Exists(
                        ValidationNode.objects.filter(instance__form__validation_workflow=OuterRef("pk"))
                    ),
                )
            )
        return qs

    @extend_schema(responses=ValidationWorkflowDropdownSerializer(many=True))
    @action(detail=False, methods=["get"], permission_classes=[HasSubmissionPermission], pagination_class=None)
    def dropdown(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @extend_schema(request=None, responses={status.HTTP_201_CREATED: ValidationWorkflowDuplicateSerializer})
    @action(detail=True, methods=["post"])
    def duplicate(self, request, *args, **kwargs):
        serializer = self.get_serializer(self.get_object(), data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()  # the instance is then the copy
        return Response(serializer.data, status=status.HTTP_201_CREATED)
