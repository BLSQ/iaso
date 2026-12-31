import math

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from iaso.api.instances.v2.common import unstorable_values
from iaso.api.instances.v2.schema import ERROR_CODE_CHOICES, ERROR_CODES
from iaso.models import Instance
from iaso.utils.pii import filter_submission_json, hidden_fields


#: per request: odk_cli runs once per instance
MAX_INSTANCES = 100


class StrictSerializer(serializers.Serializer):
    """Unknown fields are refused instead of ignored: a typo (`orgunit_id`) mustn't silently drop a value."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({name: ["Unknown field."] for name in unknown})
        return super().to_internal_value(data)


class RequestBodySerializer(StrictSerializer):
    """A whole request body: checked first for what can't be stored, before any of it is looked up or echoed."""

    def to_internal_value(self, data):
        problems = unstorable_values(data)
        if problems:
            raise serializers.ValidationError({path: [message] for path, message in problems.items()})
        return super().to_internal_value(data)


class FiniteFloatField(serializers.FloatField):
    """`FloatField` takes "nan" and "inf", which pass `min_value` / `max_value` or can't be rendered back in JSON."""

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not math.isfinite(value):
            self.fail("invalid")
        return value


class InstanceV2LocationInputSerializer(StrictSerializer):
    latitude = FiniteFloatField(min_value=-90, max_value=90)
    longitude = FiniteFloatField(min_value=-180, max_value=180)
    altitude = FiniteFloatField(required=False, allow_null=True)
    accuracy = serializers.DecimalField(max_digits=7, decimal_places=2, min_value=0, required=False, allow_null=True)


class InstanceV2EntitySerializer(StrictSerializer):
    uuid = serializers.UUIDField(required=False, help_text="Generated when registering, required when following")
    entity_type_id = serializers.IntegerField()


class InstanceV2CreateSerializer(StrictSerializer):
    """One instance: its envelope, checked here, and its flat content, checked against the form by odk_cli."""

    ref = serializers.CharField(required=False, max_length=255, help_text="Echoed in the results, e.g. a row number")
    uuid = serializers.UUIDField(required=False, help_text="Idempotency key; generated if absent")
    form_id = serializers.IntegerField()
    project_id = serializers.IntegerField(required=False, help_text="Required when the form is in several projects")
    org_unit_id = serializers.IntegerField()
    period = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    source_created_at = serializers.DateTimeField(required=False, allow_null=True)
    location = InstanceV2LocationInputSerializer(required=False, allow_null=True)
    entity = InstanceV2EntitySerializer(
        required=False,
        allow_null=True,
        help_text="With the entity type's reference form, registers a new entity; with another form, follows one",
    )
    content = serializers.DictField(
        help_text="The answers, by question name, as `Instance.json`; `_version` picks the form version"
    )


class InstancesV2CreateSerializer(RequestBodySerializer):
    """The items are only checked to be objects here: each one is then validated on its own, so that the errors of
    every instance come back together, by `ref`."""

    instances = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=MAX_INSTANCES)


class InstancesV2CreateMultipartSerializer(serializers.Serializer):
    """With files: the JSON in `payload`, then one part per file, named as the binary answers name them."""

    payload = serializers.JSONField(help_text='The JSON body: {"instances": [...]}')


class InstanceV2PatchMultipartSerializer(serializers.Serializer):
    """With files: the JSON in `payload`, then one part per file, named as the binary answers name them."""

    payload = serializers.JSONField(help_text='The JSON body: {"content": {...}, ...}')


class InstanceV2ErrorSerializer(serializers.Serializer):
    """A problem (or a warning) of an instance or of the request."""

    code = serializers.ChoiceField(
        choices=ERROR_CODE_CHOICES,
        help_text="\n".join(f"- `{code}`: {meaning}" for code, meaning in ERROR_CODES.items()),
    )
    field = serializers.CharField(
        allow_null=True,
        help_text="Where in what was sent, as a dotted path (`org_unit_id`, `content.child[2].child_age`); "
        "null for the instance as a whole",
    )
    message = serializers.CharField()
    question = serializers.CharField(required=False, help_text="The question at fault, as its path in the form")
    answer = serializers.CharField(required=False, help_text="The value refused")
    expected = serializers.CharField(required=False, allow_null=True, help_text="The value expected, if known")


