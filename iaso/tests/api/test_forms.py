import typing

from collections import Counter

from django.conf import settings
from django.core.files import File
from django.db import connection
from django.db.models import Exists, OuterRef
from django.test.utils import CaptureQueriesContext
from django.utils.timezone import now
from rest_framework import status
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from iaso import models as m
from iaso.api.common import CONTENT_TYPE_XLSX
from iaso.api.forms.serializers import FormSerializer
from iaso.api.query_params import APP_ID
from iaso.models import (
    AGGREGATE,
    Form,
    FormAttachment,
    Instance,
    Mapping,
    OrgUnit,
)
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION
from iaso.test import APITestCase


MAX_QUERY_INSTANCE_UPDATED_AT = 'max("iaso_instance"."updated_at")'
COUNT_QUERY_INSTANCE = 'count(distinct "iaso_instance"."id")'

EXPORT_BASE_HEADERS = [
    "ID du formulaire",
    "Nom",
    "Type",
    "Groupes",
    "Périodicité",
    "Une seule réponse par période",
    "Date de création",
    "Date de modification",
    "Projets",
]
EXPORT_OPTIONAL_HEADERS = ["Enregistrement(s)", "Dernière soumission"]


class FormsAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = now()

        cls.account = star_wars = m.Account.objects.create(name="Star Wars")
        marvel = m.Account.objects.create(name="Marvel")

        cls.yoda = cls.create_user_with_profile(username="yoda", account=star_wars, permissions=[CORE_FORMS_PERMISSION])
        cls.raccoon = cls.create_user_with_profile(
            username="raccoon", account=marvel, permissions=[CORE_FORMS_PERMISSION]
        )
        cls.iron_man = cls.create_user_with_profile(username="iron_man", account=marvel)

        sw_source = m.DataSource.objects.create(name="Galactic Empire")
        cls.sw_source = sw_source
        sw_version = m.SourceVersion.objects.create(data_source=sw_source, number=1)
        star_wars.default_version = sw_version
        star_wars.save()
        cls.sw_version = sw_version

        cls.form_manager = cls.create_user_with_profile(
            username="form_manager", account=star_wars, permissions=[CORE_FORMS_PERMISSION]
        )
        cls.health_facilities_group = m.Group.objects.create(name="Health facilities", source_version=sw_version)
        cls.empty_group = m.Group.objects.create(name="Empty group", source_version=sw_version)
        other_source = m.DataSource.objects.create(name="Other source")
        other_version = m.SourceVersion.objects.create(data_source=other_source, number=1)
        cls.unrelated_group = m.Group.objects.create(name="Unrelated group", source_version=other_version)

        cls.jedi_council = m.OrgUnitType.objects.create(name="Jedi Council", short_name="Cnc")
        cls.jedi_academy = m.OrgUnitType.objects.create(name="Jedi Academy", short_name="Aca")
        cls.sith_guild = m.OrgUnitType.objects.create(name="Sith guild", short_name="Sith")

        cls.project_1 = m.Project.objects.create(
            name="Hydroponic gardens",
            app_id="stars.empire.agriculture.hydroponics",
            account=star_wars,
            needs_authentication=True,
        )
        cls.project_2 = m.Project.objects.create(
            name="New Land Speeder concept", app_id="stars.empire.agriculture.land_speeder", account=star_wars
        )

        cls.form_1 = m.Form.objects.create(name="Hydroponics study", created_at=cls.now)
        form_version = cls.form_1.form_versions.create(
            file=cls.create_file_mock(name="testf1.xml"), version_id="2020022401"
        )
        form_version.possible_fields = {}
        form_version.save()
        cls.project_3 = m.Project.objects.create(name="Kotor", app_id="knights.of.the.old.republic", account=star_wars)

        cls.jedi_council_corruscant = m.OrgUnit.objects.create(
            name="Coruscant Jedi Council",
            source_ref="jedi_council_corruscant_ref",
            version=sw_version,
            validation_status="VALID",
        )

        cls.form_2 = m.Form.objects.create(
            name="Hydroponic public survey",
            form_id="sample2",
            device_field="deviceid",
            location_field="geoloc",
            period_type="QUARTER",
            single_per_period=True,
            created_at=cls.now,
            promptness_grace_period_days=10,
        )
        form_version = cls.form_2.form_versions.create(
            file=cls.create_file_mock(name="testf1.xml"), version_id="2020022401"
        )
        form_version.possible_fields = {}
        form_version.save()
        cls.form_2.org_unit_types.add(cls.jedi_council)
        cls.form_2.org_unit_types.add(cls.jedi_academy)
        cls.form_2.org_unit_groups.add(cls.health_facilities_group)

        cls.form_2.instances.create(file=cls.create_file_mock(name="testi1.xml"))
        cls.form_2.instances.create(
            file=cls.create_file_mock(name="testi2.xml"), device=m.Device.objects.create(test_device=True)
        )
        cls.form_2.save()

        cls.project_1.unit_types.add(cls.jedi_council)
        cls.project_1.unit_types.add(cls.jedi_academy)
        cls.project_1.forms.add(cls.form_1)
        cls.project_1.forms.add(cls.form_2)
        cls.project_1.save()

        sw_source.projects.add(cls.project_1)

    def test_forms_list_without_auth(self):
        """GET /forms/ without auth: 0 result"""

        response = self.client.get("/api/forms/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertValidFormListData(response.json(), 0)

    def test_forms_list_without_auth_for_project_requiring_auth(self):
        """GET /forms/ without auth for project which requires it: 401"""

        response = self.client.get("/api/forms/", {APP_ID: self.project_1.app_id})
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_forms_list_with_wrong_auth_for_project_requiring_auth(self):
        """GET /forms/ with wrong auth for project which requires it: 401"""

        self.client.force_authenticate(user=self.iron_man)
        response = self.client.get("/api/forms/", {APP_ID: self.project_1.app_id})
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_forms_list_with_auth_for_project_requiring_auth(self):
        """GET /forms/ with auth for project which requires it: 200"""

        self.client.force_authenticate(user=self.yoda)
        response = self.client.get("/api/forms/", {APP_ID: self.project_1.app_id})
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_forms_list_empty_for_user(self):
        """GET /forms/ with a user that has no access to any form"""

        self.client.force_authenticate(self.raccoon)
        response = self.client.get("/api/forms/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertValidFormListData(response.json(), 0)

    def test_forms_list_ok(self):
        """GET /forms/ web app happy path: we expect two results"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)

    def find_forms_data_for(self, response, form):
        return next(f for f in response.json()["forms"] if f["name"] == form.name)

    def test_forms_list_ok_has_mappings_true(self):
        """GET /forms/ web app happy path: we expect two results one with has_mappings"""

        mapping = Mapping(form=self.form_2, data_source=self.sw_source, mapping_type=AGGREGATE)
        mapping.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)

        self.assertTrue(self.find_forms_data_for(response, self.form_2)["has_mappings"])
        self.assertFalse(self.find_forms_data_for(response, self.form_1)["has_mappings"])

    def test_forms_list_filtered_by_org_unit_type(self):
        self.client.force_authenticate(self.yoda)
        # Filter by org_unit type `jedi_council` and `jedi_academy`.
        response = self.client.get(
            f"/api/forms/?orgUnitTypeIds={self.jedi_council.pk}&{self.jedi_academy.pk}",
            headers={"Content-Type": "application/json"},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 1)
        # Filter by org_unit type `sith_guild`.
        response = self.client.get(
            f"/api/forms/?orgUnitTypeIds={self.sith_guild.pk}",
            headers={"Content-Type": "application/json"},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 0)

    def test_forms_list_filtered_by_org_unit_group(self):
        self.client.force_authenticate(self.form_manager)
        # Filter by org unit group `health_facilities_group`: only form_2 is linked to it.
        response = self.client.get(f"/api/forms/?orgUnitGroupIds={self.health_facilities_group.pk}")
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(res_data, 1)
        # Filter by org unit group `empty_group`: no form is linked to it.
        response = self.client.get(f"/api/forms/?orgUnitGroupIds={self.empty_group.pk}")
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(res_data, 0)

    def test_forms_list_filtered_by_validation_workflow(self):
        """GET /forms/ filtered by validation workflow"""
        workflow_1 = m.ValidationWorkflow.objects.create(name="Workflow 1", account=self.account)
        workflow_2 = m.ValidationWorkflow.objects.create(name="Workflow 2", account=self.account)
        unused_workflow = m.ValidationWorkflow.objects.create(name="Unused workflow", account=self.account)
        self.form_1.validation_workflow = workflow_1
        self.form_1.save()
        self.form_2.validation_workflow = workflow_2
        self.form_2.save()
        self.client.force_authenticate(self.yoda)

        response = self.client.get(f"/api/forms/?validationWorkflowIds={workflow_1.pk}")
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(res_data, 1)
        self.assertEqual(res_data["forms"][0]["id"], self.form_1.pk)

        response = self.client.get(f"/api/forms/?validationWorkflowIds={workflow_1.pk},{workflow_2.pk}")
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(res_data, 2)

        response = self.client.get(f"/api/forms/?validationWorkflowIds={unused_workflow.pk}")
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(res_data, 0)

        # Non numeric ids are ignored instead of raising an error
        response = self.client.get(f"/api/forms/?validationWorkflowIds={workflow_1.pk},abc")
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(res_data, 1)

    def test_forms_list_filtered_by_project(self):
        """GET /forms/ filtered by project"""
        self.client.force_authenticate(self.yoda)
        # Filter by project 1 and 2.
        response = self.client.get(
            f"/api/forms/?projectsIds={self.project_1.pk}&{self.project_2.pk}",
            headers={"Content-Type": "application/json"},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)
        # Filter by project 2 only.
        response = self.client.get(
            f"/api/forms/?projectsIds={self.project_2.pk}", headers={"Content-Type": "application/json"}
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 0)

    def test_form_return_only_deleted(self):
        """GET /forms/ return only deleted forms"""
        self.client.force_authenticate(self.yoda)
        self.client.post(
            "/api/forms/",
            data={
                "name": "test form 1",
                "period_type": "MONTH",
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id, self.jedi_academy.id],
            },
            format="json",
        )

        self.client.post(
            "/api/forms/",
            data={
                "name": "test form 2",
                "period_type": "MONTH",
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id, self.jedi_academy.id],
            },
            format="json",
        )

        form_to_delete = Form.objects.last()
        form_to_delete.delete()

        response = self.client.get(
            "/api/forms/",
            data={
                "order": "instance_updated_at",
                "page": 1,
                "only_deleted": "1",
                "searchActive": "true",
                "all": "true",
                "limit": 50,
                "undefined": "true",
            },
        )
        res_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(res_json["count"], 1)

    def test_forms_list_excludes_deleted_by_default(self):
        """GET /forms/ should return only non-deleted forms by default."""
        self.client.force_authenticate(self.yoda)

        self.form_1.delete()

        response = self.client.get(
            "/api/forms/",
            data={"limit": 50},
        )

        resp_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(resp_json["count"], 1)

        self.assertEqual(resp_json["forms"][0]["id"], self.form_2.id)

    def test_forms_list_only_deleted(self):
        """GET /forms/?only_deleted=1 should return only deleted forms."""
        self.client.force_authenticate(self.yoda)

        self.form_1.delete()

        response = self.client.get(
            "/api/forms/",
            data={"only_deleted": "1", "limit": 50},
        )

        resp_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(resp_json["count"], 1)
        self.assertEqual(resp_json["forms"][0]["id"], self.form_1.id)

    def test_forms_list_show_deleted(self):
        """GET /forms/?show_deleted=1 should return both deleted and non-deleted forms."""
        self.client.force_authenticate(self.yoda)

        self.form_1.delete()

        response = self.client.get(
            "/api/forms/",
            data={"show_deleted": "1", "limit": 50},
        )

        resp_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(resp_json["count"], 2)

        returned_ids = {form["id"] for form in resp_json["forms"]}
        self.assertEqual(returned_ids, {self.form_1.id, self.form_2.id})

    def test_forms_list_ok_hide_derived_forms(self):
        """GET /forms/ web app happy path: we expect 1 results if one of the form is marked as derived"""
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/forms/?app_id={self.project_1.app_id}")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)

        self.form_2.derived = True
        self.form_2.save()

        response = self.client.get(f"/api/forms/?app_id={self.project_1.app_id}")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 1)

    def test_forms_list_date_to_inclusive(self):
        """GET /forms/ web app happy path: to_date should be inclusive"""

        date_to = self.now.strftime("%Y-%m-%d")
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/forms/?date_to={date_to}", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)

    def test_forms_list_paginated(self):
        """GET /forms/ paginated happy path"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/?limit=1&page=1", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_data = response.json()
        self.assertValidFormListData(response_data, 1, True)
        self.assertEqual(response_data["page"], 1)
        self.assertEqual(response_data["pages"], 2)
        self.assertEqual(response_data["limit"], 1)
        self.assertEqual(response_data["count"], 2)

    def test_forms_list_csv_with_flag(self):
        """GET /forms/ csv happy path"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/?csv=1", headers={"Content-Type": "application/json"})
        self.assertFileResponse(response, 200, "text/csv", expected_attachment_filename="forms.csv", streaming=True)

    def test_forms_list_csv_using_header(self):
        """GET /forms/ csv happy path"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/?format=csv", headers={"Content-Type": "text/csv"})
        self.assertFileResponse(response, 200, "text/csv; charset=utf-8")

    def test_forms_list_xslx(self):
        """GET /forms/ xslx happy path"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/?xlsx=1", headers={"Content-Type": "application/json"})
        self.assertFileResponse(
            response,
            200,
            CONTENT_TYPE_XLSX,
            expected_attachment_filename="forms.xlsx",
        )

    def get_csv_export(self, query: str) -> tuple[list[str], list[dict[str, str]]]:
        """returns the headers and the rows (keyed by header) of the forms csv export"""
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/forms/?csv=1&{query}")
        headers, *rows = self.assertCsvFileResponse(
            response, expected_name="forms.csv", streaming=True, return_as_lists=True
        )
        return headers, [dict(zip(headers, row)) for row in rows]

    def test_forms_list_csv_default_columns(self):
        """GET /forms/ csv only exports the base columns when no optional column is requested"""

        headers, rows = self.get_csv_export("fields=name,created_at,updated_at,org_unit_types")

        self.assertEqual(headers, EXPORT_BASE_HEADERS)
        self.assertEqual(len(rows), 2)
        hydroponic_survey, hydroponics_study = rows
        self.assertEqual(hydroponic_survey["ID du formulaire"], "sample2")
        self.assertEqual(hydroponic_survey["Nom"], "Hydroponic public survey")
        self.assertEqual(hydroponic_survey["Type"], "Jedi Council, Jedi Academy")
        self.assertEqual(hydroponic_survey["Groupes"], "Health facilities")
        self.assertEqual(hydroponic_survey["Périodicité"], "QUARTER")
        self.assertEqual(hydroponic_survey["Une seule réponse par période"], "True")
        self.assertEqual(hydroponic_survey["Projets"], self.project_1.name)
        self.assertEqual(hydroponics_study["Périodicité"], "")
        self.assertEqual(hydroponics_study["Une seule réponse par période"], "False")

    def test_forms_list_csv_optional_columns(self):
        """GET /forms/ csv adds the optional columns requested in fields"""

        headers, rows = self.get_csv_export("fields=name,instances_count,instance_updated_at")

        self.assertEqual(headers, [*EXPORT_BASE_HEADERS, *EXPORT_OPTIONAL_HEADERS])
        hydroponic_survey, hydroponics_study = rows
        # the base columns are filled even when not requested in fields
        self.assertEqual(hydroponic_survey["Type"], "Jedi Council, Jedi Academy")
        self.assertEqual(hydroponic_survey["Groupes"], "Health facilities")
        # the test device instance is not counted
        self.assertEqual(hydroponic_survey["Enregistrement(s)"], "1")
        self.assertNotEqual(hydroponic_survey["Dernière soumission"], "")
        self.assertEqual(hydroponics_study["Enregistrement(s)"], "0")
        self.assertEqual(hydroponics_study["Dernière soumission"], "")

    def test_forms_list_csv_without_fields_exports_all_columns(self):
        """GET /forms/ csv without fields keeps exporting every column"""

        headers, _ = self.get_csv_export("")

        self.assertEqual(headers, [*EXPORT_BASE_HEADERS, *EXPORT_OPTIONAL_HEADERS])

    def test_forms_list_export_translated_titles(self):
        expected = [
            "Form ID",
            "Name",
            "Org unit types",
            "Org unit groups",
            "Period type",
            "Single response per period",
            "Creation date",
            "Modification date",
            "Projects",
            "Submissions",
            "Last submission",
        ]
        with self.subTest(file_format="csv"):
            self.assertEqual(self.get_csv_export("lang=en")[0], expected)
        with self.subTest(file_format="xlsx"):
            response = self.client.get("/api/forms/?xlsx=1&lang=en")
            self.assertEqual(self.assertXlsxFileResponse(response, expected_name="forms.xlsx")[0], expected)
        with self.subTest("the default titles are not changed by a translated export"):
            self.assertEqual(self.get_csv_export("")[0], [*EXPORT_BASE_HEADERS, *EXPORT_OPTIONAL_HEADERS])

    def test_forms_list_export_titles_are_unique_in_each_language(self):
        for lang in ("", *(code for code, _name in settings.LANGUAGES)):
            with self.subTest(lang=lang):
                counts = Counter(title.lower() for title in self.get_csv_export(f"lang={lang}")[0])
                self.assertEqual([title for title, count in counts.items() if count > 1], [], "duplicate titles")

    def test_forms_list_xlsx_optional_columns(self):
        """GET /forms/ xlsx adds the optional columns requested in fields"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/?xlsx=1&fields=name,instances_count")
        columns, _ = self.assertXlsxFileResponse(response, expected_name="forms.xlsx")

        self.assertEqual(columns, [*EXPORT_BASE_HEADERS, "Enregistrement(s)"])

    def test_forms_retrieve_without_auth(self):
        """GET /forms/<form_id> without auth should result in a 404"""

        response = self.client.get(f"/api/forms/{self.form_1.id}/")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_forms_retrieve_wrong_auth(self):
        """GET /forms/<form_id> with auth of unrelated user should result in a 404"""

        self.client.force_authenticate(self.raccoon)
        response = self.client.get(f"/api/forms/{self.form_1.id}/")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_forms_retrieve_not_found(self):
        """GET /forms/<form_id>: id does not exist"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/292003030/")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_forms_retrieve_ok_1(self):
        """GET /forms/<form_id> happy path (simple form)"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/forms/{self.form_1.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormData(response.json())

    def test_forms_retrieve_ok_2(self):
        """GET /forms/<form_id> happy path (more complex form, additional fields)"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/forms/{self.form_2.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        form_data = response.json()
        self.assertValidFullFormData(form_data)
        self.assertEqual(1, form_data["instances_count"])

    def test_forms_create_ok(self):
        """POST /forms/ happy path"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form 1",
                "period_type": "MONTH",
                "periods_before_allowed": 1,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id, self.jedi_academy.id],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

        response_data = response.json()
        self.assertValidFormData(response_data)
        form = m.Form.objects.get(pk=response_data["id"])
        self.assertEqual(1, form.projects.count())
        self.assertEqual(2, form.org_unit_types.count())

    def test_forms_retrieve_with_org_unit_groups(self):
        """GET /forms/<form_id> returns the org unit groups of the form"""

        self.client.force_authenticate(self.form_manager)
        response = self.client.get(f"/api/forms/{self.form_2.id}/")
        form_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertHasField(form_data, "org_unit_groups", list)
        self.assertEqual(1, len(form_data["org_unit_groups"]))
        self.assertEqual(self.health_facilities_group.id, form_data["org_unit_groups"][0]["id"])
        self.assertEqual(self.health_facilities_group.name, form_data["org_unit_groups"][0]["name"])

    def test_forms_retrieve_with_org_unit_groups_in_fields_param(self):
        """GET /forms/<form_id> with the fields param used by the web form detail page"""

        self.client.force_authenticate(self.form_manager)
        fields = (
            "id,name,org_unit_types,org_unit_groups,projects,period_type,derived,single_per_period,"
            "periods_before_allowed,periods_after_allowed,device_field,location_field,label_keys,"
            "possible_fields,legend_threshold,change_request_mode,validation_workflow"
        )
        response = self.client.get(f"/api/forms/{self.form_2.id}/?fields={fields}")
        form_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertHasField(form_data, "org_unit_groups", list)
        self.assertEqual(1, len(form_data["org_unit_groups"]))
        self.assertEqual(self.health_facilities_group.id, form_data["org_unit_groups"][0]["id"])

    def test_forms_create_with_org_unit_groups_ok(self):
        """POST /forms/ with org unit groups"""

        self.client.force_authenticate(self.form_manager)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form with groups",
                "period_type": "MONTH",
                "periods_before_allowed": 1,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id],
                "org_unit_group_ids": [self.health_facilities_group.id],
            },
            format="json",
        )
        response_data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertValidFormData(response_data)
        form = m.Form.objects.get(pk=response_data["id"])
        self.assertEqual(1, form.org_unit_groups.count())
        self.assertEqual(self.health_facilities_group, form.org_unit_groups.first())

    def test_forms_create_without_org_unit_groups_ok(self):
        """POST /forms/ without org unit groups: the field is optional"""

        self.client.force_authenticate(self.form_manager)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form without groups",
                "period_type": "MONTH",
                "periods_before_allowed": 1,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id],
            },
            format="json",
        )
        response_data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        form = m.Form.objects.get(pk=response_data["id"])
        self.assertEqual(0, form.org_unit_groups.count())

    def test_forms_create_wrong_org_unit_groups(self):
        """POST /forms/ - org unit group from outside the user's account is rejected at the field level"""

        self.client.force_authenticate(self.form_manager)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form with invalid groups",
                "period_type": "MONTH",
                "periods_before_allowed": 1,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id],
                "org_unit_group_ids": [self.unrelated_group.id],
            },
            format="json",
        )
        res_data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(
            res_data, "org_unit_group_ids", f'Invalid pk "{self.unrelated_group.id}" - object does not exist.'
        )

    def test_forms_create_org_unit_groups_not_in_default_version(self):
        """POST /forms/ - a group of the account but not in the default source version is rejected"""

        self.client.force_authenticate(self.form_manager)
        # A group on another version of the account's data source (not the account default version).
        other_version = m.SourceVersion.objects.create(data_source=self.sw_source, number=2)
        group_on_other_version = m.Group.objects.create(name="Old group", source_version=other_version)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form with group from a non-default version",
                "period_type": "MONTH",
                "periods_before_allowed": 1,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id],
                "org_unit_group_ids": [group_on_other_version.id],
            },
            format="json",
        )
        res_data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(
            res_data, "org_unit_group_ids", f'Invalid pk "{group_on_other_version.id}" - object does not exist.'
        )

    def test_forms_patch_org_unit_groups_from_other_account(self):
        """PATCH /forms/<form_id> with only org_unit_group_ids cannot attach a group from outside the account"""

        self.client.force_authenticate(self.form_manager)
        response = self.client.patch(
            f"/api/forms/{self.form_1.id}/",
            data={"org_unit_group_ids": [self.unrelated_group.id]},
            format="json",
        )
        res_data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(res_data, "org_unit_group_ids")
        self.form_1.refresh_from_db()
        self.assertEqual(0, self.form_1.org_unit_groups.count())

    def test_forms_update_org_unit_groups_ok(self):
        """PUT /forms/<form_id>: add then remove org unit groups"""

        self.client.force_authenticate(self.form_manager)
        data = {
            "name": "test form 1 (updated)",
            "period_type": None,
            "periods_before_allowed": 0,
            "periods_after_allowed": 0,
            "project_ids": [self.project_1.id],
            "org_unit_type_ids": [self.jedi_council.id],
            "org_unit_group_ids": [self.health_facilities_group.id, self.empty_group.id],
        }
        response = self.client.put(f"/api/forms/{self.form_1.id}/", data=data, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.form_1.refresh_from_db()
        self.assertEqual(2, self.form_1.org_unit_groups.count())

        data["org_unit_group_ids"] = []
        response = self.client.put(f"/api/forms/{self.form_1.id}/", data=data, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.form_1.refresh_from_db()
        self.assertEqual(0, self.form_1.org_unit_groups.count())

    def test_forms_create_ok_without_period_type(self):
        """POST /forms/ happy path without period type"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form 1",
                "period_type": None,
                "periods_before_allowed": 0,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id, self.jedi_academy.id],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

        response_data = response.json()
        self.assertValidFormData(response_data)
        form = m.Form.objects.get(pk=response_data["id"])
        self.assertEqual(1, form.projects.count())
        self.assertEqual(2, form.org_unit_types.count())

    def test_forms_create_not_ok_with_period_type_and_wrong_period_before_and_after(self):
        """POST /forms/ with wrong period before and after"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form 1",
                "period_type": "MONTH",
                "periods_before_allowed": 0,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id, self.jedi_academy.id],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

        response_data = response.json()
        self.assertEqual(
            response_data["periods_allowed"][0],
            "periods_before_allowed + periods_after_allowed should be greater than or equal to 1",
        )

    def test_forms_create_ok_extended(self):
        """POST /forms/ happy path (more fields)"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form 2",
                "period_type": "QUARTER",
                "device_field": "deviceid",
                "location_field": "position",
                "single_per_period": True,
                "periods_before_allowed": 2,
                "periods_after_allowed": 10,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id, self.jedi_academy.id],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

        response_data = response.json()
        self.assertValidFormData(response_data)
        self.assertHasField(response_data, "location_field", str)
        self.assertHasField(response_data, "device_field", str)
        self.assertEqual(response_data["periods_before_allowed"], 2)
        self.assertEqual(response_data["periods_after_allowed"], 10)

    def test_forms_create_without_auth(self):
        """POST /forms/ without auth: 401"""

        response = self.client.post("/api/forms/", data={"name": "test form"}, format="json")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_forms_create_wrong_permission(self):
        """POST /forms/ with auth but not the proper permission: 403"""

        self.client.force_authenticate(self.iron_man)
        response = self.client.post("/api/forms/", data={"name": "test form"}, format="json")
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_forms_create_invalid_1(self):
        """POST /forms/ with a lot of missing/invalid data"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/", data={"period_type": "LOL", "single_per_period": "Oui"}, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

        response_data = response.json()
        self.assertHasError(response.json(), "name")
        self.assertHasError(response_data, "period_type")
        self.assertHasError(response_data, "single_per_period")
        self.assertHasError(response_data, "project_ids")
        self.assertHasError(response_data, "org_unit_type_ids")

    def test_forms_create_invalid_2(self):
        """POST /forms/ specific check for allow_empty"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post("/api/forms/", data={"project_ids": []}, format="json")
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

        response_data = response.json()
        self.assertHasError(response_data, "project_ids")

    def test_forms_create_invalid_3(self):
        """POST /forms/ with wrong values for None period type"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form 2",
                "period_type": None,
                "single_per_period": True,
                "periods_before_allowed": 3,
                "periods_after_allowed": 3,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id, self.jedi_academy.id],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

        response_data = response.json()
        self.assertHasError(response_data, "periods_before_allowed")
        self.assertHasError(response_data, "periods_after_allowed")

    def test_forms_create_wrong_project(self):
        """POST /forms/ - user has no access to the project"""

        self.client.force_authenticate(self.raccoon)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form",
                "form_id": "test_001",
                "period_type": "MONTH",
                "single_per_period": False,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(response.json(), "project_ids", "Invalid project ids")

    def test_forms_create_wrong_org_unit_types(self):
        """POST /forms/ - mismatch between project and org unit types"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "another test form",
                "form_id": "test_002",
                "period_type": "MONTH",
                "single_per_period": False,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.sith_guild.id],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(response.json(), "org_unit_type_ids", "Invalid org unit type ids")

    def test_forms_update_ok(self):
        """PUT /forms/<form_id>: happy path (validation is already covered by create tests)"""

        """POST /forms/ happy path"""
        # setting promptness_grace_period_days to a positive int to test that it is correctly updated to 0
        self.form_1.promptness_grace_period_days = 5
        self.form_1.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.put(
            f"/api/forms/{self.form_1.id}/",
            data={
                "name": "test form 1 (updated)",
                "period_type": "QUARTER",
                "pperiods_before_allowed": "0",
                "periods_after_allowed": "1",
                "single_per_period": True,
                "device_field": "deviceid",
                "location_field": "location",
                "project_ids": [self.project_1.id, self.project_2.id],
                "org_unit_type_ids": [self.jedi_council.id],
                "promptness_grace_period_days": 0,
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_data = response.json()
        self.assertValidFormData(response_data)
        self.assertEqual(response_data["name"], "test form 1 (updated)")
        self.assertEqual(response_data["period_type"], "QUARTER")
        self.assertTrue(response_data["single_per_period"])
        self.assertEqual(response_data["device_field"], "deviceid")
        self.assertEqual(response_data["location_field"], "location")

        form = m.Form.objects.get(pk=response_data["id"])
        self.assertEqual(2, form.projects.count())
        self.assertEqual(1, form.org_unit_types.count())
        self.assertEqual(form.promptness_grace_period_days, 0)

    def test_forms_create_with_promptness_grace_period_days(self):
        """POST /forms/ with a grace period for the promptness stats"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form with grace period",
                "period_type": "MONTH",
                "periods_before_allowed": 1,
                "periods_after_allowed": 0,
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id],
                "promptness_grace_period_days": 10,
            },
            format="json",
        )
        response_data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        form = m.Form.objects.get(pk=response_data["id"])
        self.assertEqual(form.promptness_grace_period_days, 10)

    def test_forms_create_with_promptness_grace_period_days_no_period_type(self):
        """POST /forms/ with a grace period for the promptness stats but without a period type"""

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            "/api/forms/",
            data={
                "name": "test form with grace period",
                "project_ids": [self.project_1.id],
                "org_unit_type_ids": [self.jedi_council.id],
                "period_type": None,
                "periods_before_allowed": 0,
                "periods_after_allowed": 0,
                "promptness_grace_period_days": 10,
            },
            format="json",
        )
        response_data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("promptness_grace_period_days", response_data)
        self.assertIn(
            "Should not be set when period type is not specified", response_data["promptness_grace_period_days"]
        )

    def test_forms_patch_promptness_grace_period_days_to_null(self):
        """PATCH /forms/<form_id>: the grace period can be removed"""
        self.form_1.promptness_grace_period_days = 5
        self.form_1.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/forms/{self.form_1.id}/", data={"promptness_grace_period_days": None}, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.form_1.refresh_from_db()
        self.assertIsNone(self.form_1.promptness_grace_period_days)

    def test_forms_patch_negative_promptness_grace_period_days(self):
        """PATCH /forms/<form_id>: a negative grace period is rejected"""
        self.form_1.promptness_grace_period_days = 5
        self.form_1.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/forms/{self.form_1.id}/", data={"promptness_grace_period_days": -1}, format="json"
        )
        response_data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(
            response_data, "promptness_grace_period_days", "Ensure this value is greater than or equal to 0."
        )
        self.form_1.refresh_from_db()
        self.assertEqual(self.form_1.promptness_grace_period_days, 5)

    def test_forms_patch_too_large_promptness_grace_period_days(self):
        """PATCH /forms/<form_id>: the grace period must fit in a `PositiveSmallIntegerField`"""
        self.form_1.promptness_grace_period_days = 5
        self.form_1.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/forms/{self.form_1.id}/", data={"promptness_grace_period_days": 32768}, format="json"
        )
        response_data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertHasError(
            response_data, "promptness_grace_period_days", "Ensure this value is less than or equal to 32767."
        )
        self.form_1.refresh_from_db()
        self.assertEqual(self.form_1.promptness_grace_period_days, 5)

    def test_forms_patch_without_promptness_grace_period_days_keeps_it(self):
        """PATCH /forms/<form_id>: a client that doesn't send the grace period doesn't change it"""
        self.form_1.promptness_grace_period_days = 5
        self.form_1.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(f"/api/forms/{self.form_1.id}/", data={"name": "renamed form"}, format="json")
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_data["name"], "renamed form")
        self.form_1.refresh_from_db()
        self.assertEqual(self.form_1.promptness_grace_period_days, 5)

    def test_forms_destroy_ok(self):
        """DELETE /forms/<form_id> happy path"""

        self.client.force_authenticate(self.yoda)
        response = self.client.delete(f"/api/forms/{self.form_1.id}/", format="json")
        self.assertJSONResponse(response, status.HTTP_204_NO_CONTENT)

        self.assertIsNotNone(Form.objects_only_deleted.get(pk=self.form_1.id))
        self.assertFalse(Form.objects.filter(pk=self.form_1.id).exists())

    def test_forms_destroy_with_instances(self):
        """DELETE /forms/<form_id> form has instance: cannot be deleted"""

        self.client.force_authenticate(self.yoda)
        response = self.client.delete(f"/api/forms/{self.form_2.id}/", format="json")
        self.assertJSONResponse(response, status.HTTP_204_NO_CONTENT)

    def test_forms_can_restore_deleted_form(self):
        """PATCH /forms/<form_id>/?only_deleted=1"""
        self.form_1.delete()

        self.assertIsNotNone(Form.objects_only_deleted.get(pk=self.form_1.id))
        self.assertFalse(Form.objects.filter(pk=self.form_1.id).exists())

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/forms/{self.form_1.id}/?only_deleted=1",
            format="json",
            headers={"accept": "application/json"},
            data={
                "deleted_at": None,
            },
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertIsNotNone(Form.objects.get(pk=self.form_1.id))
        self.assertFalse(Form.objects_only_deleted.filter(pk=self.form_1.id).exists())

    def test_forms_destroy_wrong_auth(self):
        """DELETE /forms/<form_id> with user that cannot access form -> 404"""

        self.client.force_authenticate(self.raccoon)
        response = self.client.delete(f"/api/forms/{self.form_1.id}/", format="json")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_forms_destroy_no_auth(self):
        """DELETE /forms/<form_id> without auth -> 401"""

        response = self.client.delete(f"/api/forms/{self.form_1.id}/", format="json")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    # noinspection DuplicatedCode
    def assertValidFormListData(self, list_data: typing.Mapping, expected_length: int, paginated: bool = False):
        self.assertValidListData(
            list_data=list_data, expected_length=expected_length, results_key="forms", paginated=paginated
        )

        for form_data in list_data["forms"]:
            self.assertValidFormData(form_data)

    # noinspection DuplicatedCode
    def assertValidFormData(self, form_data: typing.Mapping):
        self.assertHasField(form_data, "id", int)
        self.assertHasField(form_data, "name", str)
        self.assertHasField(form_data, "periods_before_allowed", int)
        self.assertHasField(form_data, "periods_after_allowed", int)
        self.assertHasField(form_data, "created_at", float)
        self.assertHasField(form_data, "updated_at", float)

    # noinspection DuplicatedCode
    def assertValidFullFormData(self, form_data: typing.Mapping):
        self.assertValidFormData(form_data)

        self.assertHasField(form_data, "device_field", str)
        self.assertHasField(form_data, "location_field", str)
        self.assertHasField(form_data, "form_id", str)
        self.assertHasField(form_data, "period_type", str)
        self.assertHasField(form_data, "single_per_period", bool)
        self.assertHasField(form_data, "org_unit_types", list)
        self.assertHasField(form_data, "projects", list)
        self.assertHasField(form_data, "instances_count", int)
        self.assertHasField(form_data, "instance_updated_at", float)
        self.assertHasField(form_data, "promptness_grace_period_days", int, optional=True)

        for org_unit_type_data in form_data["org_unit_types"]:
            self.assertIsInstance(org_unit_type_data, dict)
            self.assertHasField(org_unit_type_data, "id", int)

        for project_data in form_data["projects"]:
            self.assertIsInstance(project_data, dict)
            self.assertHasField(project_data, "id", int)

        self.assertHasField(form_data, "instance_updated_at", float)
        self.assertHasField(form_data, "instances_count", int)
        self.assertHasField(form_data, "latest_form_version", dict)
        self.assertHasField(form_data["latest_form_version"], "id", int)
        self.assertHasField(form_data["latest_form_version"], "version_id", str)
        self.assertHasField(form_data["latest_form_version"], "file", str)
        self.assertHasField(form_data["latest_form_version"], "created_at", float)
        self.assertHasField(form_data["latest_form_version"], "updated_at", float)

    def test_forms_list_mission(self):
        """GET /forms/ web app happy path: we expect two results"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)

        form_1 = self.form_1
        form_2 = self.form_2

        mission_1 = m.MissionForm.objects.create(
            name="Mission 1",
            account=self.account,
        )
        m.MissionFormThroughForm.objects.create(
            mission_form=mission_1,
            form=form_1,
            min_cardinality=1,
            max_cardinality=1,
        )

        mission_2 = m.MissionOrgUnitType.objects.create(
            name="Mission 1", account=self.account, org_unit_type=self.jedi_council
        )
        m.MissionFormThroughForm.objects.create(
            mission_form=mission_2,
            form=form_1,
            min_cardinality=1,
            max_cardinality=1,
        )

        entity_type = m.EntityType.objects.create(name="Entity Type")
        mission_3 = m.MissionEntityType.objects.create(name="Mission 1", account=self.account, entity_type=entity_type)
        m.MissionFormThroughForm.objects.create(
            mission_form=mission_3,
            form=form_1,
            min_cardinality=1,
            max_cardinality=1,
        )
        # it should return only form_1
        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            "/api/forms/", {"mission": mission_1.id}, headers={"Content-Type": "application/json"}
        )
        self.assertJSONResponse(response, 200)
        self.assertValidFormListData(response.json(), 1)
        self.assertEqual(response.json()["forms"][0]["name"], form_1.name)

        response = self.client.get(
            "/api/forms/", {"mission": mission_2.id}, headers={"Content-Type": "application/json"}
        )
        self.assertJSONResponse(response, 200)
        self.assertValidFormListData(response.json(), 1)
        self.assertEqual(response.json()["forms"][0]["name"], form_1.name)

        response = self.client.get(
            "/api/forms/", {"mission": mission_3.id}, headers={"Content-Type": "application/json"}
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 1)
        self.assertEqual(response.json()["forms"][0]["name"], form_1.name)

        # it should return form_1 and form_2
        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)
        self.assertEqual(response.json()["forms"][0]["name"], form_2.name)
        self.assertEqual(response.json()["forms"][1]["name"], form_1.name)

        mission_4 = m.MissionForm.objects.create(
            name="Mission 2",
            account=self.account,
        )
        # it should return none of the forms
        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            "/api/forms/", {"mission": mission_4.id}, headers={"Content-Type": "application/json"}
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 0)

    def test_instance_not_in_same_project_are_not_counted(self):
        """
        This test ensure that the instance count on list form is not multiplied by the number of projects with
        instances linked to the same form.
        """

        self.client.force_authenticate(self.yoda)
        self.yoda.iaso_profile.org_units.set(OrgUnit.objects.all())

        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)
        self.assertEqual(0, response.json()["forms"][1]["instances_count"])

        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as instance_file:
            instance_1 = Instance.objects.create(
                form=self.form_2,
                period="202001",
                org_unit=self.jedi_council_corruscant,
                project=self.project_2,
            )
            instance_1.file.save("hydroponics_test_upload.xml", File(instance_file))
            instance_2 = Instance.objects.create(
                form=self.form_2,
                period="202001",
                org_unit=self.jedi_council_corruscant,
                project=self.project_3,
            )
            instance_2.file.save("hydroponics_test_upload.xml", File(instance_file))

        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidFormListData(response.json(), 2)
        self.assertEqual(response.json()["forms"][0]["instances_count"], 2)

    def test_instance_count_computation_removed_when_not_requested(self):
        """
        Test that instance_count computation is removed when not in requested fields.
        This test verifies the optimization added in iaso/api/forms.py:299-311.
        """
        self.client.force_authenticate(self.yoda)

        # Test with specific fields that don't include instances_count or :all
        response = self.client.get(
            "/api/forms/",
            data={"fields": ",".join(["id", "name", "form_id"])},
            headers={"Content-Type": "application/json"},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        # The response should not include instances_count field when not requested
        for form_data in response.json()["forms"]:
            self.assertNotIn("instances_count", form_data)

        # Test that instances_count is included when explicitly requested
        response = self.client.get(
            "/api/forms/",
            data={"fields": ",".join(["id", "name", "instances_count"])},
            headers={"Content-Type": "application/json"},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        for form_data in response.json()["forms"]:
            self.assertIn("instances_count", form_data)

        # Test that instances_count is included when no fields parameter is provided (default behavior)
        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)

        for form_data in response.json()["forms"]:
            self.assertIn("instances_count", form_data)

    def test_forms_list_no_duplicates_when_linked_to_multiple_projects(self):
        """
        Ensure that a form linked to multiple projects appears only once in the forms list API response.
        """
        self.client.force_authenticate(self.yoda)
        # Link form_1 to both project_1 and project_2
        self.project_2.forms.add(self.form_1)
        self.project_2.save()

        response = self.client.get("/api/forms/", headers={"Content-Type": "application/json"})
        self.assertJSONResponse(response, status.HTTP_200_OK)
        form_ids = [form["id"] for form in response.json()["forms"]]
        # Assert that each form id appears only once
        self.assertEqual(len(form_ids), len(set(form_ids)), "Duplicate forms found in API response!")

    def test_forms_list_has_attachments_only_when_requested(self):
        """
        Ensure has_attachments is only returned when explicitly requested and uses the
        annotated value from the queryset.
        """
        FormAttachment.objects.create(
            form=self.form_1,
            name="media.png",
            file=self.create_file_mock(name="media.png"),
            md5="0" * 32,
        )

        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            "/api/forms/", data={"fields": ",".join(["id", "name"])}, headers={"Content-Type": "application/json"}
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        for form_data in response.json()["forms"]:
            self.assertNotIn("has_attachments", form_data)

        response = self.client.get(
            "/api/forms/",
            data={"fields": ",".join(["id", "name", "has_attachments"])},
            headers={"Content-Type": "application/json"},
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertTrue(self.find_forms_data_for(response, self.form_1)["has_attachments"])
        self.assertFalse(self.find_forms_data_for(response, self.form_2)["has_attachments"])

    def test_form_serializer_uses_annotation_for_has_attachments(self):
        """
        The serializer should use the annotated has_attachments flag without issuing
        extra database queries.
        """
        FormAttachment.objects.create(
            form=self.form_1,
            name="media-annotated.png",
            file=self.create_file_mock(name="media-annotated.png"),
            md5="f" * 32,
        )

        annotated_form = (
            Form.objects.filter(pk=self.form_1.pk)
            .annotate(has_attachments=Exists(FormAttachment.objects.filter(form_id=OuterRef("pk"))))
            .get()
        )

        api_request = Request(
            APIRequestFactory().get("/api/forms/", data={"fields": ",".join(["id", "has_attachments"])})
        )
        api_request.user = self.yoda

        with self.assertNumQueries(0):
            serializer = FormSerializer(annotated_form, context={"request": api_request})
            self.assertTrue(serializer.data["has_attachments"])

    def test_form_details_query_optimization(self):
        """
        Ensure that the form details API endpoint does not perform unnecessary queries
        when fetching a form with possible_fields. Specifically, it should not perform a "max/count on instances".
        """
        self.client.force_authenticate(self.yoda)

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(
                f"/api/forms/{self.form_1.id}/?fields=possible_fields", headers={"Content-Type": "application/json"}
            )
            self.assertJSONResponse(response, status.HTTP_200_OK)

        # Ensure none of the executed SQL queries contain the heavy computations
        for q in ctx.captured_queries:
            sql = q["sql"].lower()
            self.assertNotIn(MAX_QUERY_INSTANCE_UPDATED_AT, sql, f"Found unexpected query: {sql}")
            self.assertNotIn(COUNT_QUERY_INSTANCE, sql, f"Found unexpected query: {sql}")

        # get_queryset now prefetches only what the requested fields serialize, so asking
        # for possible_fields alone skips the projects / org_unit_types / latest_version
        self.assertLessEqual(len(ctx.captured_queries), 9)

    def test_form_details_full_details(self):
        self.client.force_authenticate(self.yoda)

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(f"/api/forms/{self.form_1.id}/", headers={"Content-Type": "application/json"})
            self.assertJSONResponse(response, status.HTTP_200_OK)

        at_least_one_query_with_max_and_count = False
        for q in ctx.captured_queries:
            sql = q["sql"].lower()
            # induced by field instance_count
            if MAX_QUERY_INSTANCE_UPDATED_AT in sql:
                at_least_one_query_with_max_and_count = True
            # induced by field last_submission_date
            if COUNT_QUERY_INSTANCE in sql:
                at_least_one_query_with_max_and_count = True

        self.assertTrue(at_least_one_query_with_max_and_count)
        self.assertEqual(len(ctx.captured_queries), 11)
