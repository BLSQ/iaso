import datetime
import typing

from unittest import mock
from unittest.mock import MagicMock, patch

import time_machine

from django.conf import settings
from django.core.files import File
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import connection, reset_queries
from django.http import HttpResponse
from django.test import RequestFactory, override_settings
from django.utils.timezone import now
from rest_framework import status

from iaso import models as m
from iaso.api.form_attachments import (
    ATTACHMENT_FILE_TYPE_EXTENSIONS,
    FormAttachmentsCountsSerializer,
    FormAttachmentSerializer,
)
from iaso.api.query_params import APP_ID
from iaso.enketo.enketo_url import generate_signed_url
from iaso.models.forms import form_attachment_upload_to
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION
from iaso.test import APITestCase, MockClamavScanResults, SwaggerTestCaseMixin
from iaso.tests.utils.query_profiler import QueryProfiler
from iaso.utils.virus_scan.model import VirusScanStatus


BASE_URL = "/api/formattachments/"
MANIFEST_MOBILE_URL = "/api/forms/{form_id}/manifest/"
MANIFEST_ENKETO_URL = "/api/forms/{form_id}/manifest_enketo/"
SAFE_FILE_PATH = "iaso/tests/fixtures/clamav/safe.jpg"

# A pk that can't collide with any real row, regardless of how far the id sequence has advanced
# elsewhere in the suite - unlike a small hardcoded id (e.g. 100), which a large enough test run
# can legitimately reach.
MISSING_FORM_PK = 999_999_999
EICAR_FILE_PATH = "iaso/tests/fixtures/clamav/eicar.txt"


enketo_test_settings = {
    "ENKETO_API_TOKEN": "ENKETO_API_TOKEN_TEST",
    "ENKETO_URL": "https://enketo_url.host.test",
    "ENKETO_API_SURVEY_PATH": "/api_v2/survey",
    "ENKETO_API_INSTANCE_PATH": "/api_v2/instance",
    "ENKETO_SIGNING_SECRET": "supersecret",
}


