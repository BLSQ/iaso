import io

from unittest import mock

import requests
import responses
import urllib3

from django.test import SimpleTestCase
from rest_framework import status

from iaso.utils.iaso_api_client import HttpClient, IasoClient, IncompleteResponse


class DroppedConnection(io.RawIOBase):
    """A response body whose connection drops while it's read."""

    def readable(self):
        return True

    def readinto(self, buffer):
        raise urllib3.exceptions.ProtocolError("Connection broken")


SERVER = "https://iaso.test"
S3 = "https://bucket.s3.amazonaws.com"


@mock.patch("time.sleep")
class IasoClientTest(SimpleTestCase):
    @responses.activate
    def test_get(self, _sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/", json={"forms": []})
        client = IasoClient(SERVER)
        client.authenticate_with_token("token")

        response = client.get("/api/forms/", params={"app_id": "app"})

        self.assertEqual(response.json(), {"forms": []})
        self.assertEqual(responses.calls[0].request.url, f"{SERVER}/api/forms/?app_id=app")
        self.assertEqual(responses.calls[0].request.headers["Authorization"], "Bearer token")

    @responses.activate
    def test_no_retries(self, _sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/", status=status.HTTP_503_SERVICE_UNAVAILABLE)

        with self.assertRaises(requests.HTTPError):
            IasoClient(SERVER, retries=0).get("/api/forms/")
        self.assertEqual(len(responses.calls), 1)

    @responses.activate
    def test_get_is_retried_on_server_errors(self, _sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/", status=status.HTTP_502_BAD_GATEWAY)
        responses.add(responses.GET, f"{SERVER}/api/forms/", status=status.HTTP_503_SERVICE_UNAVAILABLE)
        responses.add(responses.GET, f"{SERVER}/api/forms/", json={"forms": []})

        response = IasoClient(SERVER, retries=2).get("/api/forms/")

        self.assertEqual(response.json(), {"forms": []})
        self.assertEqual(len(responses.calls), 3)

    @responses.activate
    def test_get_raises_when_retries_are_exhausted(self, _sleep):
        responses.add(
            responses.GET,
            f"{SERVER}/api/forms/",
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
            body="<html>Service unavailable</html>",
        )

        with self.assertRaises(requests.HTTPError):
            IasoClient(SERVER, retries=2).get("/api/forms/")
        self.assertEqual(len(responses.calls), 3)

    @responses.activate
    def test_get_is_retried_when_the_connection_drops_mid_response(self, sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/", body=io.BufferedReader(DroppedConnection()))
        # Truncated: shorter than its Content-Length
        responses.add(responses.GET, f"{SERVER}/api/forms/", body=b'{"forms": [', headers={"Content-Length": "14"})
        responses.add(responses.GET, f"{SERVER}/api/forms/", json={"forms": []})

        response = IasoClient(SERVER, retries=2, backoff_factor=10).get("/api/forms/")

        self.assertEqual(response.json(), {"forms": []})
        self.assertEqual(len(responses.calls), 3)
        self.assertEqual([c.args for c in sleep.call_args_list], [(0,), (20,)])

    @responses.activate
    def test_get_raises_when_the_connection_keeps_dropping(self, _sleep):
        responses.add_callback(
            responses.GET,
            f"{SERVER}/api/forms/",
            callback=lambda request: (200, {}, io.BufferedReader(DroppedConnection())),
        )

        with self.assertRaises(requests.exceptions.ChunkedEncodingError):
            IasoClient(SERVER, retries=1).get("/api/forms/")
        self.assertEqual(len(responses.calls), 2)

    @responses.activate
    def test_get_raises_when_responses_keep_being_truncated(self, _sleep):
        url = "https://bucket.test/forms/form.xml"
        responses.add(responses.GET, url, body=b"<fo", headers={"Content-Length": "7"})

        with self.assertRaises(IncompleteResponse):
            HttpClient(retries=1).get(url)
        self.assertEqual(len(responses.calls), 2)

    @responses.activate
    def test_get_binary_content(self, _sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/1/manifest/", body=b"<manifest/>")

        self.assertEqual(IasoClient(SERVER).get("/api/forms/1/manifest/").content, b"<manifest/>")

    @responses.activate
    def test_file_download_is_retried(self, sleep):
        url = "https://bucket.test/forms/form.xml"
        responses.add(responses.GET, url, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        responses.add(responses.GET, url, body=io.BufferedReader(DroppedConnection()))
        responses.add(responses.GET, url, body=b"<form/>")

        response = HttpClient(retries=2, backoff_factor=10).get(url)

        self.assertEqual(response.content, b"<form/>")
        self.assertEqual(len(responses.calls), 3)
        self.assertEqual([c.args for c in sleep.call_args_list], [(0,), (20,)])

    @responses.activate
    def test_file_download_client_errors_are_not_retried(self, _sleep):
        url = "https://bucket.test/forms/form.xml"
        responses.add(responses.GET, url, status=status.HTTP_404_NOT_FOUND)

        with self.assertRaises(requests.HTTPError):
            HttpClient(retries=2).get(url)
        self.assertEqual(len(responses.calls), 1)

    @responses.activate
    def test_connection_errors_are_retried(self, sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/", body=requests.exceptions.ConnectionError("refused"))

        with self.assertRaises(requests.exceptions.ConnectionError):
            IasoClient(SERVER, retries=2, backoff_factor=10).get("/api/forms/")
        self.assertEqual(len(responses.calls), 3)
        self.assertEqual([c.args for c in sleep.call_args_list], [(0,), (20,)])

    @responses.activate
    def test_timeouts_are_retried(self, _sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/", body=requests.exceptions.ReadTimeout("timeout"))
        responses.add(responses.GET, f"{SERVER}/api/forms/", json={"forms": []})

        response = IasoClient(SERVER, retries=1).get("/api/forms/")

        self.assertEqual(response.json(), {"forms": []})
        self.assertEqual(len(responses.calls), 2)

    @responses.activate
    def test_client_errors_are_not_retried(self, _sleep):
        responses.add(
            responses.GET, f"{SERVER}/api/forms/", status=status.HTTP_404_NOT_FOUND, json={"detail": "Not found."}
        )

        with self.assertRaises(requests.HTTPError):
            IasoClient(SERVER, retries=2).get("/api/forms/")
        self.assertEqual(len(responses.calls), 1)

    @responses.activate
    def test_timeout_is_passed_to_each_request(self, _sleep):
        responses.add(responses.GET, f"{SERVER}/api/forms/", json=[])
        client = IasoClient(SERVER, timeout=(1, 2))

        with mock.patch.object(client.session, "request", wraps=client.session.request) as request:
            client.get("/api/forms/")

        self.assertEqual(request.call_args.kwargs["timeout"], (1, 2))


class StorageDownloadTest(SimpleTestCase):
    @responses.activate
    def test_download(self):
        url = f"{S3}/acc/form_attachments/form_a/image.png?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=abc"
        content = bytes(range(256))  # binary content
        responses.add(responses.GET, url, body=content, content_type="image/png")

        self.assertEqual(HttpClient().get(url).content, content)

        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(responses.calls[0].request.url, url)
