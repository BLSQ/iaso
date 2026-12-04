"""Contract tests: the real API endpoints behave the way the export relies on."""

import dataclasses
import json
import math
import re
import uuid

from unittest import mock
from urllib.parse import unquote

from django.core.files.base import ContentFile
from rest_framework import status

from iaso import models as m
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION, CORE_REPORTS_PERMISSION
from iaso.tasks.mobile_app_setup.api_calls import API_CALLS, Pagination
from iaso.tasks.mobile_app_setup.assets import AssetFile
from iaso.test import APITestCase
from iaso.tests.api.entities.common_base_with_setup import EntityAPITestCase
from iaso.tests.api.org_unit_change_request_configurations.common_base_with_setup import OUCRCAPIBase


class AssetFilesContractTest(APITestCase):
    """Verify the API surface of the endpoints with file references."""

    @classmethod
    def setUpTestData(cls):
        account = m.Account.objects.create(name="Account")
        cls.project = m.Project.objects.create(name="Project", app_id="project.app", account=account)
        cls.user = cls.create_user_with_profile(
            username="user", account=account, permissions=[CORE_FORMS_PERMISSION, CORE_REPORTS_PERMISSION]
        )

        cls.group = m.Group.objects.create(name="Group")
        cls.form = m.Form.objects.create(name="Form")
        cls.form.org_unit_groups.add(cls.group)
        cls.project.forms.add(cls.form)
        cls.form_version = m.FormVersion.objects.create(
            form=cls.form, version_id="1", file=ContentFile(b"<form/>", name="form.xml")
        )
        cls.attachments = [
            cls.form.attachments.create(name="image", file=ContentFile(b"png", name="image.png"), md5="1"),
            # The storage sanitizes the `&` and spaces, the `é` stays and is encoded in the URLs.
            cls.form.attachments.create(name="choices", file=ContentFile(b"csv", name="choices & more é.csv"), md5="2"),
        ]

        # A form with attachments in another project of the account, which the user has access to.
        other_project = m.Project.objects.create(name="Other project", app_id="other.app", account=account)
        cls.other_form = m.Form.objects.create(name="Other form")
        other_project.forms.add(cls.other_form)
        cls.other_form.attachments.create(name="other", file=ContentFile(b"png", name="other.png"), md5="3")

        cls.report_version = m.ReportVersion.objects.create(
            name="Report v1", file=ContentFile(b"zip", name="report.zip"), status="published"
        )
        m.Report.objects.create(name="Report", published_version=cls.report_version, project=cls.project)

    def setUp(self):
        self.client.force_authenticate(self.user)

    def fetch_payload_and_files(self, filename):
        """Return the call response, the payload (with rewritten URLs) and the files found in it."""
        call = next(call for call in API_CALLS if call.filename == filename)
        [page] = call.fetch_pages(self.client, self.project.app_id)
        response = json.loads(json.dumps(page.payload))
        files = call.extract_asset_files(page.payload, self.project.app_id)
        return response, page.payload, files

    def test_form_versions(self):
        response, payload, files = self.fetch_payload_and_files("formversions")

        stored_url = self.form_version.file.url
        url = response["form_versions"][0]["file"]
        self.assertEqual(url, f"http://testserver{stored_url}")
        path = f"forms/{stored_url.split('/')[-1]}"
        self.assertEqual(files, [AssetFile(path=path, url=url)])
        self.assertEqual(payload["form_versions"][0]["file"], path)

    def test_reports(self):
        response, payload, files = self.fetch_payload_and_files("reports")

        stored_url = self.report_version.file.url
        url = response[0]["url"]
        self.assertEqual(url, f"http://testserver{stored_url}")
        path = f"reports/{stored_url.split('/')[-1]}"
        self.assertEqual(files, [AssetFile(path=path, url=url)])
        self.assertEqual(payload[0]["url"], path)

    def test_form_attachments_and_their_manifest_point_to_the_same_files(self):
        response, payload, files = self.fetch_payload_and_files("formattachments")

        # Check that the attachments are only of the project's forms, not of the other projects.
        form_ids = [attachment["form_id"] for attachment in response["results"]]
        self.assertEqual(form_ids, [self.form.id, self.form.id])
        attachment_paths = sorted(attachment["file"] for attachment in payload["results"])
        expected_paths = sorted(
            f"formattachments/{self.form.id}/{unquote(attachment.file.url.split('/')[-1])}"
            for attachment in self.attachments
        )
        self.assertEqual(attachment_paths, expected_paths)
        # Check that special characters are encoded in URLs, and decoded in the zip file paths.
        self.assertIn("%C3%A9", self.attachments[1].file.url)
        self.assertIn("é", attachment_paths[0])
        self.assertEqual(sorted(file.path for file in files if not file.from_api), attachment_paths)

        [manifest] = [file for file in files if file.from_api]
        manifest_response = self.client.get(manifest.url)
        self.assertEqual(manifest_response.status_code, status.HTTP_200_OK, manifest_response.content)
        rewritten = manifest.rewrite(manifest_response.content).decode("utf-8")

        download_urls = sorted(re.findall(r"<downloadUrl>(.*?)</downloadUrl>", rewritten))
        self.assertEqual(download_urls, attachment_paths)

    def test_forms_include_their_org_unit_groups(self):
        call = next(call for call in API_CALLS if call.filename == "forms")
        [page] = call.fetch_pages(self.client, self.project.app_id)

        [form] = page.payload["forms"]
        group_ids = [group["id"] for group in form["org_unit_groups"]]
        self.assertEqual(group_ids, [self.group.id])


