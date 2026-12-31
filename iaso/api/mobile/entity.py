import math

from collections import defaultdict

from django.db.models import Count, Window
from django.utils.functional import cached_property
from django_filters.rest_framework import DjangoFilterBackend  # type: ignore
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import filters, permissions, serializers
from rest_framework.exceptions import AuthenticationFailed, NotFound, ParseError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.settings import api_settings

from iaso.api.common import (
    CursorPaginatorSchemaMixin,
    DeletionFilterBackend,
    HasPermission,
    ModelViewSet,
    Paginator,
    TimestampField,
)
from iaso.api.query_params import CURSOR, LIMIT, PAGE, encode_cursor, get_cursor_id
from iaso.api.serializers import AppIdSerializer
from iaso.models import Entity, FormVersion, Instance
from iaso.models.entity import (
    InvalidJsonContentError,
    InvalidLimitDateError,
    ProjectNotFoundError,
    UserNotAuthError,
    mobile_instances,
)
from iaso.permissions.core_permissions import CORE_ENTITIES_PERMISSION
from iaso.utils.doc import format_doc


def filter_for_mobile_entity(queryset, user, request, after_id=None):
    if queryset is not None:
        try:
            queryset = queryset.filter_for_mobile_entity(
                user,
                limit_date=request.query_params.get("limit_date"),
                json_content=request.query_params.get("json_content"),
                after_id=after_id,
            )
        except InvalidLimitDateError as e:
            raise ParseError(e.message) from e
        except InvalidJsonContentError as e:
            raise ParseError(e.message) from e
        except UserNotAuthError as e:
            raise AuthenticationFailed(e.message) from e

    return queryset


def filter_for_mobile_entity_non_geo_restricted_search(queryset, user, request):
    # "Online search" (IA-3021): a user can find an entity that isn't scoped to their org units /
    # synced to their device yet -- see EntityQuerySet.filter_for_mobile_entity_non_geo_restricted_search.
    if queryset is not None:
        try:
            queryset = queryset.filter_for_mobile_entity_non_geo_restricted_search(
                user,
                limit_date=request.query_params.get("limit_date"),
                json_content=request.query_params.get("json_content"),
            )
        except InvalidLimitDateError as e:
            raise ParseError(e.message) from e
        except InvalidJsonContentError as e:
            raise ParseError(e.message) from e
        except UserNotAuthError as e:
            raise AuthenticationFailed(e.message) from e

    return queryset


def filter_on_app_id(queryset, user, app_id):
    try:
        return queryset.filter_for_app_id(user, app_id)
    except ProjectNotFoundError as e:
        raise NotFound(e.message) from e
    except UserNotAuthError as e:
        raise AuthenticationFailed(e.message) from e


def filter_on_user_and_app_id(queryset, user, app_id):
    try:
        return queryset.filter_for_user_and_app_id(user, app_id)
    except ProjectNotFoundError as e:
        raise NotFound(e.message) from e
    except UserNotAuthError as e:
        raise AuthenticationFailed(e.message) from e


class LargeResultsSetPagination(PageNumberPagination):
    page_size = 1000
    page_size_query_param = LIMIT
    page_query_param = PAGE
    max_page_size = 1000


class MobileEntityAttributesSerializer(serializers.ModelSerializer):
    class Meta:
        model = Instance
        fields = [
            "id",
            "form_id",
            "form_version_id",
            "created_at",
            "updated_at",
            "org_unit_id",
            "json",
        ]

    form_id = serializers.IntegerField(read_only=True)
    id = serializers.CharField(read_only=True, source="uuid")
    org_unit_id = serializers.CharField(read_only=True)
    form_version_id = serializers.SerializerMethodField()
    created_at = TimestampField(read_only=True, source="source_created_at_with_fallback")
    updated_at = TimestampField(read_only=True, source="source_updated_at_with_fallback")

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_form_version_id(self, obj):
        if obj.json is None:
            return None
        possible_form_versions = self.context.get("possible_form_versions")
        key = "{}|{}".format(obj.json.get("_version"), str(obj.form_id))
        return possible_form_versions.get(key)


