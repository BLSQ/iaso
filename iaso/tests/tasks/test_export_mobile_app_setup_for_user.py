import io
import json
import re
import zipfile

from unittest import mock
from urllib.parse import parse_qs, parse_qsl, urlparse

import responses

from django.core.files.storage import default_storage
from django.test import override_settings

from iaso.models import ERRORED, SUCCESS, Account, FeatureFlag, Project, Task
from iaso.tasks.export_mobile_app_setup_for_user import (
    ORG_UNITS_OUTSIDE_PYRAMID_WARNING,
    export_mobile_app_setup_for_user,
)
from iaso.tasks.mobile_app_setup import http_client
from iaso.tasks.mobile_app_setup.api_calls import API_CALLS
from iaso.test import TestCase
from iaso.utils.encryption import PasswordCipher


PASSWORD = "supersecret"
DNS_DOMAIN = "iaso.test"
SERVER = f"https://{DNS_DOMAIN}"
# The files the API responses reference (form versions, attachments, reports) are signed storage URLs.
STORAGE = "https://iaso-bucket.s3.amazonaws.com"
SIGNATURE = "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=abc123"
REPORT_PATH = "/test/reports/report_1.zip"
REPORT_URL = f"{STORAGE}{REPORT_PATH}{SIGNATURE}"

ALL_FEATURE_FLAGS = [
    FeatureFlag.ENTITY,
    FeatureFlag.REPORTS,
    FeatureFlag.MOBILE_ORG_UNIT_REGISTRY,
]

FORM_ATTACHMENTS = {
    10: [
        f"{STORAGE}/test/form_attachments/form_a/image_1.png{SIGNATURE}",
        f"{STORAGE}/test/form_attachments/form_a/image_2.png{SIGNATURE}",
    ],
    11: [f"{STORAGE}/test/form_attachments/form_b/choices.csv{SIGNATURE}"],
}


