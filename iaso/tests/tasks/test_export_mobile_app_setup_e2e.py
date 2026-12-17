"""End-to-end test of the mobile app setup export, against the Iaso API.

The export makes real HTTP requests (with `requests`). `ForwardToDjango` intercepts them and forwards them to Django's
test client, so the real views answer them with the data of the test transaction. File downloads are read from the
default storage (`InMemoryStorage` in tests).
"""

import dataclasses
import io
import json
import math
import os
import re
import uuid
import zipfile

from typing import Optional
from unittest import mock
from urllib.parse import parse_qsl, unquote, urlsplit

import responses

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import Client, override_settings

from iaso import models as m
from iaso.permissions.core_permissions import (
    CORE_ENTITIES_PERMISSION,
    CORE_FORMS_PERMISSION,
    CORE_REPORTS_PERMISSION,
    CORE_STORAGE_PERMISSION,
)
from iaso.tasks import export_mobile_app_setup_for_user as export_task
from iaso.tasks.export_mobile_app_setup_for_user import export_mobile_app_setup_for_user
from iaso.tasks.mobile_app_setup.api_calls import API_CALLS
from iaso.test import TestCase
from iaso.utils.encryption import PasswordCipher


PASSWORD = "supersecret"
DNS_DOMAIN = "testserver"

PAGE_SIZE = 2
DISTRICT_COUNT = 4
ORG_UNIT_COUNT = DISTRICT_COUNT + 1  # The districts and their country
ENTITY_COUNT = 5
DELETED_ENTITY_COUNT = 3
ORG_UNIT_PAGE_COUNT = math.ceil(ORG_UNIT_COUNT / PAGE_SIZE)
ENTITY_PAGE_COUNT = math.ceil(ENTITY_COUNT / PAGE_SIZE)
DELETED_ENTITY_PAGE_COUNT = math.ceil(DELETED_ENTITY_COUNT / PAGE_SIZE)


@dataclasses.dataclass
class ForwardedRequest:
    path: str
    params: dict
    authorization: Optional[str]


class ForwardToDjango:
    """Intercepts the export's HTTP requests and answers them with Django's test client, or the default storage."""

    def __init__(self):
        self.client = Client()
        self.mock = responses.RequestsMock(assert_all_requests_are_fired=False)
        self.mock.add_callback(responses.GET, re.compile(rf"https?://{DNS_DOMAIN}/.*"), callback=self.forward)
        self.requests = []
        self.media_prefix = urlsplit(default_storage.base_url).path

    def __enter__(self):
        self.mock.__enter__()
        return self

    def __exit__(self, *exc_info):
        self.mock.__exit__(*exc_info)

    def requests_to(self, path):
        return [request for request in self.requests if request.path == path]

    def storage_requests(self):
        return [request for request in self.requests if request.path.startswith(self.media_prefix)]

    def forward(self, request):
        url = urlsplit(request.url)
        authorization = request.headers.get("Authorization")
        self.requests.append(ForwardedRequest(url.path, dict(parse_qsl(url.query)), authorization))

        if url.path.startswith(self.media_prefix):
            name = unquote(url.path[len(self.media_prefix) :])
            if not default_storage.exists(name):
                return 404, {}, b""
            with default_storage.open(name, "rb") as file:
                return 200, {}, file.read()

        headers = {"HTTP_AUTHORIZATION": authorization} if authorization else {}
        response = self.client.get(f"{url.path}?{url.query}", secure=True, **headers)
        body = b"".join(response.streaming_content) if response.streaming else response.content
        return response.status_code, {"Content-Type": response.get("Content-Type", "")}, body


