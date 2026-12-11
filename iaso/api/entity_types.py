from copy import copy

from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend  # type: ignore
from drf_spectacular.utils import extend_schema
from rest_framework import filters, serializers, status
from rest_framework.response import Response
from unidecode import unidecode

from hat.audit.models import ENTITY_TYPE_API, log_modification
from iaso.api.common import HasAccountAndProfile, ModelViewSet, ReadOnlyOrHasPermission, TimestampField
from iaso.api.common.serializer_fields import CurrentAccountDefault
from iaso.models import Entity, EntityType, Form
from iaso.permissions.core_permissions import CORE_ENTITY_TYPE_WRITE_PERMISSION


def codify(name: str, account_id: int) -> str:
    """Stable code of an entity type: its name in ASCII snake case, suffixed with the account id."""
    return f"{unidecode(name).lower().replace(' ', '_')}_{account_id}"


class EntityTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = EntityType
        fields = [
            "id",
            "name",
            "created_at",
            "updated_at",
            "reference_form",
            "entities_count",
            "account",
            "code",
            "fields_detail_info_view",
            "fields_list_view",
            "fields_duplicate_search",
            "prevent_add_if_duplicate_found",
        ]
        read_only_fields = ["code"]  # generated on creation, never changes: ETL scripts rely on it

    created_at = TimestampField(read_only=True)
    updated_at = TimestampField(read_only=True)
    entities_count = serializers.SerializerMethodField()
    account = serializers.PrimaryKeyRelatedField(read_only=True, default=CurrentAccountDefault())
    reference_form = serializers.PrimaryKeyRelatedField(queryset=Form.objects.none(), required=False, allow_null=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request:
            self.fields["reference_form"].queryset = Form.objects.filter_for_user_and_app_id(request.user)
        if self.instance is not None:
            self.fields["reference_form"].read_only = True  # only chosen on creation

    def validate_name(self, name):
        account = self.instance.account if self.instance else self.context["request"].user.iaso_profile.account
        duplicates = EntityType.objects.filter(account=account, name=name)
        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("An entity type with this name already exists in this account")
        return name

    def create(self, validated_data):
        entity_type = super().create(validated_data)
        log_modification(None, entity_type, ENTITY_TYPE_API, user=self.context["request"].user)
        return entity_type

    def update(self, entity_type, validated_data):
        original = copy(entity_type)
        entity_type = super().update(entity_type, validated_data)
        log_modification(original, entity_type, ENTITY_TYPE_API, user=self.context["request"].user)
        return entity_type

    @staticmethod
    def get_entities_count(obj: EntityType):
        return Entity.objects.filter(entity_type=obj.id).count()


@extend_schema(tags=["Entity types"])
class EntityTypeViewSet(ModelViewSet):
    """Entity Type API
    /api/entitytypes
    /api/mobile/entitytypes
    /api/mobile/entitytype [Deprecated] will be removed in the future
    """

    results_key = "types"
    permission_classes = [HasAccountAndProfile, ReadOnlyOrHasPermission(CORE_ENTITY_TYPE_WRITE_PERMISSION)]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    include_results_key_if_not_paginated = False
    filter_backends = [filters.OrderingFilter, DjangoFilterBackend]

    def get_serializer_class(self):
        return EntityTypeSerializer

    def get_queryset(self):
        search = self.request.query_params.get("search", None)
        queryset = EntityType.objects.filter(account=self.request.user.iaso_profile.account)
        if search:
            queryset = queryset.filter(name__icontains=search)
        return queryset

    def partial_update(self, request, *args, **kwargs):
        """
        PATCH /api/entitytypes/{id}/
        Provides an API to edit an Entity Type: only the fields sent are changed
        Needs iaso_entity_type_write permission
        """
        entity_type = self.get_object()
        serializer = self.get_serializer(entity_type, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(entity_type.as_dict())

    def create(self, request, pk=None):
        """
        POST /api/entitytypes/
        Provides an API to create an Entity Type
        Needs iaso_entity_type_write permission
        """

        account = request.user.iaso_profile.account
        entity_type_serializer = EntityTypeSerializer(data=request.data, context={"request": request})
        entity_type_serializer.is_valid(raise_exception=True)
        code = codify(entity_type_serializer.validated_data["name"], account.id)
        entity_type = entity_type_serializer.save(account=account, code=code)
        return Response(entity_type.as_dict(), status=status.HTTP_201_CREATED)

    def destroy(self, request, pk=None, *args, **kwargs):
        """
        DELETE /api/entitytypes/{id}/
        Provides an API to delete the an entity type
        Needs iaso_entity_type_write permission
        """
        entity_type = self.get_object()
        with transaction.atomic():  # no Modification left behind when the deletion is refused
            log_modification(entity_type, None, ENTITY_TYPE_API, user=request.user)
            self.perform_destroy(entity_type)

        return Response(status=status.HTTP_204_NO_CONTENT)