def _manifest(urls):
    media_files = "".join(
        f"<mediaFile><filename>{url.split('?')[0].split('/')[-1]}</filename><hash>md5:abc</hash>"
        f"<downloadUrl>{url.replace('&', '&amp;')}</downloadUrl></mediaFile>"
        for url in urls
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><manifest xmlns="http://openrosa.org/xforms/xformsManifest">{media_files}</manifest>'


def _page(results, page, pages, count):
    return {
        "count": count,
        "results": results,
        "has_next": page < pages,
        "has_previous": page > 1,
        "page": page,
        "pages": pages,
        "limit": 1,
    }


def _url_pattern(url):
    """Matches `url` independently of its query string (ignore a storage signature)."""
    return re.compile(re.escape(url.split("?")[0]) + r"(\?.*)?$")


class FakeIasoServer:
    """Fakes the Iaso server the task calls over HTTP (API calls and file downloads)."""

    def __init__(self, feature_flags=None, needs_authentication=True):
        self.feature_flags = ALL_FEATURE_FLAGS if feature_flags is None else feature_flags
        self.needs_authentication = needs_authentication
        self.mock = responses.RequestsMock(assert_all_requests_are_fired=False)
        self._register()

    def __enter__(self):
        self.mock.__enter__()
        return self

    def __exit__(self, *exc_info):
        # The recorded calls are reset when the mock stops.
        self.calls = list(self.mock.calls)
        return self.mock.__exit__(*exc_info)

    def calls_to(self, path):
        return [call for call in self.calls if urlparse(call.request.url).path == path]

    def query_params_sent_to(self, path):
        """
        A list of the query params of each call made to `path`.

        Note: paginated endpoints are called once per page, e.g. for 2 pages:
        `[{"app_id": "project.app", "page": "1"}, {"app_id": "project.app", "page": "2"}]`.
        """
        return [dict(parse_qsl(urlparse(call.request.url).query)) for call in self.calls_to(path)]

    def _json(self, path, payload):
        self.mock.add(responses.GET, f"{SERVER}{path}", json=payload)

    def _paginated(self, path, pages):
        count = sum(len(page) for page in pages)

        def callback(request):
            page = int(parse_qs(urlparse(request.url).query)["page"][0])
            body = _page(pages[page - 1], page, len(pages), count)
            return 200, {}, json.dumps(body)

        self.mock.add_callback(responses.GET, f"{SERVER}{path}", callback=callback)

    def _cursor_paginated(self, path, pages):
        """Cursor pagination as implemented on the mobile entity endpoints."""
        count = sum(len(page) for page in pages)

        def callback(request):
            query = parse_qs(urlparse(request.url).query)
            page = int(query["page"][0])
            body = _page(pages[page - 1], page, len(pages), count)
            if "cursor" in query:
                assert query["cursor"] == [f"after-page-{page - 1}"], query
                body.update(count=None, pages=None)
            body["next_cursor"] = f"after-page-{page}" if body["has_next"] else None
            return 200, {}, json.dumps(body)

        self.mock.add_callback(responses.GET, f"{SERVER}{path}", callback=callback)

    def _file(self, url, body):
        self.mock.add(responses.GET, _url_pattern(url), body=body)

    def _register(self):
        self._json(
            "/api/apps/current/",
            {
                "id": "project.app",
                "name": "Project",
                "app_id": "project.app",
                "needs_authentication": self.needs_authentication,
                "feature_flags": [{"name": code, "code": code} for code in self.feature_flags],
            },
        )
        self._json("/api/orgunittypes/", {"orgUnitTypes": [{"id": 1, "name": "District"}]})
        self._json("/api/mobile/groups/", [{"id": 1, "name": "Group"}])
        self._json("/api/mobile/group_sets/", {"groupSets": []})
        self._json("/api/mobile/forms/", {"forms": [{"id": 10}, {"id": 11}]})
        self._json(
            "/api/formversions/",
            {
                "form_versions": [
                    {"id": 1, "form_id": 10, "file": f"{STORAGE}/test/forms/form_a_v1.xml{SIGNATURE}"},
                    {"id": 2, "form_id": 11, "file": f"{STORAGE}/test/forms/form_b_v1.xml{SIGNATURE}"},
                ]
            },
        )
        self._file(f"{STORAGE}/test/forms/form_a_v1.xml", b"<form-a/>")
        self._file(f"{STORAGE}/test/forms/form_b_v1.xml", b"<form-b/>")

        attachments = [
            {"id": index, "form_id": form_id, "file": url}
            for index, (form_id, url) in enumerate(
                (form_id, url) for form_id, urls in FORM_ATTACHMENTS.items() for url in urls
            )
        ]
        self._json("/api/formattachments/", {"results": attachments})
        for form_id, urls in FORM_ATTACHMENTS.items():
            self.mock.add(responses.GET, f"{SERVER}/api/forms/{form_id}/manifest/", body=_manifest(urls))
            for url in urls:
                self._file(url, f"content of {url.split('?')[0]}".encode())

        self._paginated("/api/mobile/orgunits/", [[{"id": 1}, {"id": 2}], [{"id": 3}]])
        self._paginated("/api/mobile/orgunits/changes/configs/", [[{"type": "creation"}, {"type": "edition"}]])
        self._paginated("/api/mobile/orgunits/changes/", [[{"id": 1}], [{"id": 2}]])
        self._json("/api/mobile/storage/passwords/", {"results": []})
        self._json("/api/mobile/storage/blacklisted/", {"results": []})
        self._cursor_paginated("/api/mobile/entities/", [[{"id": "e1"}], [{"id": "e2"}], [{"id": "e3"}]])
        self._cursor_paginated("/api/mobile/entities/deleted/", [[]])
        self._paginated("/api/mobile/entitytypes/", [[{"id": 1}]])
        self._json(
            "/api/mobile/reports/",
            [{"name": "Report 1", "url": REPORT_URL}],
        )
        self._file(REPORT_URL, b"report-1")
        self._json("/api/mobile/workflows/", {"workflows": []})


@override_settings(DNS_DOMAIN=DNS_DOMAIN)
class ExportMobileAppSetupTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = Account.objects.create(name="Account")
        cls.project = Project.objects.create(name="Project", app_id="project.app", account=cls.account)
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)

    def setUp(self):
        self.task = Task.objects.create(name="export_mobile_app_setup", launcher=self.user, account=self.account)
        sleep_patcher = mock.patch("time.sleep")
        self.sleep_mock = sleep_patcher.start()
        self.addCleanup(sleep_patcher.stop)

    def run_export(self, server, **kwargs):
        with server:
            export_mobile_app_setup_for_user(
                user_id=self.user.id,
                project_id=self.project.id,
                password=PASSWORD,
                task=self.task,
                _immediate=True,
                **kwargs,
            )
        self.task.refresh_from_db()

    def open_export(self) -> zipfile.ZipFile:
        with default_storage.open(self.task.result_file.file, "rb") as encrypted:
            return zipfile.ZipFile(io.BytesIO(PasswordCipher.decrypt(encrypted.read(), PASSWORD)))


