from iaso.api.common import ModelSerializer
from iaso.models import Organization


class NestedOrganizationSerializer(ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name"]
        read_only_fields = fields
