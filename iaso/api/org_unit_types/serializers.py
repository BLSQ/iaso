import typing

from django.db.models import Q
from rest_framework import serializers

from dynamic_fields.serializer import DynamicFieldsModelSerializerBackwardCompatible
from iaso.models import Form, OrgUnit, OrgUnitType, Project

from ..common import TimestampField
from ..forms.serializers import FormSerializer
from ..projects.serializers import ProjectSerializer


def get_parents(type_id, relation_name="sub_unit_types", parents_ids=None):
    """
    Returns the ids of all the ancestors of an org unit type through relation_name
    ("sub_unit_types" or "allow_creating_sub_unit_types").
    """
    if parents_ids is None:
        parents_ids = []
    if type_id is not None:
        queryset = OrgUnitType.objects.filter(**{f"{relation_name}__id": type_id}).values_list("id", flat=True)
        for parent_id in queryset:
            if parent_id not in parents_ids:
                parents_ids.append(parent_id)
                get_parents(parent_id, relation_name, parents_ids)
    return parents_ids


def get_sub_types_errors(type_id, sub_types, relation_name):
    """Returns the names of the sub types creating a loop: the type itself or one of its ancestors."""
    if not sub_types:
        return []
    parents = get_parents(type_id, relation_name)
    return [sub_type.name for sub_type in sub_types if sub_type.id == type_id or sub_type.id in parents]


class CreateInUserOrganizationMixin:
    def create(self, validated_data):
        validated_data["organization"] = self.context["request"].user.iaso_profile.account.organization
        return super().create(validated_data)


class UpdateOnlyCallerAccountLinksMixin:
    """
    An org unit type can be used by several accounts of an organization: an update replaces only the
    projects and reference forms of the caller's account, other accounts' links are left alone.
    """

    def update(self, instance, validated_data):
        account = self.context["request"].user.iaso_profile.account
        projects = validated_data.pop("projects", None)
        reference_forms = validated_data.pop("reference_forms", None)
        instance = super().update(instance, validated_data)
        if projects is not None:
            self._replace_account_links(instance.projects, projects, Project.objects.filter(account=account))
        if reference_forms is not None:
            self._replace_account_links(
                instance.reference_forms, reference_forms, Form.objects.filter(projects__account=account)
            )
        return instance

    @staticmethod
    def _replace_account_links(manager, new_objects, account_objects):
        manager.remove(*manager.filter(id__in=account_objects).exclude(id__in=[obj.id for obj in new_objects]))
        manager.add(*new_objects)


def validate_reference_forms(data):
    """
    Validate that reference forms are linked to the right project.
    """
    reference_forms_ids = [form.pk for form in data.get("reference_forms", [])]
    projects_forms_ids = Form.objects.filter(projects__in=data.get("projects", [])).values_list("id", flat=True)
    forms_not_in_projects_forms = set(reference_forms_ids) - set(projects_forms_ids)
    if forms_not_in_projects_forms:
        raise serializers.ValidationError({"reference_forms_ids": "Invalid reference forms ids"})
    return data


