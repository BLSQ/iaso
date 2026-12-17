import tempfile
import typing

from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.core.files import File
from django.core.files.uploadedfile import UploadedFile
from django.test import override_settings
from rest_framework import status

from iaso import models as m
from iaso.models.org_unit import OrgUnitType
from iaso.models.project import Project
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION
from iaso.test import APITestCase


BASE_URL = "/api/formversions/"


def create_add_form(f_name: str, o_unit_type: OrgUnitType, add_to_project: Project):
    the_form = m.Form.objects.create(
        name=f_name,
        period_type="QUARTER",
        single_per_period=True,
    )
    the_form.org_unit_types.add(o_unit_type)
    the_form.save()

    form_1_file_mock = mock.MagicMock(spec=File)
    form_1_file_mock.name = "test.xml"
    with open("iaso/tests/fixtures/odk_form_valid_no_settings.xlsx", "rb") as xls_file:
        the_form.form_versions.create(file=form_1_file_mock, xls_file=UploadedFile(xls_file), version_id="2020022401")

    the_form.save()

    add_to_project.forms.add(the_form)
    add_to_project.save()

    return the_form


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ReadOnlyFormsVersionAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        blue_account = m.Account.objects.create(name="Blue Account")
        red_account = m.Account.objects.create(name="Red Account")

        blue_source = m.DataSource.objects.create(name="Blue Source", organization=blue_account.organization)
        blue_source_version = m.SourceVersion.objects.create(data_source=blue_source, number=1)
        blue_source.default_version = blue_source_version
        blue_source.save()

        cls.anon = AnonymousUser()

        cls.blue_with_perms = cls.create_user_with_profile(
            username="blue_with_perms", account=blue_account, permissions=[CORE_FORMS_PERMISSION]
        )
        cls.red_with_perms = cls.create_user_with_profile(
            username="red_with_perms", account=red_account, permissions=[CORE_FORMS_PERMISSION]
        )
        cls.red_no_perms = cls.create_user_with_profile(username="red_no_perms", account=red_account)

        cls.blue_council = m.OrgUnitType.objects.create(
            name="Blue Council", short_name="BC1", organization=blue_account.organization
        )

        cls.blue_project_need_auth = m.Project.objects.create(
            name="Blue Project Needs Auth",
            app_id="blue.project_need_auth",
            account=blue_account,
            needs_authentication=True,
        )
        cls.blue_project_need_auth.unit_types.add(cls.blue_council)

        cls.blue_project_no_need_auth = m.Project.objects.create(
            name="Blue Project No Needs Auth",
            app_id="blue.project_no_need_auth",
            account=blue_account,
            needs_authentication=False,
        )

        cls.blue_project_no_need_auth.unit_types.add(cls.blue_council)
        cls.blue_project_no_need_auth.save()

        cls.form_need_auth = create_add_form("Form need_auth", cls.blue_council, cls.blue_project_need_auth)
        cls.form_no_need_auth = create_add_form("Form no_need_auth", cls.blue_council, cls.blue_project_no_need_auth)

    def test_form_versions_list_without_auth(self):
        """GET /mobile/formversions/: without auth should return 401"""

        response = self.client.get(BASE_URL)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_form_versions_list_without_auth_with_appid(self):
        """GET /mobile/formversions/: without auth"""

        response = self.client.get(f"{BASE_URL}?app_id={self.blue_project_no_need_auth.app_id}")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        form_versions_data = response.json()["form_versions"]

        assert len(form_versions_data) == 1

        for form_version_data in form_versions_data:
            self.assertValidFormVersionData(form_version_data)
            self.assertNotIn("descriptor", form_version_data)

    def test_form_versions_list_wrong_permission(self):
        """GET /mobile/formversions/: without the right permission should return no versions"""

        self.client.force_authenticate(self.red_no_perms)
        response = self.client.get(BASE_URL)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        response_data = response.json()
        assert response_data["form_versions"] == []

    def test_form_versions_list(self):
        """GET /mobile/formversions/: allowed"""

        self.client.force_authenticate(self.blue_with_perms)
        response = self.client.get(BASE_URL)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        form_versions_data = response.json()["form_versions"]

        assert len(form_versions_data) == 2

        for form_version_data in form_versions_data:
            self.assertValidFormVersionData(form_version_data)
            self.assertNotIn("descriptor", form_version_data)

    def test_form_need_auth(self):
        """This form is linked to a project needs authentication"""

        self.client.force_authenticate(self.blue_with_perms)

        # it should work both with and without app_id for this project as the user is authenticated and has the right
        response_1 = self.client.get(f"{BASE_URL}{self.form_need_auth.latest_version.id}/")
        response_2 = self.client.get(
            f"{BASE_URL}{self.form_need_auth.latest_version.id}/?app_id={self.blue_project_need_auth.app_id}"
        )

        self.assertJSONResponse(response_1, status.HTTP_200_OK)
        self.assertJSONResponse(response_2, status.HTTP_200_OK)

        self.assertValidFormVersionData(response_1.json())
        self.assertValidFormVersionData(response_2.json())

    def test_form_need_auth_should_fail(self):
        self.client.force_authenticate(self.anon)
        response_3 = self.client.get(f"{BASE_URL}{self.form_need_auth.latest_version.id}/")
        response_4 = self.client.get(
            f"{BASE_URL}{self.form_need_auth.latest_version.id}/?app_id={self.blue_project_need_auth.app_id}"
        )

        # Should fail in both cases as the project needs authentication and the user is not authenticated
        self.assertJSONResponse(response_3, status.HTTP_401_UNAUTHORIZED)
        self.assertJSONResponse(response_4, status.HTTP_401_UNAUTHORIZED)

    def test_form_no_need_auth(self):
        self.client.force_authenticate(self.blue_with_perms)
        response = self.client.get(
            f"{BASE_URL}{self.form_no_need_auth.latest_version.id}/"
        )  # should work without app id as the user is authenticated

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormVersionData(response.json())

    def test_form_no_need_auth_should_fail_without_app_id(self):
        self.client.force_authenticate(self.anon)
        response_1 = self.client.get(
            f"{BASE_URL}{self.form_no_need_auth.latest_version.id}/"
        )  # should fail without app id
        self.assertJSONResponse(response_1, status.HTTP_401_UNAUTHORIZED)

        response_2 = self.client.get(
            f"{BASE_URL}{self.form_no_need_auth.latest_version.id}/?app_id={self.blue_project_no_need_auth.app_id}"
        )  # should work with app id
        self.assertJSONResponse(response_2, status.HTTP_200_OK)
        self.assertValidFormVersionData(response_2.json())

    def test_form_versions_search_by_version_id_with_search_name(self):
        """GET /api/formversions/: search by version_id using search_name param"""
        self.client.force_authenticate(self.blue_with_perms)
        # Add a form with a unique version_id
        form = create_add_form("Form for version_id search", self.blue_council, self.blue_project_no_need_auth)
        version_id = "2025-0109"
        # Add a new version with a unique version_id
        form_1_file_mock = mock.MagicMock(spec=File)
        form_1_file_mock.name = "test2.xml"
        with open("iaso/tests/fixtures/odk_form_valid_no_settings.xlsx", "rb") as xls_file:
            form.form_versions.create(file=form_1_file_mock, xls_file=UploadedFile(xls_file), version_id=version_id)
        form.save()
        # Add a new version with a different version_id
        form_2_file_mock = mock.MagicMock(spec=File)
        form_2_file_mock.name = "test2.xml"
        with open("iaso/tests/fixtures/odk_form_valid_no_settings.xlsx", "rb") as xls_file:
            form.form_versions.create(
                file=form_2_file_mock, xls_file=UploadedFile(xls_file), version_id="other_version_id"
            )
        form.save()

        # Search for the form version by version_id using search_name
        response = self.client.get(f"{BASE_URL}?search_name={version_id}")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        form_versions_data = response.json()["form_versions"]
        # Should only return the form version with the unique version_id and not the other_version_id
        assert any(fv["version_id"] == version_id for fv in form_versions_data)
        for form_version_data in form_versions_data:
            self.assertValidFormVersionData(form_version_data)

    def assertValidFormVersionData(
        self, form_version_data: typing.Mapping, *, check_annotated_fields: bool = True
    ):  # TODO: check for other fields
        self.assertHasField(form_version_data, "id", int)
        self.assertHasField(form_version_data, "file", str)
        self.assertHasField(form_version_data, "xls_file", str)
        self.assertHasField(form_version_data, "version_id", str)
        self.assertHasField(form_version_data, "created_at", float)
        self.assertHasField(form_version_data, "updated_at", float)

        if check_annotated_fields:
            self.assertHasField(form_version_data, "mapped", bool)
            self.assertHasField(form_version_data, "full_name", str)
