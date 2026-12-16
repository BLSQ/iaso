from django.db.models import QuerySet
from rest_framework import serializers
from rest_framework.response import Response

from iaso.api.common import CursorPaginatorSchemaMixin, Paginator
from iaso.api.query_params import CURSOR, LIMIT, PAGE, encode_cursor, get_cursor_id
from iaso.models import OrgUnit
from iaso.plugins import is_trypelim_plugin_active


SHAPE_RESULTS_MAX = 1000


def org_units_after(queryset: QuerySet, org_unit_id: int, limit: int) -> list:
    """The first `limit` org units after `org_unit_id` in the mobile `path, id` ordering (Postgres sorts null paths
    last, by id). Not one `path > P OR path IS NULL` query: with the OR, Postgres can't start the index scan at the
    cursor and reads every previous org unit again on each page. The null paths are only read once the others run
    out."""
    try:
        path = OrgUnit.objects.values_list("path", flat=True).get(id=org_unit_id)
    except OrgUnit.DoesNotExist as e:
        raise serializers.ValidationError({CURSOR: "The org unit of this cursor no longer exists."}) from e
    if path is None:
        return list(queryset.filter(path__isnull=True, id__gt=org_unit_id)[:limit])
    results = list(queryset.filter(path__gt=path)[:limit])
    # a full page slices [:0]: Django runs no query
    return results + list(queryset.filter(path__isnull=True)[: limit - len(results)])


class MobileOrgUnitsSetPagination(CursorPaginatorSchemaMixin, Paginator):
    """
    `shapes=true` caps the page at SHAPE_RESULTS_MAX org units, so a big pyramid takes many pages, each one an
    OFFSET (Postgres builds and sorts all the previous pages' rows) and a COUNT. Each page also returns an opaque
    `next_cursor` (see encode_cursor): a client passing it back as `cursor` gets the org units after the page's last
    one instead, without OFFSET nor COUNT (`count` and `pages` are then null). The cursor holds the id of that org
    unit, its path is looked up: the order is `path` (parents before children), not `id`.
    Clients keep sending `page` too, so a server without `cursor` support still pages correctly.
    """

    page_size_query_param = LIMIT
    page_query_param = PAGE
    page_size = None  # None to disable pagination by default.
    cursor_model = "orgunits"

    if is_trypelim_plugin_active():
        # limit the sizes of the responses on Trypelim
        # refs: SLEEP-1803
        max_page_size = 5000

    def get_iaso_page_number(self, request):
        return int(request.query_params.get(self.page_query_param, 1))

    def get_page_size(self, request):
        page_size = super().get_page_size(request)
        if (
            request.query_params.get("shapes", "false").lower() == "true"
            and page_size
            and page_size > SHAPE_RESULTS_MAX
        ):
            return SHAPE_RESULTS_MAX

        return super().get_page_size(request)

    def paginate_queryset(self, queryset, request, view=None):
        cursor_id = get_cursor_id(request, self.cursor_model)
        if cursor_id is None:
            results = super().paginate_queryset(queryset, request, view)
            if results is not None:
                self.count = self.page.paginator.count
                self.num_pages = self.page.paginator.num_pages
                self.current_page_number = self.page.number
                self.current_page_size = self.page.paginator.per_page
                self.next_exists = self.page.has_next()
                self.next_cursor = encode_cursor(self.cursor_model, results[-1].pk) if self.next_exists else None
            return results

        page_size = self.get_page_size(request)
        if not page_size:
            return None
        self.request = request
        results = org_units_after(queryset, cursor_id, page_size + 1)
        self.next_exists = len(results) > page_size
        results = results[:page_size]
        self.count = None
        self.num_pages = None
        self.current_page_number = self.get_iaso_page_number(request)
        self.current_page_size = page_size
        self.next_cursor = encode_cursor(self.cursor_model, results[-1].pk) if self.next_exists else None
        return results

    def get_paginated_response(self, data):
        return Response(
            {
                "count": self.count,
                self.get_results_key(): data,
                "has_next": self.next_exists,
                "has_previous": self.current_page_number > 1,
                "page": self.current_page_number,
                "pages": self.num_pages,
                "limit": self.current_page_size,
                "next_cursor": self.next_cursor,
            }
        )
