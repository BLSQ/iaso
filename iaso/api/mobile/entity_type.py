from django_filters.rest_framework import DjangoFilterBackend  # type: ignore
from drf_spectacular.utils import extend_schema
from rest_framework import filters, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import AuthenticationFailed, NotFound, ParseError

from iaso.api.common import TimestampField
from iaso.api.common.views import ReadOnlyModelViewSet
from iaso.api.mobile.entity import (
    LargeResultsSetPagination,
    MobileEntitiesSetPagination,
    MobileEntitySerializer,
    filter_for_mobile_entity,
    filter_for_mobile_entity_non_geo_restricted_search,
    filter_on_app_id,
    get_possible_form_versions,
)
from iaso.api.query_params import WITH_COUNT
from iaso.models import Entity, EntityType, Project


class MobileEntityByTypeSerializer(MobileEntitySerializer):
    """MobileEntitySerializer under its own OpenAPI name: its paginated response (`PaginatedMobileEntityByTypeList`,
    see MobileEntitiesByTypePagination) differs from /api/mobile/entities/'s `PaginatedMobileEntityList`."""


class MobileEntitiesByTypePagination(MobileEntitiesSetPagination):
    """With `with_count` (true or false), the pagination of /api/mobile/entities/, ordered by id.

    Without it, LargeResultsSetPagination's response (`count`, `next`, `previous`, `results`) that every app version
    parses: apps before 3.0.9 parse `count` as non-null.
    """

    def paginate_queryset(self, queryset, request, view=None):
        self.legacy_paginator = None if WITH_COUNT in request.query_params else LargeResultsSetPagination()
        if self.legacy_paginator:
            return self.legacy_paginator.paginate_queryset(queryset, request, view)
        return super().paginate_queryset(queryset.order_by("id"), request, view)

    def get_paginated_response(self, data):
        if self.legacy_paginator:
            return self.legacy_paginator.get_paginated_response(data)
        return super().get_paginated_response(data)

    def get_results_key(self):
        # `results` in both responses, not the viewset's `entitytypes`
        return "results"

    def get_paginated_response_schema(self, schema):
        legacy_schema = LargeResultsSetPagination().get_paginated_response_schema(schema)
        with_count_schema = super().get_paginated_response_schema(schema)
        # required keys tell the two apart (oneOf)
        for response_schema in (legacy_schema, with_count_schema):
            response_schema["required"] = list(response_schema["properties"])
        return {"oneOf": [legacy_schema, with_count_schema]}


class MobileEntityTypeSerializer(serializers.ModelSerializer):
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

    created_at = TimestampField(read_only=True)
    updated_at = TimestampField(read_only=True)
    entities_count = serializers.SerializerMethodField()
    fields_detail_info_view = serializers.SerializerMethodField()
    fields_list_view = serializers.SerializerMethodField()
    fields_duplicate_search = serializers.SerializerMethodField()

    @staticmethod
    def get_entities_count(obj: EntityType):
        return Entity.objects.filter(entity_type=obj.id).count()

    @staticmethod
    def get_fields_detail_info_view(obj: EntityType):
        return obj.fields_detail_info_view or []

    @staticmethod
    def get_fields_list_view(obj: EntityType):
        return obj.fields_list_view or []

    @staticmethod
    def get_fields_duplicate_search(obj: EntityType):
        return obj.fields_duplicate_search or []


@extend_schema(tags=["Entity types", "Mobile"])
class MobileEntityTypesViewSet(ReadOnlyModelViewSet):
    """
    Mobile API to Serve Entity Types.

    /api/mobile/entitytypes
    /api/mobile/entitytype [Deprecated]
    /api/mobile/entitytypes/id
    /api/mobile/entitytype/id [Deprecated]

    It's possible to get all entities of a given type :

    /api/mobile/entitytypes/id/entities
    /api/mobile/entitytype/id/entities [Deprecated]
    """

    results_key = "entitytypes"
    include_results_key_if_not_paginated = False
    filter_backends = [filters.OrderingFilter, DjangoFilterBackend]
    pagination_class = LargeResultsSetPagination

    def get_serializer_class(self):
        return MobileEntityTypeSerializer

    def get_queryset(self):
        app_id = self.request.query_params.get("app_id")
        user = self.request.user

        if not user or not user.is_authenticated:
            raise AuthenticationFailed("User not authenticated")

        queryset = EntityType.objects.filter(account=user.iaso_profile.account)

        if not app_id:
            raise ParseError("app_id is required")

        try:
            project = Project.objects.get_for_user_and_app_id(user, app_id)

            if project.account is None:
                raise NotFound(f"Project Account is None for app_id {app_id}")

            # queryset = queryset.filter(account=project.account)
            queryset = queryset.filter(reference_form__projects=project)

        except Project.DoesNotExist:
            raise NotFound(f"Project Not Found for app_id {app_id} and User") from None

        return queryset

    @extend_schema(responses=MobileEntityByTypeSerializer(many=True))
    @action(
        detail=False,
        methods=["get"],
        url_path=r"(?P<type_pk>\d+)/entities",
        pagination_class=MobileEntitiesByTypePagination,
    )
    def get_entities_by_types(self, *args, **kwargs):
        user = self.request.user
        app_id = self.request.query_params.get("app_id")
        type_pk = self.request.parser_context.get("kwargs").get("type_pk", None)

        if not app_id:
            raise ParseError("app_id is required")

        if not type_pk:
            raise ParseError("type_pk is required")

        queryset = filter_on_app_id(Entity.objects, user, app_id)

        if queryset is not None:
            queryset = queryset.filter(entity_type__pk=type_pk)

        # If there's an "Online search" from the mobile app (json_content set), we want to be able
        # to search without location restrictions -- the entities for the user's org units should
        # already be on the mobile device (IA-3021).
        if self.request.query_params.get("json_content"):
            queryset = filter_for_mobile_entity_non_geo_restricted_search(queryset, user, self.request)
        else:
            queryset = filter_for_mobile_entity(queryset, user, self.request)

        queryset = queryset.select_related("entity_type", "attributes")

        page = self.paginate_queryset(queryset)
        serializer = MobileEntityByTypeSerializer(
            page, many=True, context={"possible_form_versions": get_possible_form_versions(user.iaso_profile.account)}
        )
        return self.get_paginated_response(serializer.data)