class ExportMobileAppSetupTest(ExportMobileAppSetupTestCase):
    def test_export_succeeds_and_saves_encrypted_zip(self):
        self.run_export(FakeIasoServer())

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertRegex(self.task.result_file.file, r"^export-files/mobile-app-export-[0-9a-f-]+\.zip$")
        self.assertIsNone(self.task.result_file.expires_at)
        self.assertTrue(default_storage.exists(self.task.result_file.file))

    def test_reports_the_name_chosen_by_the_storage(self):
        # With `AWS_S3_FILE_OVERWRITE=False`, the storage could save the file under another name than the requested one.
        with mock.patch.object(default_storage, "get_available_name", return_value="export-files/renamed.zip"):
            self.run_export(FakeIasoServer())

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertEqual(self.task.result_file.file, "export-files/renamed.zip")
        self.assertTrue(default_storage.exists("export-files/renamed.zip"))

    def test_zip_contents(self):
        self.run_export(FakeIasoServer())

        names = set(self.open_export().namelist())
        self.assertEqual(
            names,
            {
                "app.json",
                "orgunittypes.json",
                "groups.json",
                "groupsets.json",
                "forms.json",
                "formversions.json",
                "forms/form_a_v1.xml",
                "forms/form_b_v1.xml",
                "formattachments.json",
                "formattachments/10/image_1.png",
                "formattachments/10/image_2.png",
                "formattachments/10/manifest.xml",
                "formattachments/11/choices.csv",
                "formattachments/11/manifest.xml",
                "orgunitchangerequestconfigs-1.json",
                "orgunitchanges-1.json",
                "orgunitchanges-2.json",
                "storage-passwords.json",
                "storage-blacklisted.json",
                "entitytypes-1.json",
                "reports.json",
                "reports/report_1.zip",
                "workflows.json",
                "orgunits-1.json",
                "orgunits-2.json",
                "entities-1.json",
                "entities-2.json",
                "entities-3.json",
                "deletedentities-1.json",
            },
        )

    def test_paginated_resources_are_saved_page_by_page(self):
        self.run_export(FakeIasoServer())
        archive = self.open_export()

        org_units_page_1 = json.loads(archive.read("orgunits-1.json"))
        org_units_page_2 = json.loads(archive.read("orgunits-2.json"))
        entities_page_2 = json.loads(archive.read("entities-2.json"))
        self.assertEqual(org_units_page_1["results"], [{"id": 1}, {"id": 2}])
        self.assertEqual(org_units_page_2["results"], [{"id": 3}])
        self.assertEqual(entities_page_2["results"], [{"id": "e2"}])

    def test_entities_use_cursor_pagination(self):
        server = FakeIasoServer()
        self.run_export(server)
        archive = self.open_export()

        entities_params = server.query_params_sent_to("/api/mobile/entities/")
        self.assertEqual([params.get("cursor") for params in entities_params], [None, "after-page-1", "after-page-2"])
        self.assertEqual([params["page"] for params in entities_params], ["1", "2", "3"])

        # The cursor of each page is kept in the zip, the last page has none.
        pages = [json.loads(archive.read(f"entities-{page}.json")) for page in [1, 2, 3]]
        self.assertEqual([page["next_cursor"] for page in pages], ["after-page-1", "after-page-2", None])

        # The totals of the first page are copied to the next ones.
        for page, entities in zip([1, 2, 3], pages):
            self.assertEqual(
                entities,
                {
                    "count": 3,
                    "results": [{"id": f"e{page}"}],
                    "has_next": page < 3,
                    "has_previous": page > 1,
                    "page": page,
                    "pages": 3,
                    "limit": 1,
                    "next_cursor": f"after-page-{page}" if page < 3 else None,
                },
            )

    def test_query_params(self):
        server = FakeIasoServer()
        self.run_export(server)

        orgunits_params = server.query_params_sent_to("/api/mobile/orgunits/")
        self.assertEqual(
            orgunits_params,
            [
                {"shapes": "0", "app_id": "project.app", "page": "1", "limit": "5000"},
                {"shapes": "0", "app_id": "project.app", "page": "2", "limit": "5000"},
            ],
        )
        for call in server.calls:
            if urlparse(call.request.url).path.startswith("/api/"):
                self.assertIn("app_id=project.app", call.request.url)

    def test_org_unit_change_requests_query_params(self):
        server = FakeIasoServer()
        self.run_export(server)

        configs_params = server.query_params_sent_to("/api/mobile/orgunits/changes/configs/")
        changes_params = server.query_params_sent_to("/api/mobile/orgunits/changes/")
        [forms_params] = server.query_params_sent_to("/api/mobile/forms/")

        self.assertEqual(
            configs_params,
            [{"include_creation": "1", "app_id": "project.app", "page": "1", "limit": "5000"}],
        )
        self.assertEqual(
            changes_params,
            [
                {"app_id": "project.app", "page": "1", "limit": "1000"},
                {"app_id": "project.app", "page": "2", "limit": "1000"},
            ],
        )
        self.assertIn("org_unit_groups", forms_params["fields"].split(","))

    def test_api_calls_config_is_not_mutated(self):
        api_calls_before = [(call, dict(call.default_params)) for call in API_CALLS]

        self.run_export(FakeIasoServer())

        self.assertEqual([(call, dict(call.default_params)) for call in API_CALLS], api_calls_before)
        # Also catches a mutation made by an earlier test run in the same process.
        for call in API_CALLS:
            for param in ["app_id", "page", "limit"]:
                with self.subTest(path=call.path, param=param):
                    self.assertNotIn(param, call.default_params)

    def test_file_urls_are_rewritten_to_files_in_the_zip(self):
        self.run_export(FakeIasoServer())
        archive = self.open_export()
        names = set(archive.namelist())

        form_versions = json.loads(archive.read("formversions.json"))["form_versions"]
        self.assertEqual([v["file"] for v in form_versions], ["forms/form_a_v1.xml", "forms/form_b_v1.xml"])
        self.assertEqual(archive.read("forms/form_a_v1.xml"), b"<form-a/>")

        reports = json.loads(archive.read("reports.json"))
        self.assertEqual([r["url"] for r in reports], ["reports/report_1.zip"])
        self.assertEqual(archive.read("reports/report_1.zip"), b"report-1")

        attachments = json.loads(archive.read("formattachments.json"))["results"]
        self.assertEqual(
            [a["file"] for a in attachments],
            ["formattachments/10/image_1.png", "formattachments/10/image_2.png", "formattachments/11/choices.csv"],
        )
        for path in [v["file"] for v in form_versions] + [r["url"] for r in reports] + [a["file"] for a in attachments]:
            self.assertIn(path, names)
        self.assertEqual(
            archive.read("formattachments/10/image_2.png"),
            f"content of {STORAGE}/test/form_attachments/form_a/image_2.png".encode(),
        )

    def test_manifest_download_urls_point_to_each_attachment(self):
        self.run_export(FakeIasoServer())
        archive = self.open_export()

        for form_id, expected in [
            (10, ["formattachments/10/image_1.png", "formattachments/10/image_2.png"]),
            (11, ["formattachments/11/choices.csv"]),
        ]:
            manifest = archive.read(f"formattachments/{form_id}/manifest.xml").decode()
            self.assertEqual(re.findall(r"<downloadUrl>(.*?)</downloadUrl>", manifest), expected)
            self.assertIn("<hash>md5:abc</hash>", manifest)

    def test_manifest_is_downloaded_once_per_form(self):
        server = FakeIasoServer()
        self.run_export(server)

        self.assertEqual(len(server.calls_to("/api/forms/10/manifest/")), 1)
        self.assertEqual(len(server.calls_to("/api/forms/11/manifest/")), 1)

    def test_auth_header_is_only_sent_to_the_api(self):
        server = FakeIasoServer()
        self.run_export(server)

        for call in server.calls:
            url = call.request.url
            if url.startswith(f"{SERVER}/api/") and not url.startswith(f"{SERVER}/api/apps/current/"):
                # Including the form manifests
                self.assertTrue(call.request.headers["Authorization"].startswith("Bearer "), url)
            else:
                # The app info (before authentication) and the media files
                self.assertNotIn("Authorization", call.request.headers, url)
        self.assertEqual(len(server.calls_to("/api/forms/10/manifest/")), 1)
        self.assertEqual(len(server.calls_to(REPORT_PATH)), 1)

    def test_no_auth_header_when_app_does_not_need_authentication(self):
        server = FakeIasoServer(needs_authentication=False)
        self.run_export(server)

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        for call in server.calls:
            self.assertNotIn("Authorization", call.request.headers, call.request.url)

    def test_feature_flags(self):
        server = FakeIasoServer(feature_flags=[])
        self.run_export(server)

        names = set(self.open_export().namelist())
        for skipped in [
            "entities-1.json",
            "deletedentities-1.json",
            "entitytypes-1.json",
            "storage-passwords.json",
            "storage-blacklisted.json",
            "workflows.json",
            "orgunitchangerequestconfigs-1.json",
            "orgunitchanges-1.json",
            "reports.json",
        ]:
            self.assertNotIn(skipped, names)
        self.assertIn("orgunits-1.json", names)
        self.assertEqual(server.calls_to("/api/mobile/entities/"), [])


