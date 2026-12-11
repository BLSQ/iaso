from typing import Optional

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from iaso.models import Account, Organization, SourceVersion


class OrganizationAccountCreateSerializer(serializers.Serializer):
    """
    Creates an account in the organization. `source_version_id` is the new account's default version;
    it defaults to the current account's one and must belong to one of the organization's sources.
    """

    name = serializers.CharField(max_length=255)
    source_version_id = serializers.PrimaryKeyRelatedField(
        source="source_version", queryset=SourceVersion.objects.none(), required=False
    )

    def __init__(
        self, *args, organization: Optional[Organization] = None, template_account: Optional[Account] = None, **kwargs
    ):
        super().__init__(*args, **kwargs)
        self.template_account = template_account
        self.organization_source_versions = (
            SourceVersion.objects.filter(data_source__organization=organization)
            if organization
            else SourceVersion.objects.none()
        )
        self.fields["source_version_id"].queryset = self.organization_source_versions

    def validate_name(self, value):
        if Account.objects.filter(name=value).exists():
            raise serializers.ValidationError(_("An account with this name already exists."))
        return value

    def validate(self, attrs):
        if "source_version" not in attrs:
            default_version = self.organization_source_versions.filter(
                id=self.template_account.default_version_id
            ).first()
            if default_version is None:
                raise serializers.ValidationError({"source_version_id": _("This field is required.")})
            attrs["source_version"] = default_version
        return attrs
