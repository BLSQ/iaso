from urllib.parse import parse_qsl, urlparse

import responses

from django.test import SimpleTestCase

from iaso.tasks.mobile_app_setup.api_calls import API_CALLS, ApiCall, Page, Pagination
from iaso.tasks.mobile_app_setup.http_client import HttpClient


SERVER = "https://iaso.test"


def query_params_sent():
    """The query params of each request recorded by `responses`, in order, with a string for each value."""
    return [dict(parse_qsl(urlparse(call.request.url).query)) for call in responses.calls]


class ApiCallTest(SimpleTestCase):
    def test_is_enabled(self):
        self.assertTrue(ApiCall(path="/api/x/", filename="x").is_enabled({}))
        flagged = ApiCall(path="/api/x/", filename="x", required_feature_flag="ENTITY")
        self.assertTrue(flagged.is_enabled({"ENTITY"}))
        self.assertFalse(flagged.is_enabled({"PLANNING"}))

    def test_filenames_are_unique(self):
        filenames = [call.filename for call in API_CALLS]
        self.assertEqual(len(filenames), len(set(filenames)))


class FetchPagesTest(SimpleTestCase):
    def setUp(self):
        self.client = HttpClient(SERVER)

    @responses.activate
    def test_not_paginated(self):
        responses.add(responses.GET, f"{SERVER}/api/x/", json=[{"id": 1}])
        call = ApiCall(path="/api/x/", filename="x", default_params={"a": "1"})

        pages = list(call.fetch_pages(self.client, "app"))

        self.assertEqual(pages, [Page(filename="x.json", payload=[{"id": 1}])])
        self.assertEqual(query_params_sent(), [{"a": "1", "app_id": "app"}])

    @responses.activate
    def test_paginated(self):
        responses.add(responses.GET, f"{SERVER}/api/x/", json={"page": 1, "pages": 2, "has_next": True, "results": [1]})
        responses.add(
            responses.GET, f"{SERVER}/api/x/", json={"page": 2, "pages": 2, "has_next": False, "results": [2]}
        )
        call = ApiCall(path="/api/x/", filename="x", pagination=Pagination.PAGE, page_size=10)

        pages = list(call.fetch_pages(self.client, "app"))

        pages_info = [(page.filename, page.number, page.total_pages) for page in pages]
        self.assertEqual(pages_info, [("x-1.json", 1, 2), ("x-2.json", 2, 2)])
        self.assertEqual(
            query_params_sent(),
            [
                {"app_id": "app", "page": "1", "limit": "10"},
                {"app_id": "app", "page": "2", "limit": "10"},
            ],
        )

    @responses.activate
    def test_paginated_endpoint_returning_a_list(self):
        responses.add(responses.GET, f"{SERVER}/api/x/", json=[1, 2])
        call = ApiCall(path="/api/x/", filename="x", pagination=Pagination.PAGE)

        pages = list(call.fetch_pages(self.client, "app"))

        self.assertEqual([(p.filename, p.payload, p.total_pages) for p in pages], [("x-1.json", [1, 2], 1)])

    @responses.activate
    def test_cursor_pagination(self):
        # The server only counts the first page: `count` and `pages` are None on the next ones.
        responses.add(
            responses.GET,
            f"{SERVER}/api/x/",
            json={"page": 1, "pages": 3, "count": 3, "has_next": True, "results": [1], "next_cursor": "c1"},
        )
        responses.add(
            responses.GET,
            f"{SERVER}/api/x/",
            json={"page": 2, "pages": None, "count": None, "has_next": True, "results": [2], "next_cursor": "c2"},
        )
        responses.add(
            responses.GET,
            f"{SERVER}/api/x/",
            json={"page": 3, "pages": None, "count": None, "has_next": False, "results": [3], "next_cursor": None},
        )
        call = ApiCall(path="/api/x/", filename="x", pagination=Pagination.CURSOR, page_size=1)

        pages = list(call.fetch_pages(self.client, "app"))

        # The server echoes the page numbers that are sent.
        self.assertEqual(
            query_params_sent(),
            [
                {"app_id": "app", "page": "1", "limit": "1"},
                {"app_id": "app", "page": "2", "limit": "1", "cursor": "c1"},
                {"app_id": "app", "page": "3", "limit": "1", "cursor": "c2"},
            ],
        )
        self.assertEqual(
            [p.payload for p in pages],
            [
                {"page": 1, "pages": 3, "count": 3, "has_next": True, "results": [1], "next_cursor": "c1"},
                {"page": 2, "pages": 3, "count": 3, "has_next": True, "results": [2], "next_cursor": "c2"},
                {"page": 3, "pages": 3, "count": 3, "has_next": False, "results": [3], "next_cursor": None},
            ],
        )
        self.assertEqual([p.total_pages for p in pages], [3, 3, 3])