@override_settings(ENKETO=enketo_test_settings)
class FormAttachmentsAPITestCase(SwaggerTestCaseMixin, APITestCase):
    project_1: m.Project
    DT = datetime.datetime(2024, 10, 9, 16, 45, 27, tzinfo=datetime.timezone.utc)
    PATH_TO_FIXTURES = "iaso/tests/fixtures/form_attachments/"
    maxDiff = None

    @classmethod
    def setUpTestData(cls):
        time = cls.now = now()

        star_wars = m.Account.objects.create(name="Star Wars")
        cls.yoda = cls.create_user_with_profile(username="yoda", account=star_wars, permissions=[CORE_FORMS_PERMISSION])

        jedi_council = cls.jedi_council = m.OrgUnitType.objects.create(name="Jedi Council", short_name="Cnc")
        jedi_academy = cls.jedi_academy = m.OrgUnitType.objects.create(name="Jedi Academy", short_name="Aca")

        project_1 = cls.project_1 = m.Project.objects.create(
            name="Hydroponic gardens", app_id="stars.empire.agriculture.hydroponics", account=star_wars
        )

        form_1 = cls.form_1 = m.Form.objects.create(name="Hydroponics study", created_at=time)
        form_2 = cls.form_2 = m.Form.objects.create(name="Hydroponic public survey", created_at=time)

        file_mock_1 = mock.MagicMock(spec=File)
        file_mock_1.name = "document1"
        cls.attachment1 = form_2.attachments.create(
            name="first attachment",
            file=file_mock_1,
            md5="test1",
        )
        file_mock_2 = mock.MagicMock(spec=File)
        file_mock_2.name = "document2"
        cls.attachment2 = form_2.attachments.create(
            name="second attachment",
            file=file_mock_2,
            md5="test2",
        )
        form_2.save()

        project_1.unit_types.add(jedi_council)
        project_1.unit_types.add(jedi_academy)
        project_1.forms.add(form_1)
        project_1.forms.add(form_2)
        project_1.save()

    def test_forms_list_without_auth(self):
        f"""GET {BASE_URL} without auth: 0 result"""

        response = self.client.get(BASE_URL)
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertValidAttachmentListData(response.json(), 0)

    def test_attachment_list_wrong_id(self):
        f"""GET {BASE_URL} with wrong id: 404"""

        response = self.client.get(BASE_URL, headers={"Content-Type": "application/json"}, data={"form_id": -1})
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_attachment_list_wrong_app_id(self):
        f"""GET {BASE_URL} with wrong app id: 404"""

        response = self.client.get(BASE_URL, headers={"Content-Type": "application/json"}, data={"app_id": "wrong"})
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_attachment_list_ok_empty_list(self):
        f"""GET {BASE_URL} empty list: we expect no results"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            BASE_URL, headers={"Content-Type": "application/json"}, data={"form_id": self.form_1.id}
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidAttachmentListData(response.json(), 0)

    def test_attachment_list_ok_not_empty_list(self):
        f"""GET {BASE_URL} not empty list: we expect 2 results"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            BASE_URL, headers={"Content-Type": "application/json"}, data={"form_id": self.form_2.id}
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidAttachmentListData(response.json(), 2)

    def test_attachment_list_filtered_by_app_id(self):
        """Check that ?app_id=<app_id> returns only the attachments of the project's forms"""
        other_project = m.Project.objects.create(
            name="Other project", app_id="stars.empire.other", account=self.project_1.account
        )
        other_form = m.Form.objects.create(name="Other form")
        other_project.forms.add(other_form)
        other_form.attachments.create(name="other attachment", file=ContentFile(b"other", name="other.txt"), md5="3")
        self.client.force_authenticate(self.yoda)

        project_response = self.client.get(BASE_URL, data={"app_id": self.project_1.app_id})
        other_project_response = self.client.get(BASE_URL, data={"app_id": other_project.app_id})
        account_response = self.client.get(BASE_URL)

        project_json = self.assertJSONResponse(project_response, status.HTTP_200_OK)
        other_project_json = self.assertJSONResponse(other_project_response, status.HTTP_200_OK)
        account_json = self.assertJSONResponse(account_response, status.HTTP_200_OK)
        self.assertEqual({a["form_id"] for a in project_json["results"]}, {self.form_2.id})
        self.assertEqual({a["form_id"] for a in other_project_json["results"]}, {other_form.id})
        # Without app_id: the attachments of all the forms of the account
        self.assertEqual({a["form_id"] for a in account_json["results"]}, {self.form_2.id, other_form.id})

    def test_form_attachments_retrieve(self):
        f"""GET {BASE_URL}<form_attachment_id>: allowed"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"{BASE_URL}{self.attachment1.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        form_version_data = response.json()
        self.assertValidAttachmentData(form_version_data)

    def test_form_attachments_delete_unauthenticated(self):
        f"""DELETE {BASE_URL}<form_attachment_id>: is not allowed"""

        response = self.client.delete(f"{BASE_URL}{self.attachment1.id}/")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_form_attachments_delete(self):
        f"""DELETE {BASE_URL}<form_attachment_id>: allowed"""

        self.client.force_authenticate(self.yoda)
        response = self.client.delete(f"{BASE_URL}{self.attachment1.id}/")
        self.assertJSONResponse(response, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            m.FormAttachment.objects.filter(id=self.attachment1.id).exists(), "The attachment is still in the database"
        )
        self.assertTrue(
            m.FormAttachment.objects.filter(id=self.attachment2.id).exists(), "Another attachment was deleted"
        )

    def test_form_attachments_create_unauthenticated(self):
        f"""POST {BASE_URL}: is not allowed"""

        with open("iaso/static/images/logo.png", "rb") as file:
            response = self.client.post(
                BASE_URL,
                data={"form_id": self.form_1.id, "file": file},
                format="multipart",
                headers={"accept": "application/json"},
            )
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_form_attachments_create_without_scanning_file(self):
        f"""POST {BASE_URL}: allowed"""

        self.client.force_authenticate(self.yoda)
        with open("iaso/static/images/logo.png", "rb") as file:
            response = self.client.post(
                BASE_URL,
                data={"form_id": self.form_1.id, "file": file},
                format="multipart",
                headers={"accept": "application/json"},
            )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        form_attachment_data = response.json()
        self.assertValidAttachmentData(form_attachment_data)
        self.assertEqual("logo.png", form_attachment_data["name"])
        self.assertEqual("36e9383ddb4944fee0f791eedbab13db", form_attachment_data["md5"])
        form_attachment = self.form_1.attachments.first()
        self.assertEqual(f"http://testserver{form_attachment.file.url}", form_attachment_data["file"])
        self.assertEqual(VirusScanStatus.PENDING, form_attachment_data["scan_result"])
        self.assertIsNone(form_attachment_data["scan_timestamp"])
        expected_file_name = form_attachment_upload_to(form_attachment, "logo.png")
        self.assertEqual(form_attachment.file.name, expected_file_name)

    @time_machine.travel(DT, tick=False)
    @override_settings(CLAMAV_ACTIVE=True)
    @patch("clamav_client.get_scanner")
    def test_form_attachments_create_with_scanning_virus_free_file(self, mock_get_scanner):
        f"""POST {BASE_URL}: allowed"""

        # Mocking ClamAV scanner
        mock_scanner = MagicMock()
        mock_scanner.scan.return_value = MockClamavScanResults(
            state="OK",
            details=None,
            passed=True,
        )
        mock_get_scanner.return_value = mock_scanner

        self.client.force_authenticate(self.yoda)
        with open(SAFE_FILE_PATH, "rb") as safe_file:
            response = self.client.post(
                BASE_URL,
                data={"form_id": self.form_1.id, "file": safe_file},
                format="multipart",
                headers={"accept": "application/json"},
            )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(1, mock_scanner.scan.call_count)
        form_attachment_data = response.json()
        self.assertValidAttachmentData(form_attachment_data)
        self.assertEqual("safe.jpg", form_attachment_data["name"])
        self.assertEqual(f"http://testserver{self.form_1.attachments.first().file.url}", form_attachment_data["file"])
        self.assertEqual(VirusScanStatus.CLEAN, form_attachment_data["scan_result"])
        self.assertEqual(self.DT.timestamp(), form_attachment_data["scan_timestamp"])

    @time_machine.travel(DT, tick=False)
    @override_settings(CLAMAV_ACTIVE=True)
    @patch("clamav_client.get_scanner")
    def test_form_attachments_create_with_scanning_virus_file(self, mock_get_scanner):
        f"""POST {BASE_URL}: allowed"""

        # Mocking ClamAV scanner
        mock_scanner = MagicMock()
        mock_scanner.scan.return_value = MockClamavScanResults(
            state="FOUND",
            details="Eicar-Signature",
            passed=False,
        )
        mock_get_scanner.return_value = mock_scanner

        self.client.force_authenticate(self.yoda)
        with open(EICAR_FILE_PATH, "rb") as safe_file:
            response = self.client.post(
                BASE_URL,
                data={"form_id": self.form_1.id, "file": safe_file},
                format="multipart",
                headers={"accept": "application/json"},
            )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        form_attachment_data = response.json()
        self.assertValidAttachmentData(form_attachment_data)
        self.assertEqual(1, mock_scanner.scan.call_count)
        self.assertEqual(VirusScanStatus.INFECTED, form_attachment_data["scan_result"])
        self.assertEqual(self.DT.timestamp(), form_attachment_data["scan_timestamp"])

    def test_form_attachments_update(self):
        f"""POST {BASE_URL}: allowed to update"""

        file = mock.MagicMock(spec=File)
        file.name = "logo.png"
        attachment = self.form_1.attachments.create(
            name="logo.png",
            file=file,
            md5="test1",
        )
        self.form_1.save()
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"{BASE_URL}{attachment.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        form_attachment_data = response.json()
        self.assertEqual("logo.png", form_attachment_data["name"])
        self.assertEqual(f"http://testserver{attachment.file.url}", form_attachment_data["file"])
        self.assertEqual("test1", form_attachment_data["md5"])

        with open("iaso/static/images/logo.png", "rb") as file:
            response = self.client.post(
                BASE_URL,
                data={"form_id": self.form_1.id, "file": file},
                format="multipart",
                headers={"accept": "application/json"},
            )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        form_attachment_data = response.json()
        self.assertValidAttachmentData(form_attachment_data)
        self.assertEqual("logo.png", form_attachment_data["name"])
        self.assertEqual("36e9383ddb4944fee0f791eedbab13db", form_attachment_data["md5"])
        self.assertEqual(f"http://testserver{self.form_1.attachments.first().file.url}", form_attachment_data["file"])
        response = self.client.delete(f"{BASE_URL}{form_attachment_data['id']}/")
        self.assertJSONResponse(response, status.HTTP_204_NO_CONTENT)

    def assertValidAttachmentListData(self, list_data: typing.Mapping, expected_length: int, paginated: bool = False):
        self.assertValidListData(
            list_data=list_data, expected_length=expected_length, results_key="results", paginated=paginated
        )

        for form_data in list_data["results"]:
            self.assertValidAttachmentData(form_data)

    def assertValidAttachmentData(self, form_data: typing.Mapping):
        self.assertHasField(form_data, "id", int)
        self.assertHasField(form_data, "name", str)
        self.assertHasField(form_data, "file", str)
        self.assertHasField(form_data, "md5", str)
        self.assertHasField(form_data, "form_id", int)
        self.assertHasField(form_data, "created_at", float)
        self.assertHasField(form_data, "updated_at", float)
        self.assertHasField(form_data, "scan_result", str)
        self.assertHasField(form_data, "scan_timestamp", float, optional=True)
        self.assertHasField(form_data, "file_size", int, optional=True)

    def _upload_logo(self, user):
        self.client.force_authenticate(user)
        with open("iaso/static/images/logo.png", "rb") as file:
            response = self.client.post(
                BASE_URL,
                data={"form_id": self.form_1.id, "file": file},
                format="multipart",
                headers={"accept": "application/json"},
            )
        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        file_name = m.FormAttachment.objects.get(id=data["id"]).file.name
        self.addCleanup(default_storage.delete, file_name)
        return data

    def test_form_attachments_create_returns_file_size(self):
        data = self._upload_logo(self.yoda)

        attachment = m.FormAttachment.objects.get(id=data["id"])
        self.assertEqual(attachment.file.size, data["file_size"])
        self.assertGreater(data["file_size"], 0)

    def test_attachment_list_order_by_name(self):
        self.client.force_authenticate(self.yoda)
        params = {"form_id": self.form_2.id}

        response = self.client.get(BASE_URL, data={**params, "order": "name"})
        names = [a["name"] for a in self.assertJSONResponse(response, status.HTTP_200_OK)["results"]]
        self.assertEqual(["first attachment", "second attachment"], names)

        response = self.client.get(BASE_URL, data={**params, "order": "-name"})
        names = [a["name"] for a in self.assertJSONResponse(response, status.HTTP_200_OK)["results"]]
        self.assertEqual(["second attachment", "first attachment"], names)

    def test_attachment_list_order_by_several_fields(self):
        self._create_form_1_attachments("b.png", "a.png", "c.png")
        self.form_1.attachments.filter(name="c.png").update(md5="y")

        for order, names in {
            "md5,name": ["a.png", "b.png", "c.png"],
            "md5,-name": ["b.png", "a.png", "c.png"],
            "-md5,name": ["c.png", "a.png", "b.png"],
        }.items():
            with self.subTest(order=order):
                results = self.assertJSONResponse(self._list_form_1(order=order), status.HTTP_200_OK)["results"]
                self.assertEqual(names, [a["name"] for a in results])

    def test_attachment_list_default_order_is_the_least_recently_updated_first(self):
        self._create_form_1_attachments("a.png", "b.png", "c.png")
        for day, name in enumerate(["b.png", "c.png", "a.png"], start=1):
            updated_at = datetime.datetime(2026, 10, day, tzinfo=datetime.timezone.utc)
            self.form_1.attachments.filter(name=name).update(updated_at=updated_at)

        results = self.assertJSONResponse(self._list_form_1(order=""), status.HTTP_200_OK)["results"]
        self.assertEqual(["b.png", "c.png", "a.png"], [a["name"] for a in results])

    def test_attachment_list_order_by_unknown_field(self):
        self.client.force_authenticate(self.yoda)
        for order in ["unknown", "name,-unknown", "form__projects__account__name", "file_scan_status"]:
            with self.subTest(order=order):
                response = self.client.get(BASE_URL, data={"form_id": self.form_2.id, "order": order})
                self.assertHasError(self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), "order")

    def _list_form_2_attachment_names(self, **params):
        self.client.force_authenticate(self.yoda)
        response = self.client.get(BASE_URL, data={"form_id": self.form_2.id, "order": "name", **params})
        return [a["name"] for a in self.assertJSONResponse(response, status.HTTP_200_OK)["results"]]

    def test_attachment_list_filtered_by_created_in(self):
        day = datetime.datetime(2026, 10, 14, 7, 18, tzinfo=datetime.timezone.utc)
        other_day = day - datetime.timedelta(days=3)
        m.FormAttachment.objects.filter(id=self.attachment1.id).update(created_at=day, updated_at=day)
        m.FormAttachment.objects.filter(id=self.attachment2.id).update(created_at=other_day, updated_at=day)

        self.assertEqual(
            ["first attachment", "second attachment"], self._list_form_2_attachment_names(created_in="2026-10-14")
        )
        self.assertEqual(["second attachment"], self._list_form_2_attachment_names(created_in="2026-10-11"))
        self.assertEqual([], self._list_form_2_attachment_names(created_in="2026-10-12"))

    def test_attachment_list_filtered_by_search(self):
        self.assertEqual(["second attachment"], self._list_form_2_attachment_names(search="SECOND"))
        self.assertEqual(["first attachment", "second attachment"], self._list_form_2_attachment_names(search="attach"))
        self.assertEqual([], self._list_form_2_attachment_names(search="logo"))

    def test_attachment_list_filtered_by_search_and_created_in(self):
        day = datetime.datetime(2026, 10, 14, 7, 18, tzinfo=datetime.timezone.utc)
        m.FormAttachment.objects.filter(id=self.attachment1.id).update(created_at=day, updated_at=day)

        self.assertEqual(
            ["first attachment"], self._list_form_2_attachment_names(search="first", created_in="2026-10-14")
        )
        self.assertEqual([], self._list_form_2_attachment_names(search="second", created_in="2026-10-14"))

    def test_attachment_list_filtered_by_invalid_created_in(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.get(BASE_URL, data={"form_id": self.form_2.id, "created_in": "14-10-2026"})
        self.assertHasError(
            self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), "created_in", "Enter a valid date."
        )

    def _create_form_1_attachments(self, *names):
        for name in names:
            self.form_1.attachments.create(name=name, file=ContentFile(b"x", name=name), md5="x")

    def _list_form_1(self, **params):
        self.client.force_authenticate(self.yoda)
        return self.client.get(BASE_URL, data={"form_id": self.form_1.id, "order": "name", **params})

    def _form_1_counts(self, **params):
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"{BASE_URL}counts/", data={"form_id": self.form_1.id, **params})
        return self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_attachment_list_filtered_by_file_type(self):
        self._create_form_1_attachments("chart.PNG", "photo.jpeg", "report.pdf", "jingle.mp3", "clip.mov", "data.xml")

        expected = {
            "image": ["chart.PNG", "photo.jpeg"],
            "document": ["report.pdf"],
            "audio": ["jingle.mp3"],
            "video": ["clip.mov"],
        }
        for file_type, names in expected.items():
            response = self._list_form_1(file_type=file_type)
            results = self.assertJSONResponse(response, status.HTTP_200_OK)["results"]
            self.assertEqual(names, [a["name"] for a in results], file_type)

    def test_attachment_file_type_needs_the_dot_of_the_extension(self):
        self._create_form_1_attachments("report.pdf", "notapdf")

        results = self.assertJSONResponse(self._list_form_1(file_type="document"), status.HTTP_200_OK)["results"]
        self.assertEqual(["report.pdf"], [a["name"] for a in results])
        self.assertEqual(
            {"all": 2, "image": 0, "document": 1, "audio": 0, "video": 0},
            self._form_1_counts(),
        )

    def test_attachment_list_filtered_by_several_file_types(self):
        self._create_form_1_attachments("chart.PNG", "report.pdf", "jingle.mp3", "clip.mov", "data.xml")

        for file_type, names in {
            "image,video": ["chart.PNG", "clip.mov"],
            "image,": ["chart.PNG"],
            "": ["chart.PNG", "clip.mov", "data.xml", "jingle.mp3", "report.pdf"],
        }.items():
            with self.subTest(file_type=file_type):
                response = self._list_form_1(file_type=file_type)
                results = self.assertJSONResponse(response, status.HTTP_200_OK)["results"]
                self.assertEqual(names, [a["name"] for a in results])

    def test_invalid_params_are_rejected_by_the_list_and_the_counts(self):
        self.client.force_authenticate(self.yoda)
        invalid_choice = "Select a valid choice. spreadsheet is not one of the available choices."
        for url in [BASE_URL, f"{BASE_URL}counts/"]:
            for name, value, message in [
                ("file_type", "spreadsheet", invalid_choice),
                ("file_type", "image,spreadsheet", invalid_choice),
                ("form_id", "abc", "Enter a number."),
            ]:
                with self.subTest(url=url, name=name, value=value):
                    response = self.client.get(url, data={name: value})
                    self.assertHasError(self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), name, message)

    def test_params_are_documented_in_the_openapi_schema(self):
        self.client.force_authenticate(self.yoda)
        paths = self.get_openapi_schema()["paths"]
        list_params = {p["name"]: p for p in paths[BASE_URL]["get"]["parameters"]}
        counts_params = {p["name"]: p for p in paths[f"{BASE_URL}counts/"]["get"]["parameters"]}

        filters = {"form_id", "search", "created_in", "file_type"}
        self.assertEqual(set(), (filters | {"app_id", "order"}) - set(list_params), "missing in the list")
        self.assertEqual(set(), filters - set(counts_params), "missing in the counts")
        self.assertEqual(set(), {"app_id", "order"} & set(counts_params), "only for the list")
        for params in [list_params, counts_params]:
            file_type = params["file_type"]
            self.assertCountEqual(ATTACHMENT_FILE_TYPE_EXTENSIONS, file_type["schema"]["items"]["enum"])
            self.assertFalse(file_type["explode"], "the values are separated by commas, in only one parameter")

    def test_attachment_counts(self):
        self._create_form_1_attachments("chart.png", "photo.jpg", "report.pdf", "jingle.mp3", "clip.mp4", "data.xml")

        self.assertEqual(
            {"all": 6, "image": 2, "document": 1, "audio": 1, "video": 1},
            self._form_1_counts(),
        )

    def test_attachment_counts_apply_the_other_filters(self):
        self._create_form_1_attachments("chart.png", "photo.jpg", "report.pdf")
        day = datetime.datetime(2026, 10, 14, 7, 18, tzinfo=datetime.timezone.utc)
        self.form_1.attachments.filter(name="chart.png").update(created_at=day, updated_at=day)

        self.assertEqual(
            {"all": 2, "image": 1, "document": 1, "audio": 0, "video": 0},
            self._form_1_counts(search="r", file_type="video"),
        )
        self.assertEqual(
            {"all": 1, "image": 1, "document": 0, "audio": 0, "video": 0},
            self._form_1_counts(created_in="2026-10-14"),
        )

    def test_attachment_counts_are_not_duplicated_by_projects(self):
        other_project = m.Project.objects.create(
            name="Other project", app_id="stars.empire.other", account=self.project_1.account
        )
        other_project.forms.add(self.form_1)
        self._create_form_1_attachments("chart.png", "report.pdf")

        self.assertEqual(
            {"all": 2, "image": 1, "document": 1, "audio": 0, "video": 0},
            self._form_1_counts(),
        )
        self.assertEqual(1, len(self.assertJSONResponse(self._list_form_1(file_type="image"), 200)["results"]))

    def test_attachment_list_query_count(self):
        self._create_form_1_attachments("a.png", "b.png", "c.png", "d.png", "e.png")
        self.client.force_authenticate(self.yoda)

        with QueryProfiler() as profiler:
            response = self.client.get(BASE_URL, data={"form_id": self.form_1.id, "limit": 20, "page": 1})

        self.assertEqual(5, len(self.assertJSONResponse(response, status.HTTP_200_OK)["results"]))
        with profiler.report_on_failure():
            # 3 queries: the form exists, the count and the page (both with the accessible forms as a subquery)
            profiler.assertLessEqualQueryCount({"iaso_form": 3, "iaso_formattachment": 2, "iaso_project": 2})

    def test_attachment_counts_query_count(self):
        self._create_form_1_attachments("chart.png", "photo.jpg", "report.pdf", "jingle.mp3")
        self.client.force_authenticate(self.yoda)
        with self.assertNumQueries(2):
            self.client.get(f"{BASE_URL}counts/", data={"form_id": self.form_1.id})

    def test_attachment_counts_serializer_lists_every_file_type(self):
        """The counts schema must follow ATTACHMENT_FILE_TYPE_EXTENSIONS when a file type is added."""
        self.assertEqual(
            set(FormAttachmentsCountsSerializer().fields),
            {"all", *ATTACHMENT_FILE_TYPE_EXTENSIONS},
        )

    def test_manifest_without_auth(self):
        f"""GET {BASE_URL} without auth: 0 result"""
        response = self.client.get(MANIFEST_MOBILE_URL.format(form_id=self.form_2.id))

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_manifest_form_not_found(self):
        f"""GET {MANIFEST_MOBILE_URL} with wrong id: 404"""
        self.client.force_authenticate(self.yoda)
        response = self.client.get(MANIFEST_MOBILE_URL.format(form_id=MISSING_FORM_PK))
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_manifest_form_found_but_empty_attachments(self):
        f"""GET {MANIFEST_MOBILE_URL} with no attachments: 200"""
        self.client.force_authenticate(self.yoda)
        response = self.client.get(MANIFEST_MOBILE_URL.format(form_id=self.form_1.id))
        content = self.assertXMLResponse(response, 200)
        # be careful when you edit the xml file, because any difference in spacing will break the test!
        with open("iaso/tests/fixtures/form_attachments/manifest_empty.xml", "rb") as f:
            expected_content = f.read()
        self.assertEqual(
            expected_content,
            content,
        )

    def test_manifest_form_found_with_attachments(self):
        f"""GET {MANIFEST_MOBILE_URL} with attachments: 200"""
        self.client.force_authenticate(self.yoda)
        response = self.client.get(MANIFEST_MOBILE_URL.format(form_id=self.form_2.id))
        content = self.assertXMLResponse(response, 200)
        content_str = content.decode("utf-8")

        # Prepare values for each variable in the Jinja template
        context = {
            "attachment_1_hash": self.attachment1.md5,
            "attachment_2_hash": self.attachment2.md5,
            "attachment_1_name": self.attachment1.name,
            "attachment_2_name": self.attachment2.name,
            "attachment_1_url": self.attachment1.file.url,
            "attachment_2_url": self.attachment2.file.url,
        }
        # be careful when you edit the xml file, because any difference in spacing will break the test!
        expected_xml = self.load_fixture_with_jinja_template(
            path_to_fixtures=self.PATH_TO_FIXTURES, fixture_name="manifest_multiple_attachments.xml", context=context
        )
        self.assertEqual(expected_xml, content_str)

    def test_form_attachments_with_invalid_character(self):
        f"""POST {BASE_URL}: allowed to update"""
        file = mock.MagicMock(spec=File)
        file.name = "<&>.png"
        attachment = self.form_1.attachments.create(
            name="<&>.png",
            file=file,
            md5="test1",
        )
        self.form_1.save()
        self.client.force_authenticate(self.yoda)
        response = self.client.get(MANIFEST_MOBILE_URL.format(form_id=self.form_1.id))
        content = self.assertXMLResponse(response, 200)
        content_str = content.decode("utf-8")

        # Prepare values for each variable in the Jinja template
        context = {
            "attachment_url": attachment.file.url,
        }
        # be careful when you edit the xml file, because any difference in spacing will break the test!
        expected_xml = self.load_fixture_with_jinja_template(
            path_to_fixtures=self.PATH_TO_FIXTURES, fixture_name="manifest_invalid_character.xml", context=context
        )
        self.assertEqual(expected_xml, content_str)

    def assertXMLResponse(self, response: typing.Any, expected_status_code: int):
        self.assertIsInstance(response, HttpResponse)
        self.assertEqual(expected_status_code, response.status_code, response.content)

        self.assertEqual("1.0", response["X-OpenRosa-Version"], response.content)
        if expected_status_code != 204:
            self.assertEqual("text/xml", response["Content-Type"], response.content)

        return response.content

    @override_settings(
        MIDDLEWARE=[
            mw for mw in settings.MIDDLEWARE if "iaso.middlewares.query_count.SafeQueryCountMiddleware" not in mw
        ],
        DEBUG=True,
    )
    def test_manifest_anonymous_app_id(self):
        f"""GET {BASE_URL} via app id"""
        reset_queries()

        response = self.client.get(
            MANIFEST_MOBILE_URL.format(form_id=self.form_2.id),
            headers={"Content-Type": "application/json"},
            data={"app_id": self.project_1.app_id},
        )
        self.assertXMLResponse(response, 200)

        # to ensure performance we clearly don't want to hit iaso_instance
        sql_queries = [q["sql"] for q in connection.queries]
        self.assertEqual(len(sql_queries), 8, f"should have collected queries {sql_queries}")
        matching = [q for q in sql_queries if "iaso_instance" in q.lower()]

        self.assertEqual(len(matching), 0, f"'iaso_instance' found in queries: {matching}")

    def test_manifest_anonymous_app_id_project_with_authentication(self):
        f"""GET {BASE_URL} via app id"""

        self.project_1.needs_authentication = True
        self.project_1.save()

        response = self.client.get(
            MANIFEST_MOBILE_URL.format(form_id=self.form_2.id),
            headers={"Content-Type": "application/json"},
            data={"app_id": self.project_1.app_id},
        )
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_enketo_manifest_anonymous_with_signed_url(self):
        """Test that signed anonymous URLs can be used to fetch manifests (enketo use case)"""
        path = MANIFEST_ENKETO_URL.format(form_id=self.form_2.id)
        signed_url = generate_signed_url(
            path, settings.ENKETO.get("ENKETO_SIGNING_SECRET"), extra_params={APP_ID: self.project_1.app_id}
        )

        response = self.client.get(signed_url)
        self.assertXMLResponse(response, status.HTTP_200_OK)

        content_str = response.content.decode("utf-8")

        # Prepare values for each variable in the Jinja template
        context = {
            "attachment_1_hash": self.attachment1.md5,
            "attachment_2_hash": self.attachment2.md5,
            "attachment_1_name": self.attachment1.name,
            "attachment_2_name": self.attachment2.name,
            "attachment_1_url": self.attachment1.file.url,
            "attachment_2_url": self.attachment2.file.url,
        }
        # be careful when you edit the xml file, because any difference in spacing will break the test!
        expected_xml = self.load_fixture_with_jinja_template(
            path_to_fixtures=self.PATH_TO_FIXTURES, fixture_name="manifest_multiple_attachments.xml", context=context
        )
        self.assertEqual(expected_xml, content_str)

    def test_enketo_manifest_anonymous_with_signed_url_and_authentication_feature_flag(self):
        """Test that signed anonymous URLs can be used to fetch manifests,
        even if the authentication feature flag is enabled"""
        # Setting the authentication feature flag
        feature_flag = m.FeatureFlag.objects.get(code=m.FeatureFlag.REQUIRE_AUTHENTICATION)
        self.project_1.needs_authentication = True
        self.project_1.feature_flags.add(feature_flag)
        self.project_1.save()

        # Rebuilding the signed URL with the app_id
        path = MANIFEST_ENKETO_URL.format(form_id=self.form_2.id)
        signed_url = generate_signed_url(
            path, settings.ENKETO.get("ENKETO_SIGNING_SECRET"), extra_params={APP_ID: self.project_1.app_id}
        )

        response = self.client.get(signed_url)
        self.assertXMLResponse(response, status.HTTP_200_OK)  # 200 even without authentication

        content_str = response.content.decode("utf-8")

        # Prepare values for each variable in the Jinja template
        context = {
            "attachment_1_hash": self.attachment1.md5,
            "attachment_2_hash": self.attachment2.md5,
            "attachment_1_name": self.attachment1.name,
            "attachment_2_name": self.attachment2.name,
            "attachment_1_url": self.attachment1.file.url,
            "attachment_2_url": self.attachment2.file.url,
        }
        # be careful when you edit the xml file, because any difference in spacing will break the test!
        expected_xml = self.load_fixture_with_jinja_template(
            path_to_fixtures=self.PATH_TO_FIXTURES, fixture_name="manifest_multiple_attachments.xml", context=context
        )
        self.assertEqual(expected_xml, content_str)

    def test_enketo_manifest_anonymous_with_invalid_signed_url(self):
        """Test that an invalid signed anonymous URL generates an error"""
        path = MANIFEST_ENKETO_URL.format(form_id=self.form_2.id)
        signed_url = generate_signed_url(
            path, settings.ENKETO.get("ENKETO_SIGNING_SECRET"), extra_params={APP_ID: self.project_1.app_id}
        )

        response = self.client.get(f"{signed_url}error")
        self.assertXMLResponse(response, status.HTTP_400_BAD_REQUEST)

        content_str = response.content.decode("utf-8")
        self.assertEqual(content_str, "<error>Invalid URL signature</error>")

    def test_enketo_manifest_anonymous_with_signed_url_error_unknown_form(self):
        """Test that a signed anonymous URL generates an error when querying an unknown form"""
        path = MANIFEST_ENKETO_URL.format(form_id=MISSING_FORM_PK)
        signed_url = generate_signed_url(
            path, settings.ENKETO.get("ENKETO_SIGNING_SECRET"), extra_params={APP_ID: self.project_1.app_id}
        )

        response = self.client.get(signed_url)
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_form_attachments_create_long_path_success(self):
        f"""POST {BASE_URL}: long path succeeds after max_length fix"""

        self.client.force_authenticate(self.yoda)

        long_name_form = m.Form.objects.create(
            name="fiche_de_notifications_des_evenements_indesirable_niveau_aire_de_sante_2026", created_at=self.now
        )
        self.project_1.forms.add(long_name_form)

        with open("iaso/tests/fixtures/form_attachments/manifest_empty.xml", "rb") as file:
            response = self.client.post(
                BASE_URL,
                data={"form_id": long_name_form.id, "file": file},
                format="multipart",
                headers={"accept": "application/json"},
            )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        form_attachment_data = response.json()
        self.assertValidAttachmentData(form_attachment_data)
        self.assertEqual("manifest_empty.xml", form_attachment_data["name"])

    @patch("iaso.api.form_attachments.HasFormPermission.has_object_permission", return_value=True)
    def test_form_attachment_serializer_validate_path_length_success(self, mock_permission):
        """
        Test that FormAttachmentSerializer validation passes when the generated path is safely under the limit.
        """
        with open("iaso/tests/fixtures/form_attachments/manifest_empty.xml", "rb") as raw_file:
            django_file = File(raw_file, name="manifest_empty.xml")

            data = {"form_id": self.form_1.id, "file": django_file}
            request = RequestFactory().post("/")

            serializer = FormAttachmentSerializer(data=data, context={"request": request, "view": MagicMock()})
            self.assertTrue(serializer.is_valid(), serializer.errors)

    @patch("iaso.api.form_attachments.HasFormPermission.has_object_permission", return_value=True)
    def test_form_attachment_serializer_validate_path_length_raises_error(self, mock_permission):
        """
        Test that FormAttachmentSerializer validation fails fast and raises a ValidationError when the path is too long.
        """
        long_form = m.Form.objects.create(
            name="fiche_de_notifications_des_evenements_indesirable_niveau_aire_de_sante_2026_" * 10
        )
        self.project_1.forms.add(long_form)

        with open("iaso/tests/fixtures/form_attachments/manifest_empty.xml", "rb") as raw_file:
            django_file = File(raw_file, name="manifest_empty.xml")

            data = {"form_id": long_form.id, "file": django_file}

            request = RequestFactory().post("/")
            serializer = FormAttachmentSerializer(data=data, context={"request": request, "view": MagicMock()})
            self.assertFalse(serializer.is_valid())
            self.assertIn("file", serializer.errors)

            self.assertIn(
                "The generated file path is too long",
                str(serializer.errors),
                f"Unexpected error message: {serializer.errors}",
            )


class FormAttachmentsAccessAPITestCase(APITestCase):
    """The attachments returned by the list and counted by `counts`, depending on the user and the `app_id`."""

    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        cls.france = m.Account.objects.create(name="France")
        cls.belgian_user = cls.create_user_with_profile(username="belgian_user", account=cls.belgium)
        cls.french_user = cls.create_user_with_profile(username="french_user", account=cls.france)
        cls.belgian_editor = cls.create_user_with_profile(
            username="belgian_editor", account=cls.belgium, permissions=[CORE_FORMS_PERMISSION]
        )
        cls.belgian_project = m.Project.objects.create(name="Belgium", app_id="be", account=cls.belgium)
        cls.french_project = m.Project.objects.create(name="France", app_id="fr", account=cls.france)
        cls.belgian_form = cls._create_form_with_attachment("belgium.png", cls.belgian_project)
        cls.french_form = cls._create_form_with_attachment("france.png", cls.french_project)

    @staticmethod
    def _create_form_with_attachment(attachment_name, *projects, **form_fields):
        form = m.Form.objects.create(name=f"Form of {attachment_name}", **form_fields)
        form.projects.set(projects)
        form.attachments.create(name=attachment_name, file=ContentFile(b"x", name=attachment_name), md5="x")
        return form

    def assertListedAttachments(self, user, expected_names, **params):
        self.client.force_authenticate(user)
        attachments = self.assertJSONResponse(self.client.get(BASE_URL, data=params), status.HTTP_200_OK)["results"]
        self.assertCountEqual([a["name"] for a in attachments], expected_names, f"list with {params}")

    def assertVisibleAttachments(self, user, expected_names, **params):
        """Checks both the names in the list and the number of attachments in `counts`"""
        self.assertListedAttachments(user, expected_names, **params)
        counts = self.assertJSONResponse(self.client.get(f"{BASE_URL}counts/", data=params), status.HTTP_200_OK)
        self.assertEqual(
            {"all": counts["all"], "image": counts["image"]},
            {"all": len(expected_names), "image": len(expected_names)},
            f"counts with {params}",
        )

    def test_attachments_of_another_account_are_hidden(self):
        self.assertVisibleAttachments(self.belgian_user, ["belgium.png"])
        self.assertVisibleAttachments(self.belgian_user, ["belgium.png"], form_id=self.belgian_form.id)
        self.assertVisibleAttachments(self.belgian_user, [], form_id=self.french_form.id)
        self.assertVisibleAttachments(self.french_user, ["france.png"])

    def test_app_id_not_accessible_to_the_user_is_rejected(self):
        self.belgian_project.needs_authentication = True
        self.belgian_project.save()

        for user in [None, self.french_user]:
            self.client.force_authenticate(user)
            with self.subTest(user=user):
                response = self.client.get(BASE_URL, data={"app_id": self.belgian_project.app_id})
                self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_attachments_of_a_form_in_several_projects_are_returned_once(self):
        other_belgian_project = m.Project.objects.create(name="Belgium 2", app_id="be2", account=self.belgium)
        self.belgian_form.projects.add(other_belgian_project, self.french_project)

        self.assertVisibleAttachments(self.belgian_user, ["belgium.png"])
        self.assertListedAttachments(self.belgian_user, ["belgium.png"], app_id=other_belgian_project.app_id)
        self.assertVisibleAttachments(self.french_user, ["belgium.png", "france.png"])

    def test_attachments_of_deleted_forms_are_hidden(self):
        self.belgian_form.delete()

        self.assertVisibleAttachments(self.belgian_user, [])
        self.assertListedAttachments(self.belgian_user, [], app_id=self.belgian_project.app_id)

    def test_attachments_of_derived_forms_are_hidden_with_app_id(self):
        """Like the derived forms themselves, which aren't sent to the mobile app"""
        self._create_form_with_attachment("derived.png", self.belgian_project, derived=True)

        self.assertVisibleAttachments(self.belgian_user, ["belgium.png", "derived.png"])
        self.assertListedAttachments(self.belgian_user, ["belgium.png"], app_id=self.belgian_project.app_id)

    def test_anonymous_user_only_sees_the_attachments_of_the_project(self):
        self.assertListedAttachments(None, [])
        self.assertListedAttachments(None, ["belgium.png"], app_id=self.belgian_project.app_id)

    def test_counts_are_not_accessible_to_anonymous_users(self):
        for params in [{}, {"app_id": self.belgian_project.app_id}, {"form_id": self.belgian_form.id}]:
            with self.subTest(params=params):
                response = self.client.get(f"{BASE_URL}counts/", data=params)
                self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_counts_ignore_app_id(self):
        other_belgian_project = m.Project.objects.create(name="Belgium 2", app_id="be2", account=self.belgium)
        self.client.force_authenticate(self.belgian_user)

        for app_id in [other_belgian_project.app_id, self.french_project.app_id]:
            with self.subTest(app_id=app_id):
                response = self.client.get(f"{BASE_URL}counts/", data={"app_id": app_id})
                self.assertEqual(1, self.assertJSONResponse(response, status.HTTP_200_OK)["all"])

    def _post_attachment(self, form):
        file = ContentFile(b"new", name="new.png")
        return self.client.post(BASE_URL, data={"form_id": form.id, "file": file}, format="multipart")

    def assertAttachmentsUnchanged(self):
        names = m.FormAttachment.objects.values_list("name", flat=True)
        self.assertCountEqual(names, ["belgium.png", "france.png"])

    def test_other_methods_are_rejected(self):
        self.client.force_authenticate(self.belgian_editor)
        detail_url = f"{BASE_URL}{self.belgian_form.attachments.get().id}/"
        counts_url = f"{BASE_URL}counts/"

        for url, methods in {
            BASE_URL: ["put", "patch", "delete"],
            detail_url: ["post", "put", "patch"],
            counts_url: ["post", "put", "patch", "delete"],
        }.items():
            for method in methods:
                with self.subTest(method=method, url=url):
                    response = getattr(self.client, method)(url, data={"form_id": self.belgian_form.id})
                    self.assertJSONResponse(response, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertAttachmentsUnchanged()

    def test_writes_need_the_forms_permission(self):
        self.client.force_authenticate(self.belgian_user)
        detail_url = f"{BASE_URL}{self.belgian_form.attachments.get().id}/"

        self.assertJSONResponse(self._post_attachment(self.belgian_form), status.HTTP_403_FORBIDDEN)
        self.assertJSONResponse(self.client.delete(detail_url), status.HTTP_403_FORBIDDEN)
        self.assertAttachmentsUnchanged()

    def test_attachments_of_another_account_cannot_be_read_created_or_deleted(self):
        self.client.force_authenticate(self.belgian_editor)
        detail_url = f"{BASE_URL}{self.french_form.attachments.get().id}/"

        self.assertJSONResponse(self.client.get(detail_url), status.HTTP_404_NOT_FOUND)
        self.assertJSONResponse(self.client.delete(detail_url), status.HTTP_404_NOT_FOUND)
        errors = self.assertJSONResponse(self._post_attachment(self.french_form), status.HTTP_400_BAD_REQUEST)
        self.assertHasError(errors, "form_id", "Invalid form id")
        self.assertAttachmentsUnchanged()