def get_instances_by_entity_id(entities, possible_form_versions):
    """The `instances` of each entity, same output as MobileEntityAttributesSerializer, from plain rows.

    A page has thousands of instances: building the model objects and running the serializer on each of them
    was most of the response time of the entities sync.
    """
    rows = (
        mobile_instances()
        .filter(entity_id__in=[entity.id for entity in entities])
        .values_list(
            "entity_id",
            "uuid",
            "form_id",
            "org_unit_id",
            "json",
            "created_at",
            "updated_at",
            "source_created_at",
            "source_updated_at",
        )
    )
    instances_by_entity_id = defaultdict(list)
    for (
        entity_id,
        uuid,
        form_id,
        org_unit_id,
        json,
        created_at,
        updated_at,
        source_created_at,
        source_updated_at,
    ) in rows:
        if not json:
            continue
        form_version_id = possible_form_versions.get(f"{json.get('_version')}|{form_id}")
        if form_version_id is None:
            continue
        instances_by_entity_id[entity_id].append(
            {
                "id": uuid,
                "form_id": form_id,
                "form_version_id": form_version_id,
                "created_at": (source_created_at or created_at).timestamp(),
                "updated_at": (source_updated_at or updated_at).timestamp(),
                "org_unit_id": str(org_unit_id),
                "json": json,
            }
        )
    return instances_by_entity_id


class MobileEntitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Entity
        fields = [
            "id",
            "created_at",
            "updated_at",
            "defining_instance_id",
            "entity_type_id",
            "instances",
        ]

    created_at = TimestampField()
    updated_at = TimestampField()

    instances = serializers.SerializerMethodField()
    id = serializers.CharField(read_only=True, source="uuid")
    defining_instance_id = serializers.CharField(read_only=True, source="attributes.uuid")
    entity_type_id = serializers.CharField(read_only=True, source="entity_type.id")

    @cached_property
    def instance_serializer(self):
        # Built once per response instead of once per entity: building a serializer (its fields) is what
        # dominated get_instances. The ListSerializer reuses this child serializer for every entity.
        return MobileEntityAttributesSerializer(context=self.context)

    @extend_schema_field(MobileEntityAttributesSerializer(many=True))
    def get_instances(self, entity):
        instances_by_entity_id = self.context.get("instances_by_entity_id")
        if instances_by_entity_id is not None:
            return instances_by_entity_id.get(entity.id, [])

        possible_form_versions = self.context.get("possible_form_versions")
        ok_instances = []

        for inst in entity.instances.all():
            if inst.deleted is False:
                if not inst.json:
                    continue

                key = "{}|{}".format(inst.json.get("_version"), str(inst.form_id))
                form_version = possible_form_versions.get(key, None)

                if form_version is not None:
                    ok_instances.append(inst)

        return [self.instance_serializer.to_representation(instance) for instance in ok_instances]

    @staticmethod
    def get_entity_type_name(obj: Entity):
        return obj.entity_type.name if obj.entity_type else None


