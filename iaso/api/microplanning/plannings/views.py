from __future__ import annotations

import typing

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from django.contrib.auth import get_user_model
from django.contrib.postgres.expressions import ArraySubquery
from django.contrib.postgres.fields import ArrayField
from django.db.models import Case, Count, F, IntegerField, OuterRef, Prefetch, Q, Value, When
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, serializers, status
from rest_framework.decorators import action
from rest_framework.renderers import BrowsableAPIRenderer, JSONRenderer

from iaso.models.microplanning.planning_configs import PlanningConfigQuerySet
from iaso.models.microplanning.plannings import PlanningQuerySet

from ..common.filters import PublishingStatusFilterBackend
from .serializers.audit import AuditPlanningSerializer
from .serializers.levels_org_unit_count import LevelOrgUnitCountRequestSerializer, LevelOrgUnitCountResponseSerializer
from .serializers.misc import PlanningReadSerializer, PlanningWriteSerializer
from .serializers.org_unit_tree import OrgUnitBuildTreeSerializer, OrgUnitTreeSerializer
from .serializers.org_unit_tree_geom import OrgUnitBuildTreeWithGeomSerializer, OrgUnitTreeWithGeomSerializer
from .serializers.planning_config.bulk import NestedPlanningConfigBulkSerializer
from .serializers.planning_config.list import NestedPlanningConfigListSerializer
from .utils import PlanningOrgUnitTreeQuerySetBuilder


if TYPE_CHECKING:
    from django_filters.filterset import BaseFilterSet
    from rest_framework.generics import BaseFilterProtocol

from rest_framework.pagination import BasePagination
from rest_framework.request import Request
from rest_framework.response import Response

from hat.audit.audit_mixin import AuditMixin
from iaso.api.common import (
    DeletionFilterBackend,
    HasPermission,
    ModelViewSet,
    Paginator,
)
from iaso.api.permission_checks import AuthenticationEnforcedPermission
from iaso.models import (
    Group,
    MissionEntityType,
    MissionOrgUnitType,
    PlanningConfig,
)
from iaso.models.microplanning import Planning
from iaso.models.missions import MissionQuerySet, MissionWithForms
from iaso.models.org_unit import OrgUnit, OrgUnitQuerySet, OrgUnitType
from iaso.permissions.core_permissions import CORE_PLANNING_READ_PERMISSION, CORE_PLANNING_WRITE_PERMISSION

from .filters import (
    PlanningDropdownFilterSet,
    PlanningOrgUnitTreeFilterSet,
    PlanningOrgUnitTreeWithGeomFilterSet,
    PlanningSearchFilterBackend,
)
from .pagination import PlanningConfigPagination, PlanningMissionPagination
from .serializers.dropdown import PlanningDropdownSerializer
from .serializers.missions.base import PlanningMissionPolymorphicListSerializer


User = get_user_model()