# Kept for the mobile
class OrgUnitTypeSerializerV1(
    CreateInUserOrganizationMixin, UpdateOnlyCallerAccountLinksMixin, DynamicFieldsModelSerializerBackwardCompatible
):
    """
    V1 kept for mobile where sub_types is actually `allow_creating_sub_unit_types`

    As requested by the mobile app development team, the `reference_forms` field
    is not exposed here but on `FormSerializer`.
    """

    class Meta:
        model = OrgUnitType
        fields = [
            "id",
            "name",
            "short_name",
            "depth",
            "projects",
            "project_ids",
            "sub_unit_types",
            "sub_unit_type_ids",
            "created_at",
            "updated_at",
            "units_count",
        ]
        read_only_fields = ["id", "projects", "sub_unit_types", "created_at", "updated_at", "units_count"]

    projects = ProjectSerializer(many=True, read_only=True)
    project_ids = serializers.PrimaryKeyRelatedField(
        source="projects", write_only=True, many=True, queryset=Project.objects.all(), allow_empty=False
    )
    sub_unit_types = serializers.SerializerMethodField(read_only=True)
    sub_unit_type_ids = serializers.PrimaryKeyRelatedField(
        source="allow_creating_sub_unit_types",
        write_only=True,
        many=True,
        allow_empty=True,
        queryset=OrgUnitType.objects.all(),
    )
    created_at = TimestampField(read_only=True)
    updated_at = TimestampField(read_only=True)
    units_count = serializers.SerializerMethodField(read_only=True)

    # Fixme make this directly in db !
    def get_units_count(self, obj: OrgUnitType):
        # Show count if it's a detail view OR if with_units_count parameter is present
        if self.context.get("view_action") == "retrieve" or self.context["request"].query_params.get(
            "with_units_count"
        ):
            orgUnits = OrgUnit.objects.filter_for_user_and_app_id(
                self.context["request"].user, self.context["request"].query_params.get("app_id")
            ).filter(Q(org_unit_type__id=obj.id))
            return orgUnits.count()
        return None

    def get_sub_unit_types(self, obj: OrgUnitType):
        # Filter sub unit types to show only visible items for the current app id
        if hasattr(obj, "filtered_allow_creating_sub_unit_types"):
            unit_types = obj.filtered_allow_creating_sub_unit_types
        else:
            unit_types = obj.allow_creating_sub_unit_types.all()
            app_id = self.context["request"].query_params.get("app_id")
            if app_id is not None:
                unit_types = unit_types.filter(projects__app_id=app_id)

        return OrgUnitTypeSerializerV1(
            unit_types,
            fields=["id", "name", "short_name", "depth", "created_at", "updated_at"],
            many=True,
            context={**self.context, "ignore_dynamic_fields": True},
        ).data

    def validate(self, data: typing.Mapping):
        org_unit_type_id = self.instance.id if self.instance else self.context["request"].data.get("id")
        # validate sub org unit type
        sub_types_errors = get_sub_types_errors(org_unit_type_id, data.get("sub_unit_types", []), "sub_unit_types")
        if len(sub_types_errors) > 0:
            raise serializers.ValidationError({"sub_unit_type_ids": sub_types_errors})
        # validate sub org unit type allowed to be created
        create_sub_types_errors = get_sub_types_errors(
            org_unit_type_id, data.get("allow_creating_sub_unit_types", []), "allow_creating_sub_unit_types"
        )
        if len(create_sub_types_errors) > 0:
            raise serializers.ValidationError({"allow_creating_sub_unit_type_ids": create_sub_types_errors})
        # validate projects (access check)
        for project in data.get("projects", []):
            if self.context["request"].user.iaso_profile.account != project.account:
                raise serializers.ValidationError({"project_ids": "Invalid project ids"})
        return data

    def to_representation(self, instance):
        # Remove units_count from fields if not requested
        if not self.context["request"].query_params.get("with_units_count"):
            self.fields.pop("units_count", None)
        return super().to_representation(instance)


