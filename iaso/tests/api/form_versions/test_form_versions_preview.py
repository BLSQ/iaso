"""
Tests for POST /api/formversions/preview/

Fixtures used
-------------
form_preview_diff_v1.xlsx  (form_id=test_preview_diff, version=2020010101)
    full_name  (text)
    age        (integer)
    birth_date (date)
    instanceID (calculate)   ← auto-added by pyxform

form_preview_diff_v2.xlsx  (form_id=test_preview_diff, version=2020010102)
    full_name    (text)       ← unchanged
    age          (text)       ← type changed: integer → text
    phone_number (text)       ← added
    instanceID   (calculate)  ← unchanged

Expected diff v1 → v2:
    removed:  birth_date
    added:    phone_number
    modified: age (integer → text)
"""

import io
import tempfile

from collections import Counter
from unittest import mock

import openpyxl

from django.core.files import File
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from iaso import models as m
from iaso.api.form_versions.configuration_impacts.common import ConfigurationImpact, ConfigurationImpactKind
from iaso.api.form_versions.configuration_impacts.forms_impacts import forms_impacts
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION
from iaso.test import APITestCase, SwaggerTestCaseMixin


PREVIEW_URL = "/api/formversions/preview/"
FIXTURE_V1 = "iaso/tests/fixtures/form_preview/form_preview_diff_v1.xlsx"
FIXTURE_V2 = "iaso/tests/fixtures/form_preview/form_preview_diff_v2.xlsx"
INVALID_XLS = "iaso/tests/fixtures/odk_form_blatantly_invalid.xlsx"


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class FormVersionPreviewAPITestCase(SwaggerTestCaseMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        star_wars = m.Account.objects.create(name="Star Wars")
        dc = m.Account.objects.create(name="DC Comics")

        sw_source = m.DataSource.objects.create(name="SW Source", organization=star_wars.organization)
        sw_version = m.SourceVersion.objects.create(data_source=sw_source, number=1)
        star_wars.default_version = sw_version
        star_wars.save()

        cls.yoda = cls.create_user_with_profile(username="yoda", account=star_wars, permissions=[CORE_FORMS_PERMISSION])
        cls.batman = cls.create_user_with_profile(username="batman", account=dc, permissions=[CORE_FORMS_PERMISSION])
        cls.clark_kent = cls.create_user_with_profile(username="clark_kent", account=star_wars)

        project = m.Project.objects.create(name="SW Project", app_id="sw.project", account=star_wars)

        # Form with no existing versions — used to test the "no baseline" path.
        cls.form_empty = m.Form.objects.create(name="Empty Form")
        project.forms.set([cls.form_empty])

        # Form with v1 already saved — used to test the diff against a known baseline.
        cls.form_with_version = m.Form.objects.create(name="Form With Version", form_id="test_preview_diff")
        project.forms.add(cls.form_with_version)

        file_mock = mock.MagicMock(spec=File)
        file_mock.name = "test.xml"
        with open(FIXTURE_V1, "rb") as xls_file:
            cls.form_with_version.form_versions.create(
                file=file_mock,
                xls_file=UploadedFile(xls_file),
                version_id="2020010101",
            )

        # Form assigned to two projects in the same account — used to test IA-5214.
        second_project = m.Project.objects.create(name="SW Project 2", app_id="sw.project2", account=star_wars)
        cls.form_two_projects = m.Form.objects.create(name="Form Two Projects", form_id="test_preview_two_projects")
        project.forms.add(cls.form_two_projects)
        second_project.forms.add(cls.form_two_projects)

    def setUp(self):
        default_storage._root._children.clear()
        super().setUp()

    # -------------------------------------------------------------------------
    # Authentication and permission
    # -------------------------------------------------------------------------

    def test_preview_unauthenticated(self):
        """No credentials → 401."""
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_preview_no_form_permission(self):
        """Authenticated user without CORE_FORMS_PERMISSION → 403."""
        self.client.force_authenticate(self.clark_kent)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_preview_wrong_account(self):
        """User from a different account cannot access the form → 400 (serializer ValidationError)."""
        self.client.force_authenticate(self.batman)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

    # -------------------------------------------------------------------------
    # Input validation
    # -------------------------------------------------------------------------

    def test_preview_form_not_found(self):
        """Non-existent form_id → 400 (PrimaryKeyRelatedField raises ValidationError)."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": 99999, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

    def test_preview_missing_form_id(self):
        """Request without form_id → 400."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

    def test_preview_missing_xls_file(self):
        """Request without xls_file → 400."""
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            PREVIEW_URL,
            data={"form_id": self.form_with_version.id},
            format="multipart",
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

    def test_preview_invalid_xls(self):
        """Structurally invalid XLS → 400 with an xls_file error key.

        Depending on where parsing fails the error appears under either
        'xls_file_validation_errors' (validator pass) or 'xls_file' (parse
        pass), both are acceptable 400 responses.
        """
        self.client.force_authenticate(self.yoda)
        with open(INVALID_XLS, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertTrue(
            "xls_file_validation_errors" in data or "xls_file" in data,
            f"Expected an xls_file error key in response, got: {data}",
        )

    def test_preview_bad_parameters_column_returns_descriptive_error(self):
        """XLS with a malformed 'parameters' column → 400 with a message that names the column."""
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "survey"
        ws.append(["type", "name ", "label", "parameters"])
        ws.append(["range", "amount", "What is the age?", "nd_period"])
        buf = io.BytesIO()
        wb.save(buf)
        xls_file = SimpleUploadedFile(
            "form.xlsx",
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            PREVIEW_URL,
            data={"form_id": self.form_with_version.id, "xls_file": xls_file},
            format="multipart",
        )
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("xls_file_validation_errors", data)
        error_messages = [e["message"] for e in data["xls_file_validation_errors"]]
        self.assertTrue(
            any("parameters" in msg and "nd_period" in msg for msg in error_messages),
            f"Expected a 'parameters' column error in: {error_messages}",
        )

    # -------------------------------------------------------------------------
    # Diff content — no baseline
    # -------------------------------------------------------------------------

    def test_preview_no_previous_version(self):
        """Form with no prior version → empty diff, previous_version_id is None."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V1, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_empty.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertResponseCompliantToSwagger(data, "FormVersionDiff")
        self.assertIsNone(data["previous_version_id"])
        self.assertEqual(data["removed_questions"], [])
        self.assertEqual(data["added_questions"], [])
        self.assertEqual(data["modified_questions"], [])
        self.assertEqual(data["configuration_impacts"], [])

    # -------------------------------------------------------------------------
    # Diff content — v1 → v2
    # -------------------------------------------------------------------------

    def test_preview_reports_previous_version_id(self):
        """Response includes the version_id of the latest saved version."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(data["previous_version_id"], "2020010101")

    def test_preview_removed_question(self):
        """birth_date is in v1 but absent from v2 → appears in removed_questions."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        removed_names = {q["name"] for q in data["removed_questions"]}
        self.assertIn("birth_date", removed_names)

    def test_preview_added_question(self):
        """phone_number is in v2 but absent from v1 → appears in added_questions."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        added_names = {q["name"] for q in data["added_questions"]}
        self.assertIn("phone_number", added_names)

    def test_preview_modified_question_type(self):
        """age is integer in v1 and text in v2 → appears in modified_questions with correct types."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        modified_by_name = {q["name"]: q for q in data["modified_questions"]}
        self.assertIn("age", modified_by_name)
        self.assertEqual(modified_by_name["age"]["old_type"], "integer")
        self.assertEqual(modified_by_name["age"]["new_type"], "text")

    def test_preview_workflow_impacts(self):
        """The entity workflows reading the removed (birth_date) or retyped (age) questions."""
        account = self.yoda.iaso_profile.account
        entity_type = m.EntityType.objects.create(
            name="Patients", reference_form=self.form_with_version, account=account
        )
        version = m.WorkflowVersion.objects.create(
            workflow=m.Workflow.objects.create(entity_type=entity_type), name="Follow-ups", status="PUBLISHED"
        )
        m.WorkflowFollowup.objects.create(workflow_version=version, order=2, condition={">": [{"var": "age"}, 5]})
        visit = m.Form.objects.create(name="Visit")
        m.WorkflowChange.objects.create(
            workflow_version=version, form=visit, mapping={"dob": "birth_date", "name": "full_name"}
        )
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertResponseCompliantToSwagger(data, "FormVersionDiff")
        common = {
            "target_id": version.id,
            "target_name": "Patients / Follow-ups (PUBLISHED)",
            "entity_type_id": entity_type.id,
        }
        self.assertEqual(
            data["configuration_impacts"],
            [
                {
                    "kind": ConfigurationImpactKind.FOLLOW_UP_CONDITION,
                    "question": "age",
                    **common,
                    "follow_up_order": 2,
                    "condition": {">": [{"var": "age"}, 5]},
                    "mapping_source": None,
                    "mapping_target": None,
                },
                # full_name is unchanged: not there
                {
                    "kind": ConfigurationImpactKind.CHANGE_MAPPING,
                    "question": "birth_date",
                    **common,
                    "follow_up_order": None,
                    "condition": None,
                    "mapping_source": "dob",
                    "mapping_target": "birth_date",
                },
            ],
        )

    def test_preview_workflow_impacts_self_mapping_listed_once(self):
        """A change of the reference form into itself mapping birth_date to birth_date: one entry, not one per side."""
        entity_type = m.EntityType.objects.create(
            name="Patients", reference_form=self.form_with_version, account=self.yoda.iaso_profile.account
        )
        version = m.WorkflowVersion.objects.create(workflow=m.Workflow.objects.create(entity_type=entity_type))
        m.WorkflowChange.objects.create(
            workflow_version=version, form=self.form_with_version, mapping={"birth_date": "birth_date"}
        )
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(
            [
                (i["kind"], i["question"], i["mapping_source"], i["mapping_target"])
                for i in data["configuration_impacts"]
            ],
            [(ConfigurationImpactKind.CHANGE_MAPPING, "birth_date", "birth_date", "birth_date")],
        )

    def _create_workflow_version_reading_age_and_birth_date(self, workflow, name, deleted_at=None):
        version = m.WorkflowVersion.objects.create(workflow=workflow, name=name, deleted_at=deleted_at)
        m.WorkflowFollowup.objects.create(workflow_version=version, order=1, condition={">": [{"var": "age"}, 5]})
        m.WorkflowChange.objects.create(
            workflow_version=version, form=m.Form.objects.create(name="Visit"), mapping={"dob": "birth_date"}
        )
        return version

    def _preview_workflow_impact_targets(self):
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        return [(i["kind"], i["question"], i["target_name"]) for i in data["configuration_impacts"]]

    def test_preview_workflow_impacts_ignore_deleted_workflow_versions(self):
        entity_type = m.EntityType.objects.create(
            name="Belgium patients", reference_form=self.form_with_version, account=self.yoda.iaso_profile.account
        )
        workflow = m.Workflow.objects.create(entity_type=entity_type)
        self._create_workflow_version_reading_age_and_birth_date(workflow, "Current")
        self._create_workflow_version_reading_age_and_birth_date(workflow, "Deleted", deleted_at=timezone.now())

        self.assertEqual(
            self._preview_workflow_impact_targets(),
            [
                (ConfigurationImpactKind.FOLLOW_UP_CONDITION, "age", "Belgium patients / Current (DRAFT)"),
                (ConfigurationImpactKind.CHANGE_MAPPING, "birth_date", "Belgium patients / Current (DRAFT)"),
            ],
        )

    def test_preview_workflow_impacts_ignore_deleted_workflows(self):
        account = self.yoda.iaso_profile.account
        belgium = m.EntityType.objects.create(
            name="Belgium patients", reference_form=self.form_with_version, account=account
        )
        self._create_workflow_version_reading_age_and_birth_date(
            m.Workflow.objects.create(entity_type=belgium), "Current"
        )
        france = m.EntityType.objects.create(
            name="France patients", reference_form=self.form_with_version, account=account
        )
        # the version itself is not deleted, only its workflow
        self._create_workflow_version_reading_age_and_birth_date(
            m.Workflow.objects.create(entity_type=france, deleted_at=timezone.now()), "Current"
        )

        self.assertEqual(
            self._preview_workflow_impact_targets(),
            [
                (ConfigurationImpactKind.FOLLOW_UP_CONDITION, "age", "Belgium patients / Current (DRAFT)"),
                (ConfigurationImpactKind.CHANGE_MAPPING, "birth_date", "Belgium patients / Current (DRAFT)"),
            ],
        )

    def test_preview_configuration_impacts(self):
        """The form's fields, predefined filters, entity types and stock rules reading the removed (birth_date) or
        retyped (age) questions - not the unchanged full_name, nor a deleted stock rules version."""
        account = self.yoda.iaso_profile.account
        form = self.form_with_version
        form.location_field = "birth_date"
        form.device_field = "full_name"
        form.correlation_field = "age"
        form.label_keys = ["full_name", "birth_date"]
        form.save()
        predefined_filter = m.FormPredefinedFilter.objects.create(
            form=form, name="Toddlers", short_name="toddlers", json_logic={"<": [{"var": "age"}, 3]}
        )
        entity_type = m.EntityType.objects.create(
            name="Patients",
            reference_form=form,
            account=account,
            fields_list_view=["full_name", "age"],
            fields_detail_info_view=["birth_date", "age"],
            fields_duplicate_search=["full_name", "age"],
        )
        sku = m.StockKeepingUnit.objects.create(name="Vaccine", short_name="vac", account=account)
        rules_version = m.StockRulesVersion.objects.create(account=account, name="2026 rules")
        m.StockItemRule.objects.create(version=rules_version, sku=sku, form=form, question="age")
        m.StockItemRule.objects.create(version=rules_version, sku=sku, form=form, question="full_name")
        deleted_version = m.StockRulesVersion.objects.create(account=account, name="Old", deleted_at=timezone.now())
        m.StockItemRule.objects.create(version=deleted_version, sku=sku, form=form, question="age")
        data_source = m.DataSource.objects.create(name="DHIS2", organization=account.organization)
        aggregate = m.MappingVersion.objects.create(
            form_version=form.form_versions.get(),
            name="v1",
            mapping=m.Mapping.objects.create(form=form, data_source=data_source, name="HMIS", mapping_type="AGGREGATE"),
            json={"question_mappings": {"birth_date": {"id": "de1"}, "full_name": {"id": "de2"}}},
        )
        derived = m.MappingVersion.objects.create(
            form_version=form.form_versions.get(),
            name="v1 stats",
            mapping=m.Mapping.objects.create(form=form, data_source=data_source, name="Stats", mapping_type="DERIVED"),
            json={
                "aggregations": [
                    {"id": "a1", "questionName": "age", "where": [{"questionName": "birth_date", "operator": "gt"}]}
                ]
            },
        )
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": form.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertResponseCompliantToSwagger(data, "FormVersionDiff")
        self.assertEqual(
            [(i["kind"], i["question"], i["target_id"], i["target_name"]) for i in data["configuration_impacts"]],
            [
                (ConfigurationImpactKind.LOCATION_FIELD, "birth_date", form.id, "Form With Version"),
                (ConfigurationImpactKind.CORRELATION_FIELD, "age", form.id, "Form With Version"),
                (ConfigurationImpactKind.LABEL_KEY, "birth_date", form.id, "Form With Version"),
                (ConfigurationImpactKind.PREDEFINED_FILTER, "age", predefined_filter.id, "Toddlers"),
                (ConfigurationImpactKind.ENTITY_TYPE_LIST_FIELD, "age", entity_type.id, "Patients"),
                (ConfigurationImpactKind.ENTITY_TYPE_DETAIL_FIELD, "age", entity_type.id, "Patients"),
                (ConfigurationImpactKind.ENTITY_TYPE_DETAIL_FIELD, "birth_date", entity_type.id, "Patients"),
                (ConfigurationImpactKind.ENTITY_TYPE_DUPLICATE_FIELD, "age", entity_type.id, "Patients"),
                (ConfigurationImpactKind.STOCK_RULE, "age", rules_version.id, "2026 rules / Vaccine"),
                (ConfigurationImpactKind.DHIS2_MAPPING, "birth_date", aggregate.id, "HMIS (AGGREGATE)"),
                # age is retyped, not removed: still mapped
                (ConfigurationImpactKind.DHIS2_MAPPING, "birth_date", derived.id, "Stats (DERIVED)"),
            ],
        )
        # only the predefined filter carries its JsonLogic, and none of these is a workflow's (no entity type)
        self.assertEqual(
            [(i["kind"], i["condition"]) for i in data["configuration_impacts"] if i["condition"] is not None],
            [(ConfigurationImpactKind.PREDEFINED_FILTER, {"<": [{"var": "age"}, 3]})],
        )
        self.assertTrue(all(i["entity_type_id"] is None for i in data["configuration_impacts"]))

    def test_preview_configuration_impacts_of_other_forms_ignored(self):
        """Another form's configuration reading questions of the same names (age, birth_date) is not listed."""
        account = self.yoda.iaso_profile.account
        other_form = m.Form.objects.create(name="France form")
        m.FormPredefinedFilter.objects.create(
            form=other_form, name="Toddlers", short_name="toddlers", json_logic={"<": [{"var": "age"}, 3]}
        )
        entity_type = m.EntityType.objects.create(
            name="France patients", reference_form=other_form, account=account, fields_list_view=["age"]
        )
        sku = m.StockKeepingUnit.objects.create(name="Vaccine", short_name="vac", account=account)
        rules_version = m.StockRulesVersion.objects.create(account=account, name="2026 rules")
        m.StockItemRule.objects.create(version=rules_version, sku=sku, form=other_form, question="age")
        m.MappingVersion.objects.create(
            form_version=m.FormVersion.objects.create(form=other_form, version_id="1"),
            name="v1",
            mapping=m.Mapping.objects.create(
                form=other_form,
                data_source=m.DataSource.objects.create(name="DHIS2", organization=account.organization),
                name="HMIS",
                mapping_type="AGGREGATE",
            ),
            json={"question_mappings": {"birth_date": {"id": "de1"}}},
        )
        version = m.WorkflowVersion.objects.create(workflow=m.Workflow.objects.create(entity_type=entity_type))
        m.WorkflowFollowup.objects.create(workflow_version=version, order=1, condition={">": [{"var": "age"}, 5]})
        m.WorkflowChange.objects.create(workflow_version=version, form=other_form, mapping={"birth_date": "birth_date"})

        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(data["configuration_impacts"], [])

    def test_preview_configuration_impacts_default_device_field(self):
        """No device question set: `deviceid` is used, removing it drops the submissions' device."""
        self.form_with_version.device_field = None
        self.form_with_version.save()
        impacts = forms_impacts(
            self.form_with_version.form_versions.get(),
            removed_question_names={"deviceid"},
            modified_question_names={"age"},
        )
        self.assertEqual(
            impacts,
            [
                ConfigurationImpact(
                    ConfigurationImpactKind.DEVICE_FIELD,
                    "deviceid",
                    self.form_with_version.id,
                    self.form_with_version.name,
                )
            ],
        )

    def test_preview_unchanged_questions_absent_from_diff(self):
        """full_name and instanceID are identical in v1 and v2 → absent from all diff lists."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        all_diff_names = (
            {q["name"] for q in data["removed_questions"]}
            | {q["name"] for q in data["added_questions"]}
            | {q["name"] for q in data["modified_questions"]}
        )
        self.assertNotIn("full_name", all_diff_names)
        self.assertNotIn("instanceID", all_diff_names)

    def test_preview_combined_diff_counts(self):
        """v2 vs v1 produces exactly 1 removed, 1 added, 1 modified question."""
        self.client.force_authenticate(self.yoda)
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(data["removed_questions"]), 1, data["removed_questions"])
        self.assertEqual(len(data["added_questions"]), 1, data["added_questions"])
        self.assertEqual(len(data["modified_questions"]), 1, data["modified_questions"])

    def test_preview_does_not_create_form_version(self):
        """Calling preview must not persist a new FormVersion in the database."""
        self.client.force_authenticate(self.yoda)
        count_before = self.form_with_version.form_versions.count()
        with open(FIXTURE_V2, "rb") as xls_file:
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.form_with_version.form_versions.count(), count_before)

    def test_preview_query_count(self):
        """Preview endpoint should use a bounded number of database queries."""
        self.client.force_authenticate(self.yoda)
        # 2 permission queries + 1 form lookup + 1 HasFormPermission check + 1 latest version lookup + the
        # configuration reading the removed or modified questions: 1 for the form, 1 for its predefined filters, 1
        # for its entity types, 1 for the stock rules, 1 for the DHIS2 mappings, 1 for the workflows' follow-ups, 1
        # for their changes
        with open(FIXTURE_V2, "rb") as xls_file, self.assertNumQueries(12):
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_with_version.id, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_preview_query_count_with_configuration(self):
        """Same number of queries with two of each configuration reading the changed questions: no N+1."""
        account = self.yoda.iaso_profile.account
        form = self.form_with_version
        data_source = m.DataSource.objects.create(name="DHIS2", organization=account.organization)
        sku = m.StockKeepingUnit.objects.create(name="Vaccine", short_name="vac", account=account)
        for country in ("Belgium", "France"):
            m.FormPredefinedFilter.objects.create(
                form=form, name=country, short_name=country.lower(), json_logic={"<": [{"var": "age"}, 3]}
            )
            entity_type = m.EntityType.objects.create(
                name=f"{country} patients", reference_form=form, account=account, fields_list_view=["age"]
            )
            version = m.WorkflowVersion.objects.create(workflow=m.Workflow.objects.create(entity_type=entity_type))
            m.WorkflowFollowup.objects.create(workflow_version=version, order=1, condition={">": [{"var": "age"}, 5]})
            m.WorkflowChange.objects.create(
                workflow_version=version, form=m.Form.objects.create(name="Visit"), mapping={"dob": "birth_date"}
            )
            rules_version = m.StockRulesVersion.objects.create(account=account, name=f"{country} rules")
            m.StockItemRule.objects.create(version=rules_version, sku=sku, form=form, question="age")
            m.MappingVersion.objects.create(
                form_version=form.form_versions.get(),
                name=country,
                mapping=m.Mapping.objects.create(
                    form=form, data_source=data_source, name=country, mapping_type="AGGREGATE"
                ),
                json={"question_mappings": {"birth_date": {"id": "de1"}}},
            )
        self.client.force_authenticate(self.yoda)
        # the 12 queries of test_preview_query_count: one per domain whatever the number of rows
        with open(FIXTURE_V2, "rb") as xls_file, self.assertNumQueries(12):
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": form.id, "xls_file": xls_file},
                format="multipart",
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        # every configuration above was read
        self.assertEqual(
            Counter(i["kind"] for i in data["configuration_impacts"]),
            {
                ConfigurationImpactKind.PREDEFINED_FILTER: 2,
                ConfigurationImpactKind.ENTITY_TYPE_LIST_FIELD: 2,
                ConfigurationImpactKind.STOCK_RULE: 2,
                ConfigurationImpactKind.DHIS2_MAPPING: 2,
                ConfigurationImpactKind.FOLLOW_UP_CONDITION: 2,
                ConfigurationImpactKind.CHANGE_MAPPING: 2,
            },
        )

    # -------------------------------------------------------------------------
    # IA-5214 — form assigned to multiple projects
    # -------------------------------------------------------------------------

    def test_preview_form_assigned_to_two_projects_succeeds(self):
        """Preview must succeed and use a bounded number of queries when the form belongs to
        more than one project in the same account.

        Root cause: filter_for_user_and_app_id joined on projects__account and returned duplicate
        rows when a form was in multiple projects.  PrimaryKeyRelatedField.get_queryset().get(pk=…)
        then raised MultipleObjectsReturned.  The Exists-based fix avoids row inflation entirely,
        so the query count stays the same as the single-project case (5).
        """
        self.client.force_authenticate(self.yoda)
        # Same query count as the single-project case — no N+1 from multiple projects.
        with open(FIXTURE_V1, "rb") as xls_file, self.assertNumQueries(5):
            response = self.client.post(
                PREVIEW_URL,
                data={"form_id": self.form_two_projects.id, "xls_file": xls_file},
                format="multipart",
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)
