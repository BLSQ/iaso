import json

from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework import status

from iaso.api.query_params import encode_cursor
from iaso.test import SwaggerTestCaseMixin
from iaso.tests.api.entities.common_base_with_setup import EntityAPITestCase


RESPONSE_SCHEMA = "PaginatedMobileEntityByTypeList"


class MobileEntitiesByTypePaginationAPITestCase(SwaggerTestCaseMixin, EntityAPITestCase):
    """/api/mobile/entitytypes/<id>/entities/: the legacy response by default, MobileEntitiesSetPagination's with
    `with_count` (see MobileEntitiesByTypePagination)."""

    URL_TEMPLATE = "/api/mobile/entitytypes/{entity_type_id}/entities/"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.belgium = cls.create_person("Belgium")
        cls.belarus = cls.create_person("Belarus")
        cls.france = cls.create_person("France")
        cls.luxembourg = cls.create_person("Luxembourg")
        cls.url = cls.URL_TEMPLATE.format(entity_type_id=cls.entity_type.pk)
        cls.search_bel = json.dumps({"in": ["Bel", {"var": "name"}]})

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.yoda)

    def assertResultsEqual(self, response_json, entities, msg=None):
        self.assertEqual([result["id"] for result in response_json["results"]], [str(e.uuid) for e in entities], msg)

    def test_search_queries(self):
        """The online search of the app: json_content, no with_count."""
        # project of the app_id, entity type ids of the project, count, page, instances prefetch, form versions
        with self.assertNumQueries(6), CaptureQueriesContext(connection) as ctx:
            response_json = self.get_entities_of_type(json_content=self.search_bel)

        self.assertCountEqual(
            [result["id"] for result in response_json["results"]], [str(self.belgium.uuid), str(self.belarus.uuid)]
        )
        form_version_queries = [query["sql"] for query in ctx.captured_queries if "iaso_formversion" in query["sql"]]
        self.assertEqual(len(form_version_queries), 1, form_version_queries)
        self.assertNotIn("form_descriptor", form_version_queries[0], "only version_id, form_id and id are needed")

    def test_default_response_unchanged(self):
        """Without with_count, the legacy response every app version parses."""
        page_1 = self.get_entities_of_type(limit=3)

        self.assertResponseCompliantToSwagger(page_1, RESPONSE_SCHEMA)
        self.assertEqual(
            {key: value for key, value in page_1.items() if key != "results"},
            {
                "count": 4,
                "next": f"http://testserver{self.url}?app_id={self.project.app_id}&limit=3&page=2",
                "previous": None,
            },
        )

        page_2 = self.get_entities_of_type(limit=3, page=2, cursor=encode_cursor("entities", self.belgium.id))

        self.assertEqual(page_2["count"], 4, "without with_count, cursor is ignored: the page is counted")
        self.assertCountEqual(
            [result["id"] for result in page_1["results"] + page_2["results"]],
            [str(entity.uuid) for entity in (self.belgium, self.belarus, self.france, self.luxembourg)],
        )

    def test_with_count_pages_like_the_entities_list(self):
        response_json = self.get_entities_of_type(limit=3, with_count="true")

        self.assertResponseCompliantToSwagger(response_json, RESPONSE_SCHEMA)
        self.assertEqual(
            {key: value for key, value in response_json.items() if key != "results"},
            {
                "count": 4,
                "has_next": True,
                "has_previous": False,
                "page": 1,
                "pages": 2,
                "limit": 3,
                "next_cursor": encode_cursor("entities", self.france.id),
            },
        )
        self.assertResultsEqual(response_json, [self.belgium, self.belarus, self.france], "ordered by id")

        # project of the app_id, entity type ids of the project, user's org units exist, page after the cursor,
        # instances prefetch, form versions
        with self.assertNumQueries(6), CaptureQueriesContext(connection) as ctx:
            response_json = self.get_entities_of_type(
                limit=3, page=2, cursor=response_json["next_cursor"], with_count="true"
            )

        entity_queries = [query["sql"] for query in ctx.captured_queries if 'FROM "iaso_entity"' in query["sql"]]
        self.assertEqual(len(entity_queries), 1, entity_queries)
        self.assertNotIn("COUNT(", entity_queries[0], "a page served by the cursor isn't counted")
        self.assertResultsEqual(response_json, [self.luxembourg])
        self.assertIsNone(response_json["count"], "a page served by the cursor isn't counted")
        self.assertFalse(response_json["has_next"])

    def test_with_count_true_counts_every_page(self):
        # project of the app_id, entity type ids of the project, user's org units exist, count and page (window),
        # instances prefetch, form versions
        with self.assertNumQueries(6), CaptureQueriesContext(connection) as ctx:
            response_json = self.get_entities_of_type(limit=3, page=2, with_count="true")

        entity_queries = [query["sql"] for query in ctx.captured_queries if 'FROM "iaso_entity"' in query["sql"]]
        self.assertEqual(len(entity_queries), 1, entity_queries)
        self.assertIn("COUNT(", entity_queries[0], "the count comes with the page")

        self.assertResultsEqual(response_json, [self.luxembourg])
        self.assertEqual(response_json["count"], 4)
        self.assertEqual(response_json["pages"], 2)
        self.assertTrue(response_json["has_previous"])
        self.assertFalse(response_json["has_next"])

    def test_without_count(self):
        """Online search: the app never reads the count."""
        with CaptureQueriesContext(connection) as ctx:
            response_json = self.get_entities_of_type(json_content=self.search_bel, with_count="false", limit=1)

        self.assertResponseCompliantToSwagger(response_json, RESPONSE_SCHEMA)
        self.assertResultsEqual(response_json, [self.belgium])
        self.assertIsNone(response_json["count"])
        self.assertIsNone(response_json["pages"])
        self.assertTrue(response_json["has_next"], "Belarus matches too")
        self.assertEqual(response_json["next_cursor"], encode_cursor("entities", self.belgium.id))
        entity_queries = [query["sql"] for query in ctx.captured_queries if 'FROM "iaso_entity"' in query["sql"]]
        self.assertEqual(len(entity_queries), 1, entity_queries)
        self.assertNotIn("COUNT(", entity_queries[0])
        self.assertIn('ORDER BY "iaso_entity"."id" ASC', entity_queries[0], "pages must be stable across requests")

        response_json = self.get_entities_of_type(json_content=self.search_bel, with_count="false", limit=1, page=2)

        self.assertResultsEqual(response_json, [self.belarus])
        self.assertFalse(response_json["has_next"])

    def test_invalid_with_count(self):
        response = self.client.get(self.url, {"app_id": self.project.app_id, "with_count": "maybe"})

        response_json = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(response_json, "with_count", "Must be a valid boolean.")