@extend_schema(tags=["Micro plannings", "Plannings"])
class PlanningViewSet(AuditMixin, ModelViewSet):
    permission_classes = [AuthenticationEnforcedPermission, HasPermission(CORE_PLANNING_WRITE_PERMISSION)]
    queryset = Planning.objects.all()
    ordering_fields = ["id", "name", "started_at", "ended_at", "project__name", "org_unit__name"]
    filterset_fields = {
        "name": ["icontains"],
        "started_at": ["gte", "lte"],
        "ended_at": ["gte", "lte"],
    }
    renderer_classes = [JSONRenderer, BrowsableAPIRenderer]
    audit_serializer = AuditPlanningSerializer

    @property
    def filterset_class(self) -> type[BaseFilterSet] | None:
        if self.action == "dropdown":
            return PlanningDropdownFilterSet
        if self.action == "org_unit_tree":
            return PlanningOrgUnitTreeFilterSet
        if self.action == "org_unit_tree_with_geom":
            return PlanningOrgUnitTreeWithGeomFilterSet
        return None

    @property
    def pagination_class(self) -> type[BasePagination] | None:
        if self.action == "missions":
            return PlanningMissionPagination
        if self.action == "configs":
            return PlanningConfigPagination
        if self.action == "dropdown":
            return None
        if self.action == "org_unit_tree":
            return None
        if self.action == "org_unit_tree_with_geom":
            return None
        if self.action == "levels_org_unit_count":
            return None
        return Paginator

    @property
    def include_results_key_if_not_paginated(self) -> bool:
        if self.action in ["missions", "configs"]:
            return True
        return False

    @property
    def filter_backends(
        self,
    ) -> Sequence[type[filters.BaseFilterBackend] | type[BaseFilterProtocol]]:
        if self.action == "dropdown":
            return [filters.OrderingFilter, DjangoFilterBackend]
        if self.action == "missions":
            return []
        if self.action == "configs":
            return []
        if self.action in ["org_unit_tree", "org_unit_tree_with_geom"]:
            # only used to document level/max_depth in the schema, the action applies the filterset itself
            return [DjangoFilterBackend]
        if self.action == "levels_org_unit_count":
            return []
        return [
            filters.OrderingFilter,
            DjangoFilterBackend,
            PublishingStatusFilterBackend,
            PlanningSearchFilterBackend,
            DeletionFilterBackend,
        ]

    def get_serializer_class(self) -> type[serializers.BaseSerializer]:
        if self.action in ["create", "update", "partial_update"]:
            return PlanningWriteSerializer
        if self.action == "dropdown":
            return PlanningDropdownSerializer
        if self.action == "missions":
            return PlanningMissionPolymorphicListSerializer
        if self.action == "configs":
            return NestedPlanningConfigListSerializer
        if self.action == "bulk_configs":
            return NestedPlanningConfigBulkSerializer
        if self.action == "org_unit_tree":
            return OrgUnitTreeSerializer
        if self.action == "org_unit_tree_with_geom":
            return OrgUnitTreeWithGeomSerializer
        return PlanningReadSerializer

    def get_serializer_context(self) -> dict[str, Any]:
        ctx = super().get_serializer_context()
        if self.action == "bulk_configs":
            ctx.update({"planning_id": self.kwargs.get("pk")})
        return ctx

    def get_queryset(self) -> PlanningQuerySet | PlanningConfigQuerySet | MissionQuerySet:
        user = typing.cast(User, self.request.user)
        qs = self.queryset.filter_for_user(user)

        if self.action not in ["destroy", "levels_org_unit_count"] and self.request.method != "GET":
            qs = qs.exclude(deprecated=True)

        if self.action == "dropdown":
            return qs.only("id", "name", "deprecated")

        if self.action == "configs":
            qs = qs.prefetch_related(
                Prefetch(
                    "configs",
                    queryset=PlanningConfig.objects.prefetch_related(
                        Prefetch("org_unit_types", queryset=OrgUnitType.objects.only("id", "name").all()),
                        Prefetch("org_unit_groups", queryset=Group.objects.only("id", "name").all()),
                    ).order_by("level"),
                )
            )
            planning = get_object_or_404(
                qs,
                pk=self.kwargs["pk"],
            )
            return planning.configs.all()

        if self.action == "bulk_configs":
            qs = qs.prefetch_related("configs")
            planning = get_object_or_404(
                qs,
                pk=self.kwargs["pk"],
            )
            return planning.configs.all()

        if self.action == "missions":
            qs = qs.prefetch_related(
                Prefetch(
                    "missions",
                    queryset=MissionWithForms.objects.all()
                    .select_polymorphic_related(MissionOrgUnitType, "org_unit_type")
                    .select_polymorphic_related(MissionEntityType, "entity_type"),
                )
            )
            planning = get_object_or_404(
                qs,
                pk=self.kwargs["pk"],
            )
            return planning.missions.all()

        if self.action == "levels_org_unit_count":
            qs = qs.select_related("org_unit").only("id", "org_unit", "org_unit__id", "org_unit__path")

            if not self.request.data:
                # optimization as if we have a body, we don't need to prefetch those - less queries, database happy

                qs = qs.prefetch_related(
                    Prefetch(
                        "configs",
                        queryset=PlanningConfig.objects.prefetch_related(
                            "org_unit_types",
                            "org_unit_groups",
                        ),
                    )
                )

            return qs

        if self.action in ["org_unit_tree", "org_unit_tree_with_geom"]:
            qs = (
                qs.prefetch_related(
                    Prefetch(
                        "configs",
                        queryset=PlanningConfig.objects.prefetch_related(
                            "org_unit_types",
                            "org_unit_groups",
                        ),
                    )
                )
                .select_related("org_unit")
                .only("id", "org_unit", "org_unit__id", "org_unit__path")
            )

            return qs

        return (
            qs.select_related("project", "org_unit", "team", "selected_sampling_result")
            .prefetch_related(
                "target_org_unit_types",
                Prefetch(
                    "missions",
                    queryset=MissionWithForms.objects.all()
                    .prefetch_related("forms")
                    .select_polymorphic_related(MissionOrgUnitType, "org_unit_type")
                    .select_polymorphic_related(MissionEntityType, "entity_type"),
                ),
            )
            .annotate(assignments_count=Count("assignment", filter=Q(assignment__deleted_at__isnull=True)))
        )

    def _read_response(self, instance, status_code=status.HTTP_200_OK):
        read_serializer = PlanningReadSerializer(instance, context=self.get_serializer_context())
        return Response(read_serializer.data, status=status_code)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return self._read_response(serializer.instance, status_code=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return self._read_response(instance)

    @extend_schema(responses={200: PlanningDropdownSerializer(many=True)})
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[AuthenticationEnforcedPermission, HasPermission(CORE_PLANNING_READ_PERMISSION)],
    )
    def dropdown(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @extend_schema(responses={200: PlanningMissionPolymorphicListSerializer(many=True)})
    @action(
        detail=True,
        methods=["get"],
        permission_classes=[AuthenticationEnforcedPermission, HasPermission(CORE_PLANNING_READ_PERMISSION)],
    )
    def missions(self, request: Request, pk=None, *args: Any, **kwargs: Any) -> Response:
        return super().list(request, *args, **kwargs)

    @extend_schema(responses={200: NestedPlanningConfigListSerializer(many=True)})
    @action(
        detail=True,
        methods=["get"],
        permission_classes=[AuthenticationEnforcedPermission, HasPermission(CORE_PLANNING_READ_PERMISSION)],
    )
    def configs(self, request: Request, pk=None, *args: Any, **kwargs: Any) -> Response:
        return super().list(request, *args, **kwargs)

    @extend_schema(
        responses=NestedPlanningConfigBulkSerializer(many=True), request=NestedPlanningConfigBulkSerializer(many=True)
    )
    @action(detail=True, methods=["put"], url_path="configs/bulk", url_name="planning-configs-bulk")
    def bulk_configs(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(data=request.data, many=True, instance=self.get_queryset())
        serializer.is_valid(raise_exception=True)
        super(ModelViewSet, self).perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_200_OK, headers=headers)

    @staticmethod
    def _build_org_unit_tree(org_units: OrgUnitQuerySet, serializer: type[serializers.BaseSerializer]) -> list[dict]:
        # Serialized at once: a serializer per org unit rebuilds its fields every time, which is many times slower.
        serialized = serializer(org_units, many=True).data
        if not serialized:
            return []

        min_depth = min(item["depth"] for item in serialized)
        nodes = {item["id"]: {**item, "children": []} for item in serialized}

        roots = []

        for node in nodes.values():
            parent = nodes.get(node["parent"])

            if parent is not None:
                parent["children"].append(node)
            elif node["depth"] == min_depth:
                roots.append(node)

        return roots

    @extend_schema(
        responses={200: OrgUnitTreeSerializer(many=True)},
    )
    @action(
        detail=True,
        methods=["get"],
        permission_classes=[AuthenticationEnforcedPermission, HasPermission(CORE_PLANNING_READ_PERMISSION)],
        url_path="org-unit-tree",
    )
    def org_unit_tree(self, request, pk=None, *args: Any, **kwargs: Any) -> Response:
        # not self.get_object(): it would run filter_queryset() and instantiate the filterset without the planning
        planning = get_object_or_404(self.get_queryset(), pk=pk)

        filterset = PlanningOrgUnitTreeFilterSet(
            data=request.query_params,
            queryset=OrgUnit.objects.filter_for_user(request.user),
            request=request,
            planning=planning,
        )
        if not filterset.is_valid():
            raise serializers.ValidationError(filterset.errors)

        data = self._build_org_unit_tree(filterset.qs, OrgUnitBuildTreeSerializer)
        return Response(data)

    @extend_schema(
        responses={200: OrgUnitTreeWithGeomSerializer(many=True)},
    )
    @action(
        detail=True,
        methods=["get"],
        permission_classes=[AuthenticationEnforcedPermission, HasPermission(CORE_PLANNING_READ_PERMISSION)],
        url_path="org-unit-tree/with-geom",
    )
    def org_unit_tree_with_geom(self, request: Request, pk=None, *args: Any, **kwargs: Any) -> Response:
        # not self.get_object(): it would run filter_queryset() and instantiate the filterset without the planning
        planning = get_object_or_404(self.get_queryset(), pk=pk)
        filterset = PlanningOrgUnitTreeWithGeomFilterSet(
            data=request.query_params,
            queryset=OrgUnit.objects.filter_for_user(request.user),
            request=request,
            planning=planning,
        )
        if not filterset.is_valid():
            raise serializers.ValidationError(filterset.errors)

        data = self._build_org_unit_tree(filterset.qs, OrgUnitBuildTreeWithGeomSerializer)
        return Response(data)

    @extend_schema(
        request=LevelOrgUnitCountRequestSerializer(many=True),
        responses={200: LevelOrgUnitCountResponseSerializer(many=True)},
    )
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[AuthenticationEnforcedPermission, HasPermission(CORE_PLANNING_READ_PERMISSION)],
        url_path="levels/org-unit-count",
    )
    def levels_org_unit_count(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """
        Endpoint to get the count of org units per level.
        If planning is passed in the body, the defaults configurations checked upon will be the planning.configs
        You're able to override the configs to check upon by passing configs in the body.

        You're able to check upon another org unit than the default root OU of the planning. But in that case, configs will have to be provided.
        In other words, root_org_unit and planning parameter in the body are mutually exclusive.

        """
        # TODO : once DRF supports QUERY HTTP method, switch to it.

        # qs = self.get_queryset()
        # planning = get_object_or_404(qs, pk=pk)

        request_serializer = LevelOrgUnitCountRequestSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        request_serializer.is_valid(raise_exception=True)

        request_data = request_serializer.validated_data

        # if the data passed is empty , we use the actual configs from the planning
        # otherwise we pass the data from serializer

        org_units_queryset = OrgUnit.objects.filter_for_user(request.user).filter(
            validation_status=OrgUnit.VALIDATION_VALID
        )

        root = (
            request_data.get("planning").org_unit if request_data.get("planning") else request_data.get("root_org_unit")
        )
        root_level = len(str(root.path).split("."))

        if not request_data.get("configs"):
            configs = request_data.get("planning").configs.all()
            processed_levels = {root_level + config.level for config in configs}
            groups_by_level = {
                root_level + config.level: list(config.org_unit_groups.values_list("pk", flat=True))
                for config in configs
            }
        else:
            configs = request_data.get("configs")
            processed_levels = {root_level + x["level"] for x in configs}
            groups_by_level = {
                root_level + config["level"]: [x.pk for x in config.get("org_unit_groups", [])] for config in configs
            }
            types_by_level = {
                root_level + config["level"]: [x.pk for x in config.get("org_unit_types", [])] for config in configs
            }

        if processed_levels:
            configured_group_ids = Case(
                *[
                    When(
                        depth=depth,
                        then=ArraySubquery(
                            OrgUnit.groups.through.objects.filter(
                                orgunit_id=OuterRef("pk"),
                                group_id__in=group_ids,
                            )
                            .order_by()
                            .values("group_id")
                        ),
                    )
                    for depth, group_ids in groups_by_level.items()
                ],
                default=Value([], output_field=ArrayField(IntegerField())),
                output_field=ArrayField(IntegerField()),
            )

            configured_type_id = Case(
                *[
                    When(
                        depth=depth,
                        org_unit_type_id__in=type_ids,
                        then=F("org_unit_type_id"),
                    )
                    for depth, type_ids in types_by_level.items()
                ],
                default=Value(None),
                output_field=IntegerField(),
            )

            filtered_qs = (
                PlanningOrgUnitTreeQuerySetBuilder()
                .build_queryset(
                    queryset=org_units_queryset,
                    root=root,
                    processed_levels=processed_levels,
                    configs=configs,
                    max_depth=(max(processed_levels) + root_level) if processed_levels else 0,
                )
                .only("pk", "depth")
                .values("depth")
                .annotate(count=Count("pk"))
                .order_by("depth")
            )

            unfiltered_qs = PlanningOrgUnitTreeQuerySetBuilder().build_queryset(
                queryset=org_units_queryset,
                root=root,
                processed_levels=set(),
                configs=[],
                max_depth=(max(processed_levels) + root_level) if processed_levels else 0,
            )
            print(list(unfiltered_qs))
            group_qs = (
                unfiltered_qs.annotate(configured_group_ids=configured_group_ids)
                .values("depth", "configured_group_ids")
                .order_by("depth", "configured_group_ids")
            )
            type_qs = (
                unfiltered_qs.annotate(configured_type_ids=configured_type_id)
                .values("depth", "configured_type_ids")
                .order_by("depth", "configured_type_ids")
            )
            print(list(group_qs))
            print(list(type_qs))

        print(list(filtered_qs))
        response_serializer = LevelOrgUnitCountResponseSerializer(
            filtered_qs, many=True, context={**self.get_serializer_context(), "root_level": root_level}
        )
        return Response(response_serializer.data)