class MobileEntitiesSetPagination(CursorPaginatorSchemaMixin, Paginator):
    """
    DRF's default pagination issues two separate queries: one for `.count()`, one for the page
    slice. Both re-run the same (expensive, for this endpoint) entity filtering. `Window` lets
    Postgres compute the total count and the page in the same query execution, roughly halving
    the DB cost -- measured ~2x fewer buffer blocks touched on both a narrow and a whole-country
    org unit scope, same query plan either way.

    The Window still makes Postgres go through the whole filtered set on every page, and the offset
    makes it walk past every row of the previous pages: each page returns an opaque `next_cursor` (see
    encode_cursor), a client passing it back as `cursor` gets the rows after the page's last id instead
    (keyset pagination, never counted: the client keeps the count of page 1). Clients keep sending `page`
    too, so a server without `cursor` support still pages correctly.
    """

    page_size_query_param = LIMIT
    page_query_param = PAGE
    page_size = 1000
    max_page_size = 1000
    cursor_model = "entities"

    def get_iaso_page_number(self, request):
        try:
            return int(request.query_params.get(self.page_query_param, 1))
        except (TypeError, ValueError) as e:
            raise ParseError(f"Invalid {self.page_query_param}") from e

    def paginate_queryset(self, queryset, request, view=None):
        page_size = self.get_page_size(request)
        if not page_size:
            return None

        page_number = self.get_iaso_page_number(request)
        if page_number < 1:
            raise NotFound(self.invalid_page_message)

        offset = (page_number - 1) * page_size
        self.current_page_number = page_number
        self.current_page_size = page_size
        self.previous_exists = page_number > 1
        self.request = request

        cursor_id = get_cursor_id(request, self.cursor_model)
        if cursor_id is not None:
            results = list(queryset.filter(pk__gt=cursor_id)[: page_size + 1])
            self.next_exists = len(results) > page_size
            self.count = None
            self.num_pages = None
            return self._with_next_cursor(results[:page_size])

        windowed_qs = queryset.annotate(_iaso_total_count=Window(expression=Count("id")))[offset : offset + page_size]
        results = list(windowed_qs)

        if results:
            total_count = results[0]._iaso_total_count
        elif page_number == 1:
            # Page 1 came back empty -> the whole queryset matched nothing, no fallback query needed:
            # if page 1 is empty, so is every other page.
            total_count = 0
        else:
            # An empty page beyond page 1 is ambiguous on its own -- a genuinely empty queryset, or a
            # page number past the end. The one case that still needs a real count() query, but it's
            # the rare/cold path (a client paging past the last page), not the common one.
            total_count = queryset.count()

        num_pages = math.ceil(total_count / page_size) if total_count else 1
        if page_number > num_pages:
            raise NotFound(self.invalid_page_message)

        self.count = total_count
        self.num_pages = num_pages
        self.next_exists = offset + page_size < total_count

        return self._with_next_cursor(results)

    def _with_next_cursor(self, results):
        # The cursor holds an id: only meaningful for the default id ordering (see get_cursor_id).
        is_ordered_by_id = api_settings.ORDERING_PARAM not in self.request.query_params
        self.next_cursor = (
            encode_cursor(self.cursor_model, results[-1].pk) if self.next_exists and is_ordered_by_id else None
        )
        return results

    def get_paginated_response(self, data):
        return Response(
            {
                "count": self.count,
                self.get_results_key(): data,
                "has_next": self.next_exists,
                "has_previous": self.previous_exists,
                "page": self.current_page_number,
                "pages": self.num_pages,
                "limit": self.current_page_size,
                "next_cursor": self.next_cursor,
            }
        )


