from rest_framework import serializers

from iaso.api.instances.v2.schema import ERROR_CODE_CHOICES, ERROR_CODES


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


class InstanceV2LocationInputSerializer(StrictSerializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    altitude = serializers.FloatField(required=False, allow_null=True)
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


class InstancesV2CreateSerializer(StrictSerializer):
    """The items are only checked to be objects here: each one is then validated on its own, so that the errors of
    every instance come back together, by `ref`."""

    instances = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=MAX_INSTANCES)


class InstancesV2CreateMultipartSerializer(serializers.Serializer):
    """With files: the JSON in `payload`, then one part per file, named as the binary answers name them."""

    payload = serializers.JSONField(help_text='The JSON body: {"instances": [...]}')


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


class InstanceV2ErrorsResponseSerializer(serializers.Serializer):
    errors = InstanceV2ErrorSerializer(many=True)
    import_id = serializers.IntegerField(
        required=False,
        help_text="The request, as kept for the audit (`APIImport`); absent when it can't be read (query, multipart)",
    )