class OrgUnitChangeRequestConfigsContractTest(OUCRCAPIBase):
    PAGE_SIZE = 4

    def test_configs_are_saved_page_by_page(self):
        self.client.force_authenticate(self.user_ash_ketchum)
        call = next(call for call in API_CALLS if call.filename == "orgunitchangerequestconfigs")
        call = dataclasses.replace(call, page_size=self.PAGE_SIZE)

        with mock.patch.object(self.client, "get", wraps=self.client.get) as client_get:
            pages = list(call.fetch_pages(self.client, self.app_id))

        count = pages[0].payload["count"]
        self.assertGreater(count, self.PAGE_SIZE)
        page_count = math.ceil(count / self.PAGE_SIZE)
        filenames = [page.filename for page in pages]
        self.assertEqual(
            filenames, [f"orgunitchangerequestconfigs-{number}.json" for number in range(1, page_count + 1)]
        )
        sent_params = [params for _path, params in (request.args for request in client_get.call_args_list)]
        self.assertEqual({params["include_creation"] for params in sent_params}, {"1"})
        types = [config["type"] for page in pages for config in page.payload["results"]]
        self.assertEqual(len(types), count)
        self.assertIn("creation", types)


class EntityCursorPaginationContractTest(EntityAPITestCase):
    """Verify the surface of the mobile entity endpoints.

    This is a tripwire test designed to test the pagination with the real mobile entity api.
    While most of the task treats the API as opaque and just saves the json payloads to the zip,
    the entity api calls rely on specific cursor pagination behavior.
    """

    ENTITY_COUNT = 3
    PAGE_SIZE = 2
    PAGE_COUNT = math.ceil(ENTITY_COUNT / PAGE_SIZE)

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.entities = [cls.create_entity(f"entity_{i}") for i in range(cls.ENTITY_COUNT)]
        cls.deleted_entities = [cls.create_entity(f"deleted_entity_{i}") for i in range(cls.ENTITY_COUNT)]
        for entity in cls.deleted_entities:
            entity.delete()

    @classmethod
    def create_entity(cls, name):
        instance = cls.create_form_instance(
            project=cls.project, org_unit=cls.ou_country, form=cls.form_1, uuid=uuid.uuid4()
        )
        entity = m.Entity.objects.create(
            name=name, entity_type=cls.entity_type, attributes=instance, account=cls.account
        )
        instance.entity = entity
        instance.save()
        return entity

    def setUp(self):
        self.client.force_authenticate(self.yoda)

    def test_cursor_pagination(self):
        # Each endpoint only returns its own entities: the live ones, or the deleted ones.
        for filename, path, expected_ids in [
            ("entities", "/api/mobile/entities/", [str(entity.uuid) for entity in self.entities]),
            ("deletedentities", "/api/mobile/entities/deleted/", [entity.id for entity in self.deleted_entities]),
        ]:
            with self.subTest(filename):
                # The raw responses of the server, before the task copies the totals of the first page.
                params = {"app_id": self.project.app_id, "limit": self.PAGE_SIZE, "page": 1}
                first_response = self.client.get(path, params)
                first_page = self.assertJSONResponse(first_response, status.HTTP_200_OK)
                second_response = self.client.get(path, {**params, "page": 2, "cursor": first_page["next_cursor"]})
                second_page = self.assertJSONResponse(second_response, status.HTTP_200_OK)

                self.assertIsNotNone(first_page["next_cursor"])
                self.assertIsNone(second_page["next_cursor"])
                self.assertEqual((first_page["count"], first_page["pages"]), (self.ENTITY_COUNT, self.PAGE_COUNT))
                # The server doesn't count the pages after the first one.
                self.assertEqual((second_page["count"], second_page["pages"]), (None, None))
                self.assertEqual([first_page["has_next"], second_page["has_next"]], [True, False])
                # With a cursor, the server echoes the `page` param sent.
                self.assertEqual([first_page["page"], second_page["page"]], [1, 2])

                # The pages saved by the export.
                call = next(call for call in API_CALLS if call.filename == filename)
                self.assertEqual(call.pagination, Pagination.CURSOR)
                call = dataclasses.replace(call, page_size=self.PAGE_SIZE)
                pages = list(call.fetch_pages(self.client, self.project.app_id))

                self.assertEqual([page.number for page in pages], list(range(1, self.PAGE_COUNT + 1)))
                # The task copies the totals of page 1 to the next pages.
                for page in pages:
                    totals = (page.payload["count"], page.payload["pages"], page.total_pages)
                    self.assertEqual(totals, (self.ENTITY_COUNT, self.PAGE_COUNT, self.PAGE_COUNT))
                ids = [entity["id"] for page in pages for entity in page.payload["results"]]
                self.assertEqual(ids, expected_ids)
