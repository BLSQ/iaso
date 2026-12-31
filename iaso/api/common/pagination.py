from rest_framework import pagination, serializers
from rest_framework.response import Response

from iaso.api.query_params import CURSOR, WITH_COUNT


class Paginator(pagination.PageNumberPagination):
    page_size_query_param = "limit"
    results_key = "results"

    def get_results_key(self):
        if not getattr(self, "request", None):
            return self.results_key

        view = self.request.parser_context.get("view", None)
        results_key = getattr(view, "results_key", None) or self.results_key
        if not results_key:
            raise AttributeError(f"{view.__class__.__name__} should define a results_key attribute")
        return results_key

    def get_paginated_response(self, data):
        return Response(
            {
                "count": self.page.paginator.count,
                self.get_results_key(): data,
                "has_next": self.page.has_next(),
                "has_previous": self.page.has_previous(),
                "page": self.page.number,
                "pages": self.page.paginator.num_pages,
                "limit": self.page.paginator.per_page,
            }
        )

    def get_paginated_response_schema(self, schema):
        return {
            "type": "object",
            "properties": {
                "count": {
                    "type": "integer",
                    "example": 123,
                },
                "has_next": {
                    "type": "boolean",
                },
                "has_previous": {
                    "type": "boolean",
                },
                "limit": {
                    "type": "integer",
                    "example": 123,
                },
                "page": {
                    "type": "integer",
                    "example": 2,
                    "description": "The current page number",
                },
                "pages": {
                    "type": "integer",
                    "example": 2,
                    "description": "The total number of pages",
                },
                self.get_results_key(): schema,
            },
        }


class CursorPaginatorSchemaMixin:
    """OpenAPI of a Paginator that also pages by `cursor` (keyset pagination, see `encode_cursor`)."""

    def get_schema_operation_parameters(self, view):
        return [
            *super().get_schema_operation_parameters(view),
            {
                "name": CURSOR,
                "required": False,
                "in": "query",
                "description": "Should be the value of `next_cursor` received from the previous page. It returns the rows after it. When a value is passed, the values of `count `and `pages` are always null.",
                "schema": {"type": "string"},
            },
        ]

    def get_paginated_response_schema(self, schema):
        response_schema = super().get_paginated_response_schema(schema)
        for key in ("count", "pages"):
            response_schema["properties"][key]["nullable"] = True
        response_schema["properties"]["next_cursor"] = {
            "type": "string",
            "nullable": True,
            "description": "Pass it as `cursor` to get the next page, null on the last page.",
        }
        return response_schema


class WithCountQueryParamsSerializer(serializers.Serializer):
    with_count = serializers.BooleanField(
        required=False,
        default=True,
        help_text="`false` skips the count: `count` and `pages` are then null. Empty means the default.",
    )


class WithCountPaginatorMixin:
    """Paginator that skips the count when `with_count=false` (`count` and `pages` are then null)."""

    def get_with_count(self, request):
        params = WithCountQueryParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        return params.validated_data[WITH_COUNT]

    def get_schema_operation_parameters(self, view):
        return [
            *super().get_schema_operation_parameters(view),
            {
                "name": WITH_COUNT,
                "required": False,
                "in": "query",
                "description": WithCountQueryParamsSerializer().fields[WITH_COUNT].help_text,
                "schema": {"type": "boolean", "default": True},
            },
        ]


class EtlPaginator(Paginator):
    page_size = 20
    max_page_size = 1000
