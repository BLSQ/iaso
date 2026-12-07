from __future__ import annotations

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from iaso.api.common import ModelSerializer
from iaso.api.common.serializer.misc import UserRoleNameSerializer
from iaso.api.validation_workflows.serializers.common import UserDisplayNameField
from iaso.models import Instance, UserRole, ValidationNode, ValidationNodeTemplate
from iaso.models.common import ValidationWorkflowArtefactStatus
from iaso.models.validation_workflow.validation_node import ValidationNodeStatus
from iaso.utils.pii import get_allowed_fields


def get_user_role_ids(user) -> set[int]:
    """Roles of the user, none when the user has no profile"""
    try:
        return set(user.iaso_profile.user_roles.values_list("pk", flat=True))
    except ObjectDoesNotExist:
        return set()


def get_instance_display_name(instance: Instance, user) -> str | None:
    """Values of the label keys of the form, without the personal data the user is not allowed to see."""
    form = instance.form
    if form is None or not form.label_keys or not isinstance(instance.json, dict):
        return None
    allowed_fields = get_allowed_fields(form, user)
    values = [
        str(instance.json[key])
        for key in form.label_keys
        if instance.json.get(key) not in (None, "") and (allowed_fields is None or key.lower() in allowed_fields)
    ]
    return " - ".join(values) or None


def get_node_positions(node_dumps: list[str]) -> dict[str, int]:
    """Slug of each step of the workflow => its position, starting at 1"""
    return {slug: position for position, slug in enumerate(node_dumps, start=1)}


class NestedUserRoleSerializer(ModelSerializer):
    name = serializers.CharField(read_only=True, source="group.name")

    class Meta:
        model = UserRole
        fields = ["id", "name"]


class NestedRequiredRoleSerializer(UserRoleNameSerializer):
    user_count = serializers.SerializerMethodField(read_only=True)

    class Meta(UserRoleNameSerializer.Meta):
        fields = [*UserRoleNameSerializer.Meta.fields, "user_count"]

    @extend_schema_field(serializers.IntegerField)
    def get_user_count(self, obj: UserRole) -> int:
        """Active users of the account holding the role"""
        return self.context.get("role_user_counts", {}).get(obj.pk, 0)


class BaseNestedTimelineSerializer(ModelSerializer):
    user_can_do_actions = serializers.SerializerMethodField(read_only=True)
    order = serializers.SerializerMethodField(read_only=True)
    required_roles = serializers.SerializerMethodField(read_only=True)

    def get_required_role_objects(self, obj) -> list[UserRole]:
        raise NotImplementedError

    def get_node_slug(self, obj):
        raise NotImplementedError

    @extend_schema_field(serializers.BooleanField)
    def get_user_can_do_actions(self, obj):
        user = self.context["request"].user

        if user.is_superuser:
            return True

        user_role_ids = self.context.get("user_roles")
        if user_role_ids is None:
            user_role_ids = get_user_role_ids(user)

        return {role.pk for role in self.get_required_role_objects(obj)}.issubset(user_role_ids)

    @extend_schema_field(NestedRequiredRoleSerializer(many=True))
    def get_required_roles(self, obj):
        return NestedRequiredRoleSerializer(self.get_required_role_objects(obj), many=True, context=self.context).data

    @extend_schema_field(serializers.IntegerField)
    def get_order(self, obj):
        """Position of the step in the workflow, starting at 1, 0 when it is not in it anymore"""
        positions = self.context.get("node_positions")
        if positions is None:
            positions = get_node_positions(self.context.get("node_dumps", []))
        return positions.get(self.get_node_slug(obj), 0)