class InstanceV2CreateResultSerializer(serializers.Serializer):
    ref = serializers.CharField()
    status = serializers.ChoiceField(choices=["created", "unchanged", "valid", "refused"])
    id = serializers.IntegerField(required=False)
    uuid = serializers.CharField(required=False)
    form_version = serializers.CharField(required=False)
    entity_uuid = serializers.CharField(required=False, help_text="The entity registered or followed")
    errors = InstanceV2ErrorSerializer(many=True, required=False)
    warnings = InstanceV2ErrorSerializer(many=True, required=False)


class InstancesV2CreateResponseSerializer(serializers.Serializer):
    results = InstanceV2CreateResultSerializer(many=True)
    import_id = serializers.IntegerField(help_text="The request, as kept for the audit (`APIImport`)")


class InstanceV2LocationSerializer(serializers.Serializer):
    latitude = serializers.FloatField(source="location.y")
    longitude = serializers.FloatField(source="location.x")
    altitude = serializers.FloatField(source="location.z", allow_null=True)
    accuracy = serializers.DecimalField(max_digits=7, decimal_places=2, allow_null=True)


class InstanceV2Serializer(serializers.ModelSerializer):
    """An instance in the shape `POST` and `PATCH` take: what is read can be sent back as is. Without the answers the
    user can't see (`iaso.utils.pii`): `request` is required in the context."""

    location = serializers.SerializerMethodField()
    content = serializers.SerializerMethodField()
    hidden_fields = serializers.SerializerMethodField(
        help_text="The questions removed from `content`: personal data this user doesn't have the permission to see"
    )

    class Meta:
        model = Instance
        fields = [
            "id",
            "uuid",
            "form_id",
            "project_id",
            "org_unit_id",
            "period",
            "source_created_at",
            "location",
            "updated_at",
            "deleted",
            "content",
            "hidden_fields",
        ]
        read_only_fields = fields

    @extend_schema_field(InstanceV2LocationSerializer(allow_null=True))
    def get_location(self, instance: Instance):
        if instance.location is None:
            return None
        return InstanceV2LocationSerializer(instance).data

    @extend_schema_field(serializers.JSONField())
    def get_content(self, instance: Instance):
        return filter_submission_json(instance.json, instance.form, self.context["request"].user)

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_hidden_fields(self, instance: Instance):
        return hidden_fields(instance.form, self.context["request"].user)


class InstanceV2PatchSerializer(RequestBodySerializer):
    org_unit_id = serializers.IntegerField(required=False)
    period = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    content = serializers.DictField(
        required=False,
        help_text="JSON Merge Patch on the flat content: a name sent is set, null clears it, a name absent is "
        "untouched; a repeat's list gives its instances by position, {} leaves one as it is",
    )
    expected_updated_at = serializers.DateTimeField(
        required=False, help_text="`updated_at` as read: refused if the instance changed since"
    )

    def validate(self, attrs):
        if not {"org_unit_id", "period", "content"} & set(attrs):
            raise serializers.ValidationError("Nothing to change: org_unit_id, period or content")
        return attrs


class InstanceV2PatchResponseSerializer(serializers.Serializer):
    instance = InstanceV2Serializer()
    warnings = InstanceV2ErrorSerializer(many=True)
    import_id = serializers.IntegerField(help_text="The request, as kept for the audit (`APIImport`)")


class InstanceV2ErrorsResponseSerializer(serializers.Serializer):
    errors = InstanceV2ErrorSerializer(many=True)
    import_id = serializers.IntegerField(
        required=False,
        help_text="The request, as kept for the audit (`APIImport`); absent when it can't be read (query, multipart)",
    )