class ExportMobileAppSetupProgressTest(ExportMobileAppSetupTestCase):
    def test_progress(self):
        reported = []
        original = Task.report_progress_and_stop_if_killed

        def record(task, progress_value=None, progress_message=None, end_value=None, **kwargs):
            reported.append((progress_value, progress_message, end_value))
            return original(task, progress_value, progress_message, end_value, **kwargs)

        with mock.patch.object(Task, "report_progress_and_stop_if_killed", autospec=True, side_effect=record):
            self.run_export(FakeIasoServer())

        expected_end_value = 2 + sum(call.sub_steps for call in API_CALLS)
        self.assertEqual(reported[0], (0, "Starting", expected_end_value))
        self.assertEqual(self.task.end_value, expected_end_value)

        values = [value for value, _, _ in reported if value is not None]
        self.assertEqual(values, sorted(values), "progress never goes backwards")
        self.assertEqual(values[-1], expected_end_value)

        messages = [message for _, message, _ in reported]
        self.assertIn("Fetching orgunits (page 1/2)", messages)
        self.assertIn("Fetching orgunits (page 2/2)", messages)
        self.assertIn("Fetching entities (page 3/3)", messages)
        self.assertIn("Fetching forms", messages)


class ExportMobileAppSetupRetryTest(ExportMobileAppSetupTestCase):
    """Test the retries on failed API calls and downloads."""

    def test_api_call_is_retried(self):
        server = FakeIasoServer()
        server.mock.replace(responses.GET, f"{SERVER}/api/mobile/forms/", status=502, body="Bad gateway")
        server.mock.add(responses.GET, f"{SERVER}/api/mobile/forms/", json={"forms": [{"id": 10}]})

        self.run_export(server)

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertEqual(len(server.calls_to("/api/mobile/forms/")), 2)
        self.assertEqual(json.loads(self.open_export().read("forms.json")), {"forms": [{"id": 10}]})

    def test_download_is_retried(self):
        server = FakeIasoServer()
        server.mock.replace(responses.GET, _url_pattern(REPORT_URL), status=503)
        server.mock.add(responses.GET, _url_pattern(REPORT_URL), body=b"report-1")

        self.run_export(server)

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertEqual(len(server.calls_to(REPORT_PATH)), 2)
        self.assertEqual(self.open_export().read("reports/report_1.zip"), b"report-1")

    def test_task_errors_when_retries_are_exhausted(self):
        server = FakeIasoServer()
        server.mock.replace(responses.GET, _url_pattern(REPORT_URL), status=503)

        self.run_export(server)

        self.assertEqual(self.task.status, ERRORED)
        self.assertEqual(len(server.calls_to(REPORT_PATH)), 1 + http_client.RETRIES)
        self.assertIsNone(self.task.result_file)