class NestedTimelineSerializer(BaseNestedTimelineSerializer):
    name = serializers.CharField(read_only=True, source="node.name")
    node_template_slug = serializers.CharField(read_only=True, source="node.slug")
    updated_by = UserDisplayNameField(allow_null=True)
    updated_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    updated_by_roles = serializers.SerializerMethodField(read_only=True)
    type = serializers.SerializerMethodField(read_only=True)
    comment = serializers.CharField(read_only=True, allow_null=True, allow_blank=True)
    status = serializers.ChoiceField(choices=ValidationNodeStatus.choices, read_only=True, allow_null=True)

    class Meta:
        model = ValidationNode
        fields = [
            "id",
            "name",
            "node_template_slug",
            "comment",
            "updated_at",
            "created_at",
            "status",
            "updated_by",
            "updated_by_id",
            "updated_by_roles",
            "type",
            "user_can_do_actions",
            "order",
            "required_roles",
        ]

    @extend_schema_field(serializers.ChoiceField(choices=["TIMELINE", "NEXT_BYPASS", "NEXT_STEP"]))
    def get_type(self, obj):
        return "TIMELINE"

    def get_node_slug(self, obj):
        return obj.node.slug

    def get_required_role_objects(self, obj) -> list[UserRole]:
        # the workflow's templates are prefetched with their roles: no query per step
        template = self.context.get("templates_by_id", {}).get(obj.node_id, obj.node)
        return list(template.roles_required.all())

    @extend_schema_field(UserRoleNameSerializer(many=True))
    def get_updated_by_roles(self, obj):
        """Roles of the step held by the user who completed it"""
        if obj.updated_by is None:
            return []
        try:
            approver_role_ids = {role.pk for role in obj.updated_by.iaso_profile.user_roles.all()}
        except ObjectDoesNotExist:
            return []
        roles = [role for role in self.get_required_role_objects(obj) if role.pk in approver_role_ids]
        return UserRoleNameSerializer(roles, many=True).data


class NestedTimelineNextTemplatesSerializer(BaseNestedTimelineSerializer):
    """
    Must be similar to NestedTimelineSerializer for swagger compliance (see get_timeline method) hence the get_methods that return None
    """

    node_template_slug = serializers.CharField(read_only=True, source="slug")
    updated_by = serializers.SerializerMethodField(read_only=True)
    updated_by_id = serializers.SerializerMethodField(read_only=True)
    updated_by_roles = serializers.SerializerMethodField(read_only=True)
    status = serializers.SerializerMethodField(read_only=True)
    comment = serializers.SerializerMethodField(read_only=True)
    type = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ValidationNodeTemplate
        fields = [
            "id",
            "name",
            "node_template_slug",
            "comment",
            "updated_at",
            "created_at",
            "status",
            "updated_by",
            "updated_by_id",
            "updated_by_roles",
            "type",
            "user_can_do_actions",
            "order",
            "required_roles",
        ]

    def get_status(self, obj):
        return None

    def get_updated_by(self, obj):
        return None

    def get_updated_by_id(self, obj):
        return None

    def get_updated_by_roles(self, obj):
        return []

    def get_comment(self, obj):
        return None

    def get_type(self, obj):
        return "NEXT_BYPASS" if obj.can_skip_previous_nodes else "NEXT_STEP"

    def get_node_slug(self, obj):
        return obj.slug

    def get_required_role_objects(self, obj) -> list[UserRole]:
        return list(obj.roles_required.all())


class NestedSubmissionSerializer(ModelSerializer):
    general_validation_status = serializers.SerializerMethodField()
    timeline = serializers.SerializerMethodField()
    next_created_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_by = UserDisplayNameField()
    active_steps = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ValidationNode
        fields = [
            "created_at",
            "created_by",
            "next_created_at",
            "general_validation_status",
            "timeline",
            "active_steps",
        ]

    def _get_instance(self, obj):
        if "instance" in self.context:
            instance = self.context.get("instance")
        else:
            instance = obj.instance
        return instance

    def _get_nodes_inside_submission_window(self, nodes, obj):
        """Nodes created between this version and the next one (or now)"""
        nodes = [n for n in nodes if n.created_at >= obj.created_at]
        if obj.next_created_at:
            return [n for n in nodes if n.created_at < obj.next_created_at]
        return nodes

    def _get_steps(self, obj) -> list[ValidationNode]:
        """The validation steps of this version, without its submission / new version markers"""
        nodes = self._get_instance(obj).prefetched_validation_nodes
        return [
            n
            for n in self._get_nodes_inside_submission_window(nodes, obj)
            if n.status not in (ValidationNodeStatus.NEW_VERSION, ValidationNodeStatus.SUBMISSION)
        ]

    def _get_next_templates(self, obj) -> list[ValidationNodeTemplate]:
        """
        Steps of the workflow not reached yet by this version, last step first. Computed from the prefetched
        templates and nodes rather than queried, as a pending version is serialized on every page view.
        """
        instance = self._get_instance(obj)
        templates = self.context.get("workflow_templates")
        if templates is None:
            templates = list(instance.form.validation_workflow.node_templates.all())
        reached = {n.node_id for n in instance.prefetched_validation_nodes if n.created_at >= obj.created_at}
        positions = self.context.get("node_positions") or get_node_positions(self.context.get("node_dumps", []))
        # steps missing from the workflow's graph go last, like NULLs in an ascending SQL ordering
        return sorted(
            (template for template in templates if template.pk not in reached),
            key=lambda template: (-positions.get(template.slug, -1_000_000), template.pk),
        )

    @extend_schema_field(serializers.IntegerField)
    def get_active_steps(self, obj):
        return len(self._get_steps(obj))

    @extend_schema_field(serializers.ChoiceField(choices=ValidationWorkflowArtefactStatus.choices))
    def get_general_validation_status(self, obj):
        instance = self._get_instance(obj)

        if not obj.next_created_at:
            return instance.general_validation_status

        nodes = instance.prefetched_validation_nodes
        rejected_nodes = [
            n for n in self._get_nodes_inside_submission_window(nodes, obj) if n.status == ValidationNodeStatus.REJECTED
        ]
        if len(rejected_nodes):
            return ValidationWorkflowArtefactStatus.REJECTED
        return ValidationWorkflowArtefactStatus.PENDING

    @extend_schema_field(NestedTimelineSerializer(many=True))
    def get_timeline(self, obj):
        steps = sorted(self._get_steps(obj), key=lambda n: n.updated_at, reverse=True)
        timeline = NestedTimelineSerializer(steps, context=self.context, many=True).data

        if self.get_general_validation_status(obj) in [
            ValidationWorkflowArtefactStatus.REJECTED,
            ValidationWorkflowArtefactStatus.APPROVED,
        ]:
            return timeline

        # still pending: the steps not reached yet come first, so that the whole workflow is shown
        return (
            NestedTimelineNextTemplatesSerializer(self._get_next_templates(obj), many=True, context=self.context).data
            + timeline
        )


