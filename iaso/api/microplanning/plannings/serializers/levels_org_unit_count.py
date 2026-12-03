from typing import Any

from django.db.models import Prefetch
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field, extend_schema_serializer
from rest_framework import serializers

from iaso.api.common.serializer import ListQueryOptimizedSerializer
from iaso.api.common.serializer_fields import IasoPrimaryKeyRelatedField
from iaso.models import Group, OrgUnit, OrgUnitType, Planning, PlanningConfig


class NestedConfigSerializer(serializers.Serializer):
    class Meta:
        list_serializer_class = ListQueryOptimizedSerializer

    level = serializers.IntegerField(required=True, min_value=1, write_only=True)
    org_unit_types = IasoPrimaryKeyRelatedField(
        many=True,
        write_only=True,
        allow_null=True,
        allow_empty=True,
        queryset=OrgUnitType.objects.none(),
        required=False,
    )
    org_unit_groups = IasoPrimaryKeyRelatedField(
        many=True, write_only=True, allow_null=True, allow_empty=True, queryset=Group.objects.none(), required=False
    )


@extend_schema_serializer(component_name="LevelOrgUnitCount")
class LevelOrgUnitCountRequestSerializer(serializers.Serializer):
    planning = IasoPrimaryKeyRelatedField(
        queryset=Planning.objects.none(), write_only=True, allow_null=True, required=False
    )
    root_org_unit = IasoPrimaryKeyRelatedField(
        queryset=OrgUnit.objects.none(), write_only=True, allow_null=True, required=False
    )
    configs = NestedConfigSerializer(many=True, allow_empty=False, required=False, allow_null=True, write_only=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = getattr(self.context.get("request", None), "user", None)
        if hasattr(self, "initial_data"):
            has_configs = self.initial_data.get("configs")
        else:
            has_configs = self.data.get("configs")

        if user:
            planning_qs = (
                Planning.objects.filter_for_user(user)
                .select_related("org_unit")
                .only("id", "org_unit", "org_unit__id", "org_unit__path")
            )
            if not has_configs:
                planning_qs = planning_qs.prefetch_related(
                    Prefetch(
                        "configs",
                        queryset=PlanningConfig.objects.prefetch_related(
                            "org_unit_types",
                            "org_unit_groups",
                        ),
                    )
                )
            self.fields["planning"].queryset = planning_qs
            self.fields["root_org_unit"].queryset = (
                OrgUnit.objects.filter_for_user(user)
                .only("id", "path")
                .filter(validation_status=OrgUnit.VALIDATION_VALID)
            )

            nested_config_serializers_fields = self.fields["configs"].child.fields

            nested_config_serializers_fields[
                "org_unit_types"
            ].child_relation.queryset = OrgUnitType.objects.filter_for_user_and_app_id(user, distinct=True).only("id")
            nested_config_serializers_fields["org_unit_groups"].child_relation.queryset = Group.objects.filter_for_user(
                user
            ).only("id")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        root_org_unit, planning, configs = attrs.get("root_org_unit"), attrs.get("planning"), attrs.get("configs")

        if (root_org_unit and planning) or (not root_org_unit and not planning):
            raise serializers.ValidationError(_("Exactly one of planning or root org unit must be set."))

        if not planning and not configs:
            raise serializers.ValidationError(_("You must provide configurations if planning is not provided."))

        return attrs


class LevelOrgUnitCountResponseSerializer(serializers.Serializer):
    level = serializers.SerializerMethodField()
    depth = serializers.IntegerField(read_only=True)
    count = serializers.IntegerField(read_only=True)

    @extend_schema_field(serializers.IntegerField)
    def get_level(self, obj: dict) -> int:
        root_level = self.context.get("root_level", 0)
        return obj.get("depth", 0) - root_level
