import io
import json
import zipfile

from unittest import mock

import responses

from django.test import SimpleTestCase

from iaso.tasks.mobile_app_setup.api_calls import ApiCall
from iaso.tasks.mobile_app_setup.archive import ZipArchive
from iaso.tasks.mobile_app_setup.assets import AssetFile
from iaso.tasks.mobile_app_setup.exporter import export_app_setup


SERVER = "https://iaso.test"
S3 = "https://bucket.s3.amazonaws.com"


class ExportAppSetupTest(SimpleTestCase):
    def export(self, api_calls, access_token="token", **kwargs):
        buffer = io.BytesIO()
        archive = ZipArchive(buffer)
        export_app_setup(
            server_url=SERVER,
            archive=archive,
            app_id="app",
            api_calls=api_calls,
            progress=mock.Mock(),
            access_token=access_token,
            **kwargs,
        )
        archive.close()
        return zipfile.ZipFile(buffer)

    def add_app_info(self, needs_authentication, feature_flags=()):
        app_info = {
            "name": "App",
            "app_id": "app",
            "needs_authentication": needs_authentication,
            "feature_flags": [{"code": code, "name": code} for code in feature_flags],
        }
        responses.add(responses.GET, f"{SERVER}/api/apps/current/", json=app_info)

    @responses.activate
    def test_does_not_authenticate_when_not_needed(self):
        self.add_app_info(needs_authentication=False)
        responses.add(responses.GET, f"{SERVER}/api/a/", json=[])

        self.export([ApiCall(path="/api/a/", filename="a")])

        authorization_headers = [call.request.headers.get("Authorization") for call in responses.calls]
        self.assertEqual(authorization_headers, [None, None])

    @responses.activate
    def test_authenticates_before_the_api_calls(self):
        self.add_app_info(needs_authentication=True)
        responses.add(responses.GET, f"{SERVER}/api/a/", json=[])

        self.export([ApiCall(path="/api/a/", filename="a")], access_token="token")

        authorization_headers = [call.request.headers.get("Authorization") for call in responses.calls]
        self.assertEqual(authorization_headers, [None, "Bearer token"])

    @responses.activate
    def test_writes_the_responses_of_the_enabled_calls(self):
        self.add_app_info(needs_authentication=False, feature_flags=["ENTITY"])
        responses.add(responses.GET, f"{SERVER}/api/a/", json={"a": 1})
        calls = [
            ApiCall(path="/api/a/", filename="a", required_feature_flag="ENTITY"),
            ApiCall(path="/api/b/", filename="b", required_feature_flag="PLANNING"),
        ]

        archive = self.export(calls)

        self.assertEqual(archive.namelist(), ["app.json", "a.json"])
        self.assertEqual(json.loads(archive.read("a.json")), {"a": 1})
        requested_urls = [call.request.url for call in responses.calls]
        self.assertNotIn(f"{SERVER}/api/b/?app_id=app", requested_urls)

    @responses.activate
    def test_downloads_the_asset_files(self):
        self.add_app_info(needs_authentication=True)
        responses.add(responses.GET, f"{SERVER}/api/a/", json={"file": f"{S3}/f.xml"})
        responses.add(responses.GET, f"{S3}/f.xml", body=b"f")
        responses.add(responses.GET, f"{S3}/g.xml", body=b"g")
        responses.add(responses.GET, f"{SERVER}/api/h/", body=b"h")

        def extract_asset_files(payload, app_id):
            url, payload["file"] = payload["file"], "files/f.xml"
            return [
                AssetFile(path="files/f.xml", url=url),
                AssetFile(path="files/g.xml", url=f"{S3}/g.xml", rewrite=lambda content: content.upper()),
                AssetFile(path="files/h.xml", url="/api/h/", from_api=True),  # should use api client
            ]

        archive = self.export([ApiCall(path="/api/a/", filename="a", extract_asset_files=extract_asset_files)])

        self.assertEqual(json.loads(archive.read("a.json")), {"file": "files/f.xml"})
        self.assertEqual(archive.read("files/f.xml"), b"f")
        self.assertEqual(archive.read("files/g.xml"), b"G")
        self.assertEqual(archive.read("files/h.xml"), b"h")
        # The storage files are downloaded without the API's authentication
        headers = {call.request.url: call.request.headers.get("Authorization") for call in responses.calls}
        self.assertEqual(headers[f"{S3}/f.xml"], None)
        self.assertEqual(headers[f"{SERVER}/api/h/"], "Bearer token")

    @responses.activate
    def test_response_editors_edit_the_responses_after_their_files(self):
        self.add_app_info(needs_authentication=False)
        responses.add(responses.GET, f"{SERVER}/api/a/", json={"file": f"{S3}/f.xml", "value": 1})
        responses.add(responses.GET, f"{S3}/f.xml", body=b"f")

        def extract_asset_files(payload, app_id):
            url, payload["file"] = payload["file"], "files/f.xml"
            return [AssetFile(path="files/f.xml", url=url)]

        def edit_response(filename, payload):
            # Called after the file URLs have been rewritten.
            self.assertEqual((filename, payload["file"]), ("a", "files/f.xml"))
            payload["value"] = 2

        archive = self.export(
            [ApiCall(path="/api/a/", filename="a", extract_asset_files=extract_asset_files)],
            response_editors=[edit_response],
        )

        self.assertEqual(json.loads(archive.read("a.json")), {"file": "files/f.xml", "value": 2})