class ValidationWorkflowInstanceRetrieveSerializer(ModelSerializer):
    validation_status = serializers.CharField(read_only=True, source="general_validation_status")
    submissions = serializers.SerializerMethodField(read_only=True)
    total_steps = serializers.SerializerMethodField(read_only=True)
    display_name = serializers.SerializerMethodField(read_only=True)

    workflow = serializers.CharField(read_only=True, source="form.validation_workflow.slug")

    class Meta:
        model = Instance
        fields = ["workflow", "display_name", "total_steps", "validation_status", "submissions"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance:
            vw = getattr(self.instance.form, "validation_workflow", None)
            if vw:
                self.context["node_dumps"] = vw.dump_nodes()
                self.context["node_positions"] = get_node_positions(self.context["node_dumps"])
                # prefetched by the view with their roles
                templates = list(vw.node_templates.all())
                self.context["workflow_templates"] = templates
                self.context["templates_by_id"] = {template.pk: template for template in templates}
        request = self.context.get("request")
        if request:
            self.context["user_roles"] = get_user_role_ids(request.user)

    @extend_schema_field(NestedSubmissionSerializer(many=True))
    def get_submissions(self, obj):
        nodes = self._get_versions(obj)
        context = {**self.context, "instance": obj, "role_user_counts": self._get_role_user_counts(obj)}
        return NestedSubmissionSerializer(nodes, many=True, context=context).data

    @staticmethod
    def _get_versions(obj: Instance) -> list[ValidationNode]:
        """
        The versions of the submission, newest first: its first submission and every new version, each with the
        creation date of the version that followed it (`next_created_at`, None for the current one).
        Taken from the prefetched nodes rather than queried again.
        """
        versions = [
            node
            for node in obj.prefetched_validation_nodes  # newest first
            if node.status in (ValidationNodeStatus.SUBMISSION, ValidationNodeStatus.NEW_VERSION)
        ]
        next_created_at = None
        for version in versions:
            version.next_created_at = next_created_at
            next_created_at = version.created_at
        return versions

    def _get_role_user_counts(self, obj: Instance) -> dict[int, int]:
        """Number of active users holding each role required by the workflow, in a single query"""
        role_ids = {
            role.pk for template in self.context.get("workflow_templates", []) for role in template.roles_required.all()
        }
        if not role_ids:
            return {}
        return dict(
            UserRole.objects.filter(pk__in=role_ids)
            .annotate(user_count=Count("iaso_profile", filter=Q(iaso_profile__user__is_active=True)))
            .values_list("pk", "user_count")
        )

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_display_name(self, obj: Instance) -> str | None:
        return get_instance_display_name(obj, self.context["request"].user)

    @extend_schema_field(serializers.IntegerField)
    def get_total_steps(self, obj):
        return len(self.context.get("node_dumps", []))