@override_settings(DNS_DOMAIN=DNS_DOMAIN)
class ExportMobileAppSetupEndToEndTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account")
        source = m.DataSource.objects.create(name="Source", organization=cls.account.organization)
        version = m.SourceVersion.objects.create(data_source=source, number=1)
        source.default_version = version
        source.save()
        cls.account.default_version = version
        cls.account.save()

        cls.project = m.Project.objects.create(
            name="Project", app_id="project.app", account=cls.account, needs_authentication=True
        )
        # Another project of the account, that the user also has access to: its forms must not be exported.
        cls.other_project = m.Project.objects.create(
            name="Other project", app_id="other.project.app", account=cls.account
        )
        source.projects.add(cls.project)
        cls.project.feature_flags.add(
            *m.FeatureFlag.objects.filter(
                code__in=[
                    m.FeatureFlag.REQUIRE_AUTHENTICATION,
                    m.FeatureFlag.ENTITY,
                    m.FeatureFlag.REPORTS,
                    m.FeatureFlag.MOBILE_ORG_UNIT_REGISTRY,
                ]
            )
        )
        cls.user = cls.create_user_with_profile(
            username="user",
            account=cls.account,
            permissions=[
                CORE_FORMS_PERMISSION,
                CORE_REPORTS_PERMISSION,
                CORE_ENTITIES_PERMISSION,
                CORE_STORAGE_PERMISSION,
            ],
        )

        # Pyramid: a country with its districts.
        country_type = cls.create_org_unit_type("Country", projects=[cls.project])
        district_type = cls.create_org_unit_type("District", projects=[cls.project])
        country_type.sub_unit_types.add(district_type)
        cls.country = m.OrgUnit.objects.create(
            name="Country", org_unit_type=country_type, version=version, validation_status=m.OrgUnit.VALIDATION_VALID
        )
        cls.districts = [
            m.OrgUnit.objects.create(
                name=f"District {i}",
                parent=cls.country,
                org_unit_type=district_type,
                version=version,
                validation_status=m.OrgUnit.VALIDATION_VALID,
            )
            for i in range(DISTRICT_COUNT)
        ]

        # Org unit changes: a configuration, and a change requested by the user.
        cls.change_request_config = m.OrgUnitChangeRequestConfiguration.objects.create(
            org_unit_type=district_type,
            project=cls.project,
            type=m.OrgUnitChangeRequestConfiguration.Type.EDITION,
            created_by=cls.user,
            editable_fields=["name"],
        )
        cls.change_request = m.OrgUnitChangeRequest.objects.create(
            org_unit=cls.districts[0], created_by=cls.user, new_name="Renamed district"
        )

        # Forms: one with a version and two attachments, one with an attachment, and one in the other project.
        cls.form = m.Form.objects.create(name="Form", form_id="form")
        cls.form.org_unit_types.add(district_type)
        cls.project.forms.add(cls.form)
        cls.form_version = m.FormVersion.objects.create(
            form=cls.form, version_id="1", file=ContentFile(b"<form/>", name="form.xml")
        )
        cls.attachments = [
            cls.form.attachments.create(name="image", file=ContentFile(b"png", name="image.png"), md5="md5-png"),
            # The accent checks that URL-encoded storage paths are decoded, in the zip and in the manifest.
            cls.form.attachments.create(name="choices", file=ContentFile(b"csv", name="choices é.csv"), md5="md5-csv"),
        ]
        cls.other_form = m.Form.objects.create(name="Other form", form_id="other_form")
        cls.project.forms.add(cls.other_form)
        cls.other_form_attachment = cls.other_form.attachments.create(
            name="logo", file=ContentFile(b"svg", name="logo.svg"), md5="md5-svg"
        )
        cls.other_project_form = m.Form.objects.create(name="Other project form", form_id="other_project_form")
        cls.other_project.forms.add(cls.other_project_form)
        cls.other_project_form.attachments.create(
            name="other", file=ContentFile(b"other", name="other.png"), md5="md5-other"
        )

        # A report.
        report_version = m.ReportVersion.objects.create(
            name="Report v1", file=ContentFile(b"zip", name="report.zip"), status="published"
        )
        cls.report = m.Report.objects.create(name="Report", published_version=report_version, project=cls.project)

        # Entities, live and deleted.
        cls.entity_type = m.EntityType.objects.create(name="Type", reference_form=cls.form, account=cls.account)
        cls.entities = [cls.create_entity(f"Entity {i}") for i in range(ENTITY_COUNT)]
        cls.deleted_entities = [cls.create_entity(f"Deleted entity {i}") for i in range(DELETED_ENTITY_COUNT)]
        for entity in cls.deleted_entities:
            entity.delete()

    @classmethod
    def create_entity(cls, name):
        instance = cls.create_form_instance(
            project=cls.project, form=cls.form, org_unit=cls.districts[0], uuid=uuid.uuid4()
        )
        entity = m.Entity.objects.create(
            name=name, entity_type=cls.entity_type, attributes=instance, account=cls.account
        )
        instance.entity = entity
        instance.save()
        return entity

    @classmethod
    def setUpClass(cls):
        """Runs the export once for the whole class.

        The tests only read its results: the forwarded requests (`cls.server`) and the decrypted zip (`cls.archive`).
        """
        super().setUpClass()
        cls.task = m.Task.objects.create(name="export_mobile_app_setup", launcher=cls.user, account=cls.account)
        api_calls = tuple(
            dataclasses.replace(call, page_size=PAGE_SIZE) if call.pagination else call for call in API_CALLS
        )
        with ForwardToDjango() as server, mock.patch.object(export_task, "API_CALLS", api_calls):
            export_mobile_app_setup_for_user(
                user_id=cls.user.id,
                project_id=cls.project.id,
                password=PASSWORD,
                task=cls.task,
                _immediate=True,
            )
        cls.server = server
        cls.task.refresh_from_db()
        if cls.task.status != m.SUCCESS:
            raise AssertionError(f"The export failed: {cls.task.result}")
        with default_storage.open(cls.task.result_file.file, "rb") as encrypted:
            cls.archive = zipfile.ZipFile(io.BytesIO(PasswordCipher.decrypt(encrypted.read(), PASSWORD)))

    def read_pages(self, name, page_count):
        return [json.loads(self.archive.read(f"{name}-{number}.json")) for number in range(1, page_count + 1)]

    def test_zip_contents(self):
        form_dir = f"formattachments/{self.form.id}"
        other_form_dir = f"formattachments/{self.other_form.id}"
        self.assertCountEqual(
            self.archive.namelist(),
            [
                "app.json",
                "orgunittypes.json",
                "groups.json",
                "groupsets.json",
                "forms.json",
                "formversions.json",
                f"forms/{os.path.basename(self.form_version.file.name)}",
                "formattachments.json",
                f"{form_dir}/manifest.xml",
                *[f"{form_dir}/{os.path.basename(attachment.file.name)}" for attachment in self.attachments],
                f"{other_form_dir}/manifest.xml",
                f"{other_form_dir}/{os.path.basename(self.other_form_attachment.file.name)}",
                "orgunitchangerequestconfigs-1.json",
                "orgunitchanges-1.json",
                "storage-passwords.json",
                "storage-blacklisted.json",
                "entitytypes-1.json",
                "reports.json",
                f"reports/{os.path.basename(self.report.published_version.file.name)}",
                "workflows.json",
                *[f"orgunits-{number}.json" for number in range(1, ORG_UNIT_PAGE_COUNT + 1)],
                *[f"entities-{number}.json" for number in range(1, ENTITY_PAGE_COUNT + 1)],
                *[f"deletedentities-{number}.json" for number in range(1, DELETED_ENTITY_PAGE_COUNT + 1)],
            ],
        )

    def test_org_units_are_complete(self):
        pages = self.read_pages("orgunits", ORG_UNIT_PAGE_COUNT)

        org_unit_ids = [org_unit["id"] for page in pages for org_unit in page["orgUnits"]]
        expected_ids = [self.country.id, *[district.id for district in self.districts]]
        self.assertCountEqual(org_unit_ids, expected_ids)

    def test_org_unit_changes(self):
        [configs_page] = self.read_pages("orgunitchangerequestconfigs", 1)
        [changes_page] = self.read_pages("orgunitchanges", 1)

        # The configurations have no id in the mobile API: they are identified by their type and org unit type.
        configs = [(config["type"], config["org_unit_type_id"]) for config in configs_page["results"]]
        change_ids = [change["id"] for change in changes_page["results"]]
        expected_config = (self.change_request_config.type, self.change_request_config.org_unit_type_id)
        self.assertEqual(configs, [expected_config])
        self.assertEqual(change_ids, [self.change_request.id])

    def test_entities_use_cursor_pagination(self):
        # Live entities are identified by their UUID in `id`, deleted ones have a separate `uuid` field.
        for name, page_count, entities, uuid_field in [
            ("entities", ENTITY_PAGE_COUNT, self.entities, "id"),
            ("deletedentities", DELETED_ENTITY_PAGE_COUNT, self.deleted_entities, "uuid"),
        ]:
            with self.subTest(name=name):
                pages = self.read_pages(name, page_count)

                entity_ids = [entity[uuid_field] for page in pages for entity in page["results"]]
                self.assertCountEqual(entity_ids, [str(entity.uuid) for entity in entities])
                # The totals of the first page are copied to the next pages.
                totals = [(page["count"], page["pages"]) for page in pages]
                self.assertEqual(totals, [(len(entities), page_count)] * page_count)
                # The cursor of each page is kept, the last page has none.
                has_next_cursor = [page["next_cursor"] is not None for page in pages]
                self.assertEqual(has_next_cursor, [True] * (page_count - 1) + [False])

    def test_entities_requests_send_the_previous_cursor(self):
        pages = self.read_pages("entities", ENTITY_PAGE_COUNT)
        params = self.server.requests_to("/api/mobile/entities/")

        sent_pages = [request.params["page"] for request in params]
        sent_cursors = [request.params.get("cursor") for request in params]
        expected_cursors = [None] + [page["next_cursor"] for page in pages[:-1]]
        self.assertEqual(sent_pages, [str(number) for number in range(1, ENTITY_PAGE_COUNT + 1)])
        self.assertEqual(sent_cursors, expected_cursors)

    def test_files_match_the_urls_in_the_responses(self):
        [form_version] = json.loads(self.archive.read("formversions.json"))["form_versions"]
        [report] = json.loads(self.archive.read("reports.json"))

        self.assertEqual(self.archive.read(form_version["file"]), b"<form/>")
        self.assertEqual(self.archive.read(report["url"]), b"zip")

    def test_manifests_point_to_their_own_attachments(self):
        for form, contents, hashes in [
            (self.form, [b"png", b"csv"], ["md5:md5-png", "md5:md5-csv"]),
            (self.other_form, [b"svg"], ["md5:md5-svg"]),
        ]:
            with self.subTest(form=form.name):
                manifest = self.archive.read(f"formattachments/{form.id}/manifest.xml").decode()

                download_urls = re.findall(r"<downloadUrl>(.*?)</downloadUrl>", manifest)
                manifest_hashes = re.findall(r"<hash>(.*?)</hash>", manifest)
                self.assertCountEqual([self.archive.read(url) for url in download_urls], contents)
                self.assertCountEqual(manifest_hashes, hashes)
                # One manifest request per form, even with several attachments.
                self.assertEqual(len(self.server.requests_to(f"/api/forms/{form.id}/manifest/")), 1)

    def test_forms_of_other_projects_are_not_exported(self):
        attachments = json.loads(self.archive.read("formattachments.json"))["results"]

        form_ids = {attachment["form_id"] for attachment in attachments}
        self.assertEqual(form_ids, {self.form.id, self.other_form.id})
        self.assertEqual(self.server.requests_to(f"/api/forms/{self.other_project_form.id}/manifest/"), [])

    def test_authorization_is_only_sent_to_the_api(self):
        storage_requests = self.server.storage_requests()
        api_requests = [
            request
            for request in self.server.requests
            if request not in storage_requests and request.path != "/api/apps/current/"
        ]

        self.assertTrue(storage_requests)
        self.assertEqual({request.authorization for request in storage_requests}, {None})
        self.assertTrue(all(request.authorization.startswith("Bearer ") for request in api_requests))
