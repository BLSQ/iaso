from iaso.api.accounts.serializers.organization import NestedOrganizationSerializer
from iaso.api.common import ModelSerializer
from iaso.models import Account


class AccountListSerializer(ModelSerializer):
    organization = NestedOrganizationSerializer(read_only=True, allow_null=True)

    class Meta:
        model = Account
        fields = ["id", "name", "created_at", "updated_at", "organization"]