@extend_schema(tags=["Mobile", "Entities"])
@format_doc(LIMIT=LIMIT, PAGE=PAGE, CURSOR=CURSOR)
class MobileEntityViewSet(ModelViewSet):
    """Entity API for mobile

    list: /api/mobile/entities

    pagination by default: 1000 entities

    It's possible to filter out entities with no activity before a certain date with the parameter limit_date

    details = /api/mobile/entities/uuid

    sample usage: /api/mobile/entities/?limit_date=2022-12-29&{LIMIT}=1&{PAGE}=1

    {CURSOR}=<next_cursor of the previous page> pages by id instead of offset (no count)

    """

    results_key = "results"
    include_results_key_if_not_paginated = False
    filter_backends = [filters.OrderingFilter, DjangoFilterBackend, DeletionFilterBackend]
    permission_classes = [permissions.IsAuthenticated, HasPermission(CORE_ENTITIES_PERMISSION)]
    pagination_class = MobileEntitiesSetPagination

    lookup_field = "uuid"

    def get_serializer_class(self):
        return MobileEntitySerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user

        qs = FormVersion.objects.filter(form__projects__account=user.iaso_profile.account).values_list(
            "version_id", "form_id", "id"
        )

        context["possible_form_versions"] = {
            f"{version_id}|{form_id}": version_pk for version_id, form_id, version_pk in qs
        }

        return context

    def get_queryset(self):
        user = self.request.user
        app_id = AppIdSerializer(data=self.request.query_params).get_app_id(raise_exception=True)

        # filter_on_app_id scopes to the project's entity types, as a concrete id list (see EntityQuerySet.filter_for_app_id).
        queryset = filter_on_app_id(Entity.objects.all(), user, app_id)

        # filter_for_mobile_entity owns the org-unit scope and limit_date checks together, each as
        # its own independent Exists(...) subquery against iaso_instance -- see its docstring and
        # EntityQuerySet._filter_entities_with_instances' for why they stay independent.
        # The cursor bound is also pushed into the Exists(...) subqueries: Postgres can't derive it from
        # the outer `id > cursor`, and without it each page re-probes the instances of every previous page.
        cursor_id = get_cursor_id(self.request, self.paginator.cursor_model)
        queryset = filter_for_mobile_entity(queryset, user, self.request, after_id=cursor_id)

        # select_related (a JOIN) is right here, not prefetch_related: `filter_for_mobile_entity` already
        # filters on `attributes__deleted`, which forces Postgres to join iaso_instance into this query
        # regardless -- prefetch_related would keep that join *and* add a second round trip to re-fetch
        # the same rows. What actually wastes work is pulling every iaso_instance column (json, location,
        # file, ...) into that join when the serializer only ever reads `attributes.uuid` -- `.only()` keeps
        # the single JOIN but drops the unused columns from the SELECT list.
        queryset = (
            queryset.select_related("entity_type", "attributes")
            .only(
                "id",
                "uuid",
                "created_at",
                "updated_at",
                "entity_type_id",
                "attributes_id",
                "entity_type__id",
                "attributes__id",
                "attributes__uuid",
            )
            .prefetch_related("instances")
        )

        return queryset.order_by("id")

    def list(self, request, *args, **kwargs):
        # The instances are read as plain rows instead of prefetched, see get_instances_by_entity_id
        queryset = self.filter_queryset(self.get_queryset()).prefetch_related(None)
        page = self.paginate_queryset(queryset)
        context = self.get_serializer_context()
        context["instances_by_entity_id"] = get_instances_by_entity_id(page, context["possible_form_versions"])
        serializer = self.get_serializer_class()(page, many=True, context=context)
        return self.get_paginated_response(serializer.data)


class DeletedMobileEntitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Entity
        fields = ["id", "uuid", "deleted_at", "merged_to_uuid", "entity_type_id"]

    deleted_at = TimestampField()
    merged_to_uuid = serializers.SerializerMethodField()

    def get_merged_to_uuid(self, entity):
        if entity.merged_to:
            return entity.merged_to.uuid
        return None


@extend_schema(tags=["Entities", "Mobile"])
class MobileEntityDeletedViewSet(ModelViewSet):
    """Entity API for mobile

    list: /api/mobile/entities/deleted

    Returns the full list of (soft-) deleted entities.
    No pagination at the moment to keep thing simple.
    """

    results_key = "results"
    include_results_key_if_not_paginated = False
    filter_backends = [filters.OrderingFilter, DjangoFilterBackend]
    permission_classes = [
        permissions.IsAuthenticated,
        HasPermission(CORE_ENTITIES_PERMISSION),
    ]
    pagination_class = MobileEntitiesSetPagination

    def get_serializer_class(self):
        return DeletedMobileEntitySerializer

    def get_queryset(self):
        user = self.request.user
        app_id = AppIdSerializer(data=self.request.query_params).get_app_id(raise_exception=True)

        queryset = Entity.objects_only_deleted
        queryset = filter_on_user_and_app_id(queryset, user, app_id)

        return (
            queryset.prefetch_related("merged_to")
            .only(
                "id",
                "uuid",
                "deleted_at",
                "merged_to_id",
                "entity_type_id",
            )
            .order_by("id")
        )
