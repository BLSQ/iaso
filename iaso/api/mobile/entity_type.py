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

    @extend_schema(responses=MobileEntitySerializer(many=True))
    @action(
        detail=False,
        methods=["get"],
        url_path=r"(?P<type_pk>\d+)/entities",
        results_key="results",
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
        if WITH_COUNT in self.request.query_params:
            # Opt-in: the pagination of /api/mobile/entities/ (count and page in one query, or no count), ordered by
            # id. Without it the response stays as every app version parses it: count, next, previous, results.
            self.pagination_class = MobileEntitiesSetPagination
            queryset = queryset.order_by("id")

        page = self.paginate_queryset(queryset)
        serializer = MobileEntitySerializer(
            page, many=True, context={"possible_form_versions": get_possible_form_versions(user.iaso_profile.account)}
        )
        return self.get_paginated_response(serializer.data)