class OrgUnitTypeSerializerV2(
    CreateInUserOrganizationMixin, UpdateOnlyCallerAccountLinksMixin, DynamicFieldsModelSerializerBackwardCompatible
):
    """This one is a bit cryptic: sub_unit_types is only needed for "root" org unit types
    (the ones returned by the viewset queryset), and they need to be filtered by app_id,
    hence the SerializerMethodField()"""

    class Meta:
        model = OrgUnitType
        fields = [
            "id",
            "name",
            "short_name",
            "depth",
            "projects",
            "project_ids",
            "sub_unit_types",
            "sub_unit_type_ids",
            "allow_creating_sub_unit_types",
            "allow_creating_sub_unit_type_ids",
            "created_at",
            "updated_at",
            "units_count",
            "reference_forms",
            "reference_forms_ids",
        ]
        read_only_fields = ["id", "projects", "sub_unit_types", "created_at", "updated_at", "units_count"]

    projects = ProjectSerializer(many=True, read_only=True)
    project_ids = serializers.PrimaryKeyRelatedField(
        source="projects", write_only=True, many=True, queryset=Project.objects.all(), allow_empty=False
    )
    sub_unit_types = serializers.SerializerMethodField(read_only=True)
    sub_unit_type_ids = serializers.PrimaryKeyRelatedField(
        source="sub_unit_types", write_only=True, many=True, allow_empty=True, queryset=OrgUnitType.objects.all()
    )
    allow_creating_sub_unit_types = serializers.SerializerMethodField(read_only=True)
    allow_creating_sub_unit_type_ids = serializers.PrimaryKeyRelatedField(
        source="allow_creating_sub_unit_types",
        write_only=True,
        many=True,
        allow_empty=True,
        queryset=OrgUnitType.objects.all(),
    )
    created_at = TimestampField(read_only=True)
    updated_at = TimestampField(read_only=True)
    units_count = serializers.SerializerMethodField(read_only=True)
    reference_forms = serializers.SerializerMethodField(read_only=True)
    reference_forms_ids: serializers.PrimaryKeyRelatedField = serializers.PrimaryKeyRelatedField(
        source="reference_forms",
        write_only=True,
        required=False,
        many=True,
        allow_empty=True,
        queryset=Form.objects.all(),
    )

    # Fixme make this directly in db !
    def get_units_count(self, obj: OrgUnitType):
        # Show count if it's a detail view OR if with_units_count parameter is present
        if self.context.get("view_action") == "retrieve" or self.context["request"].query_params.get(
            "with_units_count"
        ):
            orgUnits = OrgUnit.objects.filter_for_user_and_app_id(
                self.context["request"].user, self.context["request"].query_params.get("app_id")
            ).filter(Q(org_unit_type__id=obj.id))
            return orgUnits.count()
        return None

    def get_reference_forms(self, obj: OrgUnitType):
        return FormSerializer(
            obj.reference_forms.all(),
            fields=["id", "form_id", "created_at", "updated_at", "projects"],
            many=True,
            context=self.context,
        ).data

    def get_sub_unit_types(self, obj: OrgUnitType):
        # Filter sub unit types to show only visible items for the current app id
        unit_types = obj.sub_unit_types.all()
        app_id = self.context["request"].query_params.get("app_id")
        if app_id is not None:
            unit_types = unit_types.filter(projects__app_id=app_id)

        return OrgUnitTypeSerializerV2(
            unit_types,
            fields=["id", "name", "short_name", "depth", "created_at", "updated_at"],
            many=True,
            context={**self.context, "ignore_dynamic_fields": True},
        ).data

    def get_allow_creating_sub_unit_types(self, obj: OrgUnitType):
        # Filter sub unit types to show only visible items for the current app id
        unit_types = obj.allow_creating_sub_unit_types.all()
        app_id = self.context["request"].query_params.get("app_id")
        if app_id is not None:
            unit_types = unit_types.filter(projects__app_id=app_id)

        return OrgUnitTypeSerializerV2(
            unit_types,
            fields=["id", "name", "short_name", "depth", "created_at", "updated_at"],
            many=True,
            context={**self.context, "ignore_dynamic_fields": True},
        ).data

    def validate(self, data: typing.Mapping):
        org_unit_type_id = self.instance.id if self.instance else self.context["request"].data.get("id")
        # validate sub org unit type
        sub_types_errors = get_sub_types_errors(org_unit_type_id, data.get("sub_unit_types", []), "sub_unit_types")
        if len(sub_types_errors) > 0:
            raise serializers.ValidationError({"sub_unit_type_ids": sub_types_errors})
        # validate sub org unit type allowed to be created
        create_sub_types_errors = get_sub_types_errors(
            org_unit_type_id, data.get("allow_creating_sub_unit_types", []), "allow_creating_sub_unit_types"
        )
        if len(create_sub_types_errors) > 0:
            raise serializers.ValidationError({"allow_creating_sub_unit_type_ids": create_sub_types_errors})
        # validate projects (access check)
        for project in data.get("projects", []):
            if self.context["request"].user.iaso_profile.account != project.account:
                raise serializers.ValidationError({"project_ids": "Invalid project ids"})
        validate_reference_forms(data)
        return data

    def to_representation(self, instance):
        # Remove units_count from fields if not requested
        if not self.context.get("view_action") == "retrieve" and not self.context["request"].query_params.get(
            "with_units_count"
        ):
            self.fields.pop("units_count", None)
        return super().to_representation(instance)


class OrgUnitTypeHierarchySerializer(serializers.ModelSerializer):
    """Lightweight serializer for org unit type hierarchy with recursive sub_unit_types"""

    sub_unit_types = serializers.SerializerMethodField()

    class Meta:
        model = OrgUnitType
        fields = ["id", "name", "short_name", "depth", "category", "sub_unit_types"]
        read_only_fields = ["id", "name", "short_name", "depth", "category", "sub_unit_types"]

    def get_sub_unit_types(self, obj):
        """Recursively serialize sub_unit_types to build complete hierarchy"""
        visited = self.context.setdefault("visited_org_unit_types", set())
        if obj.id in visited:
            return []

        child_visited = set(visited)
        child_visited.add(obj.id)
        child_context = {**self.context, "visited_org_unit_types": child_visited}

        sub_types = obj.sub_unit_types.all()
        sub_types = [t for t in sub_types if t.id not in child_visited]
        return OrgUnitTypeHierarchySerializer(sub_types, many=True, context=child_context).data


class OrgUnitTypesDropdownSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrgUnitType
        fields = ["id", "name", "short_name", "depth", "sub_unit_types"]
        read_only_fields = ["id", "name", "short_name", "depth", "sub_unit_types"]


class OrgUnitTypeDescendantSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="org_unit_type_id")
    name = serializers.CharField(source="org_unit_type__name")
    depth = serializers.IntegerField(help_text="Fewest levels between the parent org unit and an org unit of this type")