class ExportMobileAppSetupExportHooksTest(ExportMobileAppSetupTestCase):
    def setUp(self):
        super().setUp()
        self.export_hook_calls = []
        self.edited = []

        def export_hook(project, options):
            self.export_hook_calls.append((project, options))
            if not options.get("mark"):
                return None

            def edit_response(filename, payload):
                self.edited.append(filename)
                if filename == "entities":
                    for entity in payload["results"]:
                        entity["marked"] = True

            return edit_response

        patcher = mock.patch("iaso.tasks.mobile_app_setup.hooks.export_hooks", [export_hook])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_export_hooks_get_the_project_and_options_once_per_export(self):
        self.run_export(FakeIasoServer(), options={"mark": True})

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertEqual(self.export_hook_calls, [(self.project, {"mark": True})])
        archive = self.open_export()
        # Every saved response goes through the response editors, except the app info.
        responses_in_zip = [name for name in archive.namelist() if "/" not in name and name != "app.json"]
        self.assertEqual(len(self.edited), len(responses_in_zip))
        self.assertEqual(json.loads(archive.read("entities-2.json"))["results"], [{"id": "e2", "marked": True}])

    def test_export_hook_returning_none_leaves_the_export_unchanged(self):
        self.run_export(FakeIasoServer(), options={"mark": False})

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertEqual(self.edited, [])
        self.assertNotIn("marked", self.open_export().read("entities-1.json").decode())

    def test_without_options(self):
        """Test that the tasks created before the options were added can be relaunched."""
        self.run_export(FakeIasoServer())

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertEqual(self.export_hook_calls, [(self.project, {})])
        self.assertNotIn("marked", self.open_export().read("entities-1.json").decode())


class ExportMobileAppSetupWarningTest(ExportMobileAppSetupTestCase):
    def add_feature_flags(self, *codes):
        self.project.feature_flags.add(*FeatureFlag.objects.filter(code__in=codes))

    def test_warns_when_entities_can_be_outside_the_downloaded_org_units(self):
        self.add_feature_flags(FeatureFlag.ENTITY, FeatureFlag.LIMIT_OU_DOWNLOAD_TO_ROOTS)

        self.run_export(FakeIasoServer())

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertIn(ORG_UNITS_OUTSIDE_PYRAMID_WARNING, self.task.progress_message)

    def test_no_warning_when_the_whole_pyramid_is_downloaded(self):
        self.add_feature_flags(FeatureFlag.ENTITY)

        self.run_export(FakeIasoServer())

        self.assertEqual(self.task.status, SUCCESS, self.task.result)
        self.assertNotIn(ORG_UNITS_OUTSIDE_PYRAMID_WARNING, self.task.progress_message)
