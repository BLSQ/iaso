from __future__ import annotations

from http import HTTPStatus
from unittest import mock
from uuid import uuid4

from django.core.files import File
from django.core.files.uploadedfile import UploadedFile
from rest_framework import status

import iaso.models.base as base

from beanstalk_worker.services import TestTaskService
from iaso import models as m
from iaso.api.deduplication.entity_duplicate_analyzis import AnalyzePostBodySerializer
from iaso.models.deduplication import ValidationStatus
from iaso.permissions.core_permissions import (
    CORE_ENTITIES_DUPLICATES_READ_PERMISSION,
    CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION,
    CORE_SUBMISSIONS_PII_PERMISSION,
)
from iaso.test import APITestCase


def create_form_instance(
    form: m.Form | None = None, period: str | None = None, org_unit: m.OrgUnit | None = None, **kwargs
):
    with open("iaso/tests/fixtures/test.xml", "rb") as xml_file:
        return m.Instance.objects.create(
            form=form, period=period, org_unit=org_unit, file=UploadedFile(xml_file), **kwargs
        )


def create_instance_and_entity(cls, entity_name, instance_json, form_version, orgunit=None, entity_type=None):
    if orgunit is None:
        orgunit = cls.default_orgunit

    if entity_type is None:
        entity_type = cls.default_entity_type

    tmp_inst = create_form_instance(
        form=cls.default_form,
        period="202001",
        org_unit=orgunit,
        project=cls.default_project,
        uuid=uuid4(),
    )

    instance_json["_version"] = form_version

    tmp_inst.json = instance_json
    tmp_inst.save()

    same_entity_2 = m.Entity.objects.create(
        name=entity_name,
        entity_type=entity_type,
        attributes=tmp_inst,
        account=cls.default_account,
    )
    tmp_inst.entity = same_entity_2
    tmp_inst.save()

    setattr(cls, entity_name, same_entity_2)


class EntitiesDuplicationAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        default_account = m.Account.objects.create(name="Default account")

        cls.default_account = default_account

        default_ds = m.DataSource.objects.create(name="Default Data Source")
        cls.default_ds = default_ds
        default_sv = m.SourceVersion.objects.create(data_source=default_ds, number=1)
        default_account.default_version = default_sv
        default_account.save()

        cls.default_orgunit_type = m.OrgUnitType.objects.create(
            name="Default Org Unit Type", short_name="default_ou_type"
        )

        cls.default_orgunit = m.OrgUnit.objects.create(
            name="Default Org Unit",
            source_ref="default_test_orgunit_ref",
            version=default_sv,
            org_unit_type=cls.default_orgunit_type,
        )

        cls.another_orgunit_type = m.OrgUnitType.objects.create(
            name="Another Org Unit Type", short_name="another_ou_type"
        )

        cls.another_orgunit = m.OrgUnit.objects.create(
            name="Another Org Unit",
            source_ref="another_test_orgunit_ref",
            version=default_sv,
            org_unit_type=cls.another_orgunit_type,
        )

        cls.default_sv = default_sv

        cls.default_project = m.Project.objects.create(
            name="Default Project", app_id="default.test.project", account=default_account
        )

        cls.user_without_ou = cls.create_user_with_profile(
            username="user_without_ou", account=default_account, permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION]
        )

        cls.user_with_default_ou_ro = cls.create_user_with_profile(
            username="user_with_default_ou_ro",
            account=default_account,
            permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION],
            org_units=[cls.default_orgunit],
        )

        cls.user_with_default_ou_rw = cls.create_user_with_profile(
            username="user_with_default_ou_rw",
            account=default_account,
            permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION, CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION],
            org_units=[cls.default_orgunit],
        )

        cls.user_with_other_ou_ro = cls.create_user_with_profile(
            username="user_with_other_ou_ro",
            account=default_account,
            permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION],
            org_units=[cls.another_orgunit],
        )

        cls.user_with_other_ou_rw = cls.create_user_with_profile(
            username="user_with_other_ou_rw",
            account=default_account,
            permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION, CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION],
            org_units=[cls.another_orgunit],
        )

        cls.other_account = m.Account.objects.create(name="Other account")
        cls.user_other_account_rw = cls.create_user_with_profile(
            username="user_other_account_rw",
            account=cls.other_account,
            permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION, CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION],
        )

        cls.default_form = m.Form.objects.create(name="Default Form", period_type=m.MONTH, single_per_period=True)

        default_form_file_mock = mock.MagicMock(spec=File)
        default_form_file_mock.name = "test.xml"
        form_version_id = "2020022401"
        with (
            open("iaso/tests/fixtures/test.xml", "rb") as xml_file,
            open("iaso/tests/fixtures/test_form_deduplication.xlsx", "rb") as xls_file,
        ):
            cls.default_form.form_versions.create(
                file=UploadedFile(xml_file), xls_file=UploadedFile(xls_file), version_id=form_version_id
            )
        form_version_id2 = "2020022402"
        with (
            open("iaso/tests/fixtures/test.xml", "rb") as xml_file,
            open("iaso/tests/fixtures/test_form_deduplication2.xlsx", "rb") as xls_file,
        ):
            cls.default_form.form_versions.create(
                file=UploadedFile(xml_file), xls_file=UploadedFile(xls_file), version_id=form_version_id2
            )

        cls.default_form.update_possible_fields()
        cls.default_form.save()

        cls.default_entity_type = m.EntityType.objects.create(
            name="Default Entity Type", reference_form=cls.default_form, account=default_account
        )

        cls.another_entity_type = m.EntityType.objects.create(
            name="Another Entity Type", reference_form=cls.default_form, account=default_account
        )

        create_instance_and_entity(
            cls,
            "same_entity_1",
            {
                "Prenom": "same_instance",
                "Nom": "iaso",
                "age__int__": "20",
                "height_cm__decimal__": "142.5",
                "weight_kgs__double__": "60.0",
                "transfer_from_tsfp__bool__": "true",
                "something_else": "Something Else without type",
            },
            form_version_id,
        )
        create_instance_and_entity(
            cls,
            "same_entity_2",
            {
                "Prenom": "same_instance",
                "Nom": "iaso",
                "age__int__": "20",
                "height_cm__decimal__": "142.5",
                "weight_kgs__double__": "60.0",
                "transfer_from_tsfp__bool__": "true",
                "something_else": "Something Else without type",
            },
            form_version_id,
        )
        # "same_entity_1" and "close_entity" are merged in a test.
        # The second version of the form adds an underscore in front of `heigh...` to trigger an error we had before.
        create_instance_and_entity(
            cls,
            "close_entity",
            {
                "Prenom": "same_instancX",
                "Nom": "iasX",
                "age__int__": "21",
                "_height_cm__decimal__": "143.5",
                "weight_kgs__double__": "61.0",
                "transfer_from_tsfp__bool__": "false",
                "something_else": "Something Else without type",
            },
            form_version_id2,
        )
        create_instance_and_entity(
            cls,
            "far_entity",
            {
                "Prenom": "Far. Ent.",
                "Nom": "Yeeeeeaaaahhhhhhhhhhh",
                "age__int__": "99",
                "height_cm__decimal__": "180.5",
                "weight_kgs__double__": "80.0",
                "transfer_from_tsfp__bool__": "false",
                "something_else": "Blablabla",
            },
            form_version_id,
        )
        create_instance_and_entity(
            cls,
            "same_entity_in_other_ou",
            {
                "Prenom": "same_instance",
                "Nom": "iaso",
                "age__int__": "20",
                "height_cm__decimal__": "142.5",
                "weight_kgs__double__": "60.0",
                "transfer_from_tsfp__bool__": "true",
                "something_else": "Something Else without type",
            },
            form_version_id,
            orgunit=cls.another_orgunit,
        )
        create_instance_and_entity(
            cls,
            "same_entity_other_entity_type",
            {
                "Prenom": "same_instance",
                "Nom": "iaso",
                "age__int__": "20",
                "height_cm__decimal__": "142.5",
                "weight_kgs__double__": "60.0",
                "transfer_from_tsfp__bool__": "true",
                "something_else": "Something Else without type",
            },
            form_version_id,
            entity_type=cls.another_entity_type,
        )

    def test_analyze_user_without_orgunit(self):
        self.client.force_authenticate(self.user_without_ou)
        response = self.client.post("/api/entityduplicates_analyzes/", format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.user_with_default_ou_ro)
        response = self.client.post("/api/entityduplicates_analyzes/", format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_analyze_with_wrong_algorithm_name(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["name", "last_name"],
                "algorithm": "wrong",
                "parameters": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_analyze_with_wrong_field_name(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["name", "wrong"],
                "algorithm": "inverse",
                "parameters": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_analyze_without_auth_should_fail(self):
        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["name", "last_name"],
                "algorithm": "inverse",
                "parameters": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_analyzes_user_with_readonly_permissions(self):
        self.client.force_authenticate(self.user_with_default_ou_ro)

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["name", "last_name"],
                "algorithm": "inverse",
                "parameters": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_analyzes_happy_path(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom", "age__int__"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        assert "analyze_id" in response.data

        analyze_id = response.data["analyze_id"]

        task_service = TestTaskService()
        task_service.run_all()

        response_analyze = self.client.get(f"/api/entityduplicates_analyzes/{analyze_id}/")

        self.assertEqual(response_analyze.status_code, status.HTTP_200_OK)

        response_data = response_analyze.data

        self.assertEqual(response_data["status"], "SUCCESS")
        self.assertEqual(response_data["entity_type_id"], str(self.default_entity_type.id))
        self.assertEqual(response_data["fields"], ["Prenom", "Nom", "age__int__"])
        self.assertEqual(response_data["algorithm"], "levenshtein")
        self.assertEqual(response_data["parameters"], {"above_score_display": 50, "levenshtein_max_distance": 3})
        self.assertEqual(response_data["created_by"]["id"], self.user_with_default_ou_rw.id)

        response_duplicate = self.client.get("/api/entityduplicates/")

        self.assertEqual(response_duplicate.status_code, status.HTTP_200_OK)
        assert len(response_duplicate.data["results"]) == 6

        datas = [
            {"entity1": self.same_entity_2.id, "entity2": self.same_entity_1.id, "similarity_score": 100},
            {"entity1": self.close_entity.id, "entity2": self.same_entity_1.id, "similarity_score": 78},
            {"entity1": self.same_entity_in_other_ou.id, "entity2": self.same_entity_1.id, "similarity_score": 100},
            {"entity1": self.same_entity_in_other_ou.id, "entity2": self.same_entity_2.id, "similarity_score": 100},
            {"entity1": self.close_entity.id, "entity2": self.same_entity_2.id, "similarity_score": 78},
            {"entity1": self.same_entity_in_other_ou.id, "entity2": self.close_entity.id, "similarity_score": 78},
        ]
        for data in datas:
            for result in response_duplicate.data["results"]:
                if result["entity1"]["id"] == data["entity1"] and result["entity2"]["id"] == data["entity2"]:
                    self.assertEqual(result["ignored"], False)
                    self.assertEqual(result["similarity"], data["similarity_score"])
                    self.assertEqual(result["analyzis"][0]["analyze_id"], analyze_id)
                    break

    def test_detail_of_duplicate(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        resp = self.client.get("/api/entityduplicates/detail/?entities=foo,bar")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            resp.json(), ["Entities parameter is required and must be a comma separated list of 2 entities IDs."]
        )

        self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom", "age__int__"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        task_service = TestTaskService()
        task_service.run_all()

        # we need to have some duplicates in DB

        duplicate = m.EntityDuplicate.objects.first()

        resp = self.client.get(f"/api/entityduplicates/detail/?entities={duplicate.entity1.id},{duplicate.entity2.id}")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        resp_data = resp.json()

        # verify the response structure
        self.assertIn("fields", resp_data)
        self.assertIn("descriptor1", resp_data)

        fields = resp_data["fields"]

        # we know that at least two fields were involved in duplicate detection
        self.assertGreaterEqual(len(fields), 2)

        for field in fields:
            self.assertIn("the_field", field)
            self.assertIn("entity1", field)
            self.assertIn("entity2", field)
            self.assertIn("final", field)

            self.assertIn("field", field["the_field"])
            self.assertIn("label", field["the_field"])

            self.assertIn("value", field["entity1"])
            self.assertIn("id", field["entity1"])

            self.assertIn("value", field["entity2"])
            self.assertIn("id", field["entity2"])

            self.assertIn("value", field["final"])
            self.assertIn("id", field["final"])

        # descriptor1 checking
        descriptor1 = resp_data["descriptor1"]

        self.assertIn("name", descriptor1)
        self.assertIn("type", descriptor1)
        self.assertIn("title", descriptor1)
        self.assertIn("version", descriptor1)
        self.assertIn("children", descriptor1)

        for child in descriptor1["children"]:
            self.assertIn("name", child)
            self.assertIn("type", child)

    def test_delete_without_rights(self):
        self.client.force_authenticate(self.user_without_ou)
        response = self.client.delete("/api/entityduplicates_analyzes/1/", format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.user_with_default_ou_ro)
        response = self.client.delete("/api/entityduplicates_analyzes/1/", format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_partial_update_analyze_without_rights(self):
        self.client.force_authenticate(self.user_without_ou)
        response = self.client.patch("/api/entityduplicates_analyzes/1/", format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.user_with_default_ou_ro)
        response = self.client.patch("/api/entityduplicates_analyzes/1/", format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_partial_update_analyze(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        analyze_id = response.data["analyze_id"]

        # we didnt run task_service = TestTaskService() task_service.run_all() so it should still be queued

        response = self.client.patch(f"/api/entityduplicates_analyzes/{analyze_id}/", data={"status": base.KILLED})
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        analyze = m.EntityDuplicateAnalyzis.objects.get(id=analyze_id)
        self.assertEqual(analyze.task.status, base.KILLED)

        task_service = TestTaskService()
        task_service.run_all()  # nothing should run

        analyze = m.EntityDuplicateAnalyzis.objects.get(id=analyze_id)
        self.assertEqual(analyze.task.status, base.KILLED)

        response = self.client.patch(f"/api/entityduplicates_analyzes/{analyze_id}/", data={"status": base.QUEUED})
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        analyze = m.EntityDuplicateAnalyzis.objects.get(id=analyze_id)
        self.assertEqual(analyze.task.status, base.QUEUED)

        task_service = TestTaskService()
        task_service.run_all()  # Now it should run

        analyze = m.EntityDuplicateAnalyzis.objects.get(id=analyze_id)
        self.assertEqual(analyze.task.status, base.SUCCESS)

        # this should fail because we cant change status to QUEUED after it was run
        response = self.client.patch(f"/api/entityduplicates_analyzes/{analyze_id}/", data={"status": "QUEUED"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        analyze = m.EntityDuplicateAnalyzis.objects.get(id=analyze_id)
        self.assertEqual(analyze.task.status, base.SUCCESS)

    def test_ignore_entity_duplicate(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        task_service = TestTaskService()
        task_service.run_all()

        duplicate = m.EntityDuplicate.objects.first()

        self.assertEqual(duplicate.validation_status, ValidationStatus.PENDING)

        response = self.client.post(
            "/api/entityduplicates/",
            data={
                "ignore": True,
                "reason": "test",
                "entity1_id": duplicate.entity1.id,
                "entity2_id": duplicate.entity2.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertIn("entity1_id", response_data)
        self.assertIn("entity2_id", response_data)
        self.assertIn("ignored", response_data)

        # entity1_id should be the same as duplicate.entity1.id
        self.assertEqual(response_data["entity1_id"], duplicate.entity1.id)
        # entity2_id should be the same as duplicate.entity2.id
        self.assertEqual(response_data["entity2_id"], duplicate.entity2.id)
        # ignore should be True
        self.assertEqual(response_data["ignored"], True)

        duplicate = m.EntityDuplicate.objects.get(id=duplicate.id)
        self.assertEqual(duplicate.validation_status, ValidationStatus.IGNORED)
        self.assertEqual(duplicate.metadata["ignored_reason"], "test")

        # we cant ignore it again
        response = self.client.post(
            "/api/entityduplicates/",
            data={"ignore": True, "entity1_id": duplicate.entity1.id, "entity2_id": duplicate.entity2.id},
            format="json",
        )

        self.assertContains(response, "This duplicate has already been validated or ignored", status_code=400)

        # we can't merge it after it was ignored
        merged_data = dict.fromkeys(duplicate.analyze.metadata["fields"], duplicate.entity1.id)
        response = self.client.post(
            "/api/entityduplicates/",
            data={"merge": merged_data, "entity1_id": duplicate.entity1.id, "entity2_id": duplicate.entity2.id},
            format="json",
        )

        self.assertContains(response, "This duplicate has already been validated or ignored", status_code=400)

    def test_filter_search_term_ok(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        task_service = TestTaskService()
        task_service.run_all()

        resp = self.client.get("/api/entityduplicates/?search=iaso")

        resp_json = resp.json()

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_json["results"]), 6)

    def test_detail_empty_form_version_correct_error(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)

        self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom", "age__int__"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        task_service = TestTaskService()
        task_service.run_all()

        # we need to have some duplicates in DB

        duplicate = m.EntityDuplicate.objects.first()

        # we need to remove the version from the json to test this case
        orig_json = duplicate.entity1.attributes.json
        orig_version_id = orig_json["_version"]
        del orig_json["_version"]
        duplicate.entity1.attributes.json = orig_json
        duplicate.entity1.attributes.save()

        resp = self.client.get(f"/api/entityduplicates/detail/?entities={duplicate.entity1.id},{duplicate.entity2.id}")

        self.assertContains(resp, "No form version for attibutes of entity", status_code=404)

        orig_json = duplicate.entity1.attributes.json
        orig_json["_version"] = orig_version_id
        duplicate.entity1.attributes.json = orig_json
        duplicate.entity1.attributes.save()

    def test_duplicate_visibility_across_accounts(self):
        # You shouldn't see duplicates from another account

        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom", "age__int__"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        assert "analyze_id" in response.data

        analyze_id = response.data["analyze_id"]

        task_service = TestTaskService()
        task_service.run_all()

        response_analyze = self.client.get(f"/api/entityduplicates_analyzes/{analyze_id}/")

        self.assertEqual(response_analyze.status_code, status.HTTP_200_OK)

        response = self.client.get("/api/entityduplicates/")

        self.assertNotEqual(response.data["results"], [])

        account_2 = m.Account.objects.create(name="Account 2")

        user2 = self.create_user_with_profile(
            username="user__2",
            account=account_2,
            permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION, CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION],
        )

        # Authenticate as user2 and check if we see the duplicate
        self.client.force_authenticate(user2)

        response = self.client.get("/api/entityduplicates/")

        self.assertEqual(response.data["results"], [])

    def _create_analysis_in_default_account(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)
        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom", "age__int__"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )
        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        return m.EntityDuplicateAnalyzis.objects.get(pk=data["analyze_id"])

    def test_partial_update_analyze_of_other_account(self):
        analyze = self._create_analysis_in_default_account()
        self.assertEqual(analyze.task.status, base.QUEUED)

        self.client.force_authenticate(self.user_other_account_rw)
        response = self.client.patch(
            f"/api/entityduplicates_analyzes/{analyze.pk}/", data={"status": base.KILLED}, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

        analyze.task.refresh_from_db()
        self.assertEqual(analyze.task.status, base.QUEUED)

    def test_delete_analyze_of_other_account(self):
        analyze = self._create_analysis_in_default_account()
        TestTaskService().run_all()
        duplicates_count = m.EntityDuplicate.objects.filter(analyze=analyze).count()
        self.assertGreater(duplicates_count, 0)

        self.client.force_authenticate(self.user_other_account_rw)
        response = self.client.delete(f"/api/entityduplicates_analyzes/{analyze.pk}/", format="json")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

        self.assertTrue(m.EntityDuplicateAnalyzis.objects.filter(pk=analyze.pk).exists())
        self.assertEqual(m.EntityDuplicate.objects.filter(analyze=analyze).count(), duplicates_count)

    def test_analyze_with_entity_type_of_other_account(self):
        self.client.force_authenticate(self.user_other_account_rw)
        tasks_count = m.Task.objects.count()
        analyses_count = m.EntityDuplicateAnalyzis.objects.count()

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": self.default_entity_type.id,
                "fields": ["Prenom", "Nom"],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Entity type does not exist.", str(data))
        self.assertEqual(m.Task.objects.count(), tasks_count)
        self.assertEqual(m.EntityDuplicateAnalyzis.objects.count(), analyses_count)

    def test_analyzes_with_various_field_types(self):
        self.client.force_authenticate(self.user_with_default_ou_rw)
        # Create two entities with various field types
        form_version_id = self.default_form.form_versions.first().version_id
        entity_type = self.default_entity_type
        orgunit = self.default_orgunit

        # Instance 1
        instance_json_1 = {
            "age__int__": "25",
            "height_cm__decimal__": "175.5",
            "weight_kgs__double__": "70.0",
            "transfer_from_tsfp__bool__": "true",
            "birth_date__date__": "1990-01-01",
            "appointment_time__time__": "14:30:00",
            "last_update__datetime__": "2024-06-11T14:30:00",
        }
        create_instance_and_entity(
            self, "entity_type_test_1", instance_json_1, form_version_id, orgunit=orgunit, entity_type=entity_type
        )

        # Instance 2 (slightly different values)
        instance_json_2 = {
            "age__int__": "26",
            "height_cm__decimal__": "175.0",
            "weight_kgs__double__": "70.5",
            "transfer_from_tsfp__bool__": "false",
            "birth_date__date__": "1990-01-02",
            "appointment_time__time__": "14:31:00",
            "last_update__datetime__": "2024-06-11T14:31:00",
        }
        create_instance_and_entity(
            self, "entity_type_test_2", instance_json_2, form_version_id, orgunit=orgunit, entity_type=entity_type
        )

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": entity_type.id,
                "fields": [
                    "age__int__",
                    "height_cm__decimal__",
                    "weight_kgs__double__",
                    "transfer_from_tsfp__bool__",
                    "birth_date__date__",
                    "appointment_time__time__",
                    "last_update__datetime__",
                ],
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        analyze_id = response.data["analyze_id"]

        # Run the task service to process the analyze
        task_service = TestTaskService()
        task_service.run_all()

        response_analyze = self.client.get(f"/api/entityduplicates_analyzes/{analyze_id}/")
        self.assertEqual(response_analyze.status_code, status.HTTP_200_OK)
        self.assertEqual(response_analyze.data["status"], "SUCCESS")
        # Optionally: check that results exist
        # (You can add more detailed assertions if needed)

    def test_analyzes_smallint_overflow_prevention(self):
        """Test that the deduplication algorithm handles edge cases that could cause smallint overflow."""
        self.client.force_authenticate(self.user_with_default_ou_rw)

        form_version_id = self.default_form.form_versions.first().version_id
        entity_type = self.default_entity_type
        orgunit = self.default_orgunit

        # Create entities with extreme values that could cause overflow
        # Instance 1 - with very large numbers and edge cases
        instance_json_1 = {
            "Prenom": "very_long_text_field_that_could_cause_issues_with_levenshtein_calculation",
            "Nom": "very_long_text_field_that_could_cause_issues_with_levenshtein_calculation",
            "age__int__": "999999999",  # Very large integer
            "height_cm__decimal__": "999999999.999999",  # Very large decimal
            "weight_kgs__double__": "999999999.999999",  # Very large double
            "transfer_from_tsfp__bool__": "true",
            "something_else": "very_long_text_field_that_could_cause_issues_with_levenshtein_calculation",
        }
        create_instance_and_entity(
            self, "entity_overflow_test_1", instance_json_1, form_version_id, orgunit=orgunit, entity_type=entity_type
        )

        # Instance 2 - with zero values that could cause division by zero
        instance_json_2 = {
            "Prenom": "different_text_field",
            "Nom": "different_text_field",
            "age__int__": "0",  # Zero value
            "height_cm__decimal__": "0.0",  # Zero decimal
            "weight_kgs__double__": "0.0",  # Zero double
            "transfer_from_tsfp__bool__": "false",
            "something_else": "different_text_field",
        }
        create_instance_and_entity(
            self, "entity_overflow_test_2", instance_json_2, form_version_id, orgunit=orgunit, entity_type=entity_type
        )

        # Instance 3 - with NULL-like values
        instance_json_3 = {
            "Prenom": "",  # Empty string
            "Nom": "",  # Empty string
            "age__int__": None,  # NULL value instead of empty string
            "height_cm__decimal__": None,  # NULL value instead of empty string
            "weight_kgs__double__": None,  # NULL value instead of empty string
            "transfer_from_tsfp__bool__": "true",
            "something_else": "",  # Empty text field
        }
        create_instance_and_entity(
            self, "entity_overflow_test_3", instance_json_3, form_version_id, orgunit=orgunit, entity_type=entity_type
        )

        # Test with all available field types to ensure no smallint overflow
        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": entity_type.id,
                "fields": [
                    "Prenom",
                    "Nom",
                    "age__int__",
                    "height_cm__decimal__",
                    "weight_kgs__double__",
                    "transfer_from_tsfp__bool__",
                    "something_else",
                ],
                "algorithm": "levenshtein",
                "parameters": [
                    {"name": "levenshtein_max_distance", "value": 10},  # Higher distance to test edge cases
                    {"name": "above_score_display", "value": 0},  # Show all results
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        analyze_id = response.data["analyze_id"]

        # Run the task service to process the analyze
        task_service = TestTaskService()
        task_service.run_all()

        # Check that the analyze completed successfully without smallint overflow
        response_analyze = self.client.get(f"/api/entityduplicates_analyzes/{analyze_id}/")
        self.assertEqual(response_analyze.status_code, status.HTTP_200_OK)
        self.assertEqual(response_analyze.data["status"], "SUCCESS")

        # Get the duplicates and verify scores are within valid range
        response_duplicates = self.client.get("/api/entityduplicates/")
        self.assertEqual(response_duplicates.status_code, status.HTTP_200_OK)

        # Verify that all similarity scores are within valid smallint range (0-100)
        for duplicate in response_duplicates.data["results"]:
            similarity_score = duplicate["similarity"]
            self.assertIsInstance(similarity_score, (int, float))
            self.assertGreaterEqual(similarity_score, 0)
            self.assertLessEqual(similarity_score, 100)

        # Verify that the database stores valid smallint values
        from iaso.models.deduplication import EntityDuplicate

        db_duplicates = EntityDuplicate.objects.filter(analyze_id=analyze_id)
        for duplicate in db_duplicates:
            if duplicate.similarity_score is not None:
                self.assertGreaterEqual(duplicate.similarity_score, -32768)
                self.assertLessEqual(duplicate.similarity_score, 32767)

    def test_analyzes_entities_with_empty_fields(self):
        """
        Test deduplication when entities have empty values in the comparison fields.
        """
        self.client.force_authenticate(self.user_with_default_ou_rw)

        # Clean up the database.
        m.Entity.objects.all().delete_hard()
        m.Instance.objects.all().delete()

        form_version_id = self.default_form.form_versions.first().version_id
        entity_type = self.default_entity_type
        org_unit = self.default_orgunit

        # Entity 1 - has empty `Prenom` and `Nom`.
        instance_json_1 = {
            "Prenom": "",  # Empty field.
            "Nom": "",  # Empty field.
            "age__int__": "25",
            "height_cm__decimal__": "175.5",
            "weight_kgs__double__": "70.0",
            "transfer_from_tsfp__bool__": "true",
            "something_else": "Foo",
        }
        create_instance_and_entity(
            self, "entity_empty_fields_1", instance_json_1, form_version_id, orgunit=org_unit, entity_type=entity_type
        )

        # Entity 2 - also has empty `Prenom` and `Nom`.
        instance_json_2 = {
            "Prenom": "",  # Empty field
            "Nom": "",  # Empty field
            "age__int__": "26",
            "height_cm__decimal__": "175.0",
            "weight_kgs__double__": "71.0",
            "transfer_from_tsfp__bool__": "true",
            "something_else": "Bar",
        }
        create_instance_and_entity(
            self, "entity_empty_fields_2", instance_json_2, form_version_id, orgunit=org_unit, entity_type=entity_type
        )

        response = self.client.post(
            "/api/entityduplicates_analyzes/",
            {
                "entity_type_id": entity_type.id,
                "fields": ["Prenom", "Nom"],  # Include the empty fields in analysis.
                "algorithm": "levenshtein",
                "parameters": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        analyze_id = response.data["analyze_id"]

        task_service = TestTaskService()
        task_service.run_all()

        response_analyze = self.client.get(f"/api/entityduplicates_analyzes/{analyze_id}/")
        self.assertEqual(response_analyze.status_code, status.HTTP_200_OK)
        self.assertEqual(response_analyze.data["status"], "SUCCESS")

        # Get the duplicates.
        response_duplicates = self.client.get("/api/entityduplicates/")
        self.assertEqual(response_duplicates.status_code, status.HTTP_200_OK)

        duplicates = response_duplicates.data["results"]

        self.assertEqual(len(duplicates), 0)

    def test_analyze_post_body_serializer_validate_method(self):
        """
        Test the validation logic in `AnalyzePostBodySerializer.validate()`.
        """
        context = {"request": mock.Mock(user=self.user_with_default_ou_rw)}

        # Test valid data.
        data = {
            "algorithm": "levenshtein",
            "entity_type_id": str(self.default_entity_type.id),
            "fields": ["Prenom", "Nom", "age__int__"],
            "parameters": [],
        }
        serializer = AnalyzePostBodySerializer(data=data, context=context)
        self.assertTrue(serializer.is_valid())
        validated_data = serializer.validated_data
        self.assertEqual(validated_data["algorithm"], "levenshtein")
        self.assertEqual(validated_data["fields"], ["Prenom", "Nom", "age__int__"])

        # Test EntityType does not exist.
        data = {"algorithm": "levenshtein", "entity_type_id": "99999", "fields": ["Prenom"], "parameters": []}
        serializer = AnalyzePostBodySerializer(data=data, context=context)
        self.assertFalse(serializer.is_valid())
        self.assertIn("Entity type does not exist.", str(serializer.errors))

        # Test invalid field name.
        data = {
            "algorithm": "levenshtein",
            "entity_type_id": str(self.default_entity_type.id),
            "fields": ["Prenom", "non_existent_field"],
            "parameters": [],
        }
        serializer = AnalyzePostBodySerializer(data=data, context=context)
        self.assertFalse(serializer.is_valid())
        self.assertIn("Field `non_existent_field` does not exist on reference form.", str(serializer.errors))

        # Test unsupported field type.
        self.default_form.possible_fields += [
            {
                "name": "unsupported_field",
                "type": "select one",  # "select one" is not in the supported types list.
                "label": "Unsupported Field",
            }
        ]
        self.default_form.save()
        data = {
            "algorithm": "levenshtein",
            "entity_type_id": str(self.default_entity_type.id),
            "fields": ["Prenom", "unsupported_field"],
            "parameters": [],
        }
        serializer = AnalyzePostBodySerializer(data=data, context=context)
        self.assertFalse(serializer.is_valid())
        self.assertIn("Field `unsupported_field` has an unsupported type `select one`.", str(serializer.errors))

    def test_bulk_ignore_anonymous(self):
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_2, validation_status=ValidationStatus.PENDING
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.close_entity, validation_status=ValidationStatus.IGNORED
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.far_entity, validation_status=ValidationStatus.VALIDATED
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_in_other_ou, validation_status=ValidationStatus.PENDING
        )
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)
        response = self.client.post(
            "/api/entityduplicates/bulk_ignore/",
            {
                "select_all": True,
                "unselected_ids": [],
                "selected_ids": [],
            },
        )
        self.assertJSONResponse(response, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)

    def test_bulk_ignore_without_rights(self):
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_2, validation_status=ValidationStatus.PENDING
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.close_entity, validation_status=ValidationStatus.IGNORED
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.far_entity, validation_status=ValidationStatus.VALIDATED
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_in_other_ou, validation_status=ValidationStatus.PENDING
        )
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)
        self.client.force_authenticate(self.user_without_ou)
        response = self.client.post(
            "/api/entityduplicates/bulk_ignore/",
            {
                "select_all": True,
                "unselected_ids": [],
                "selected_ids": [],
            },
        )
        self.assertJSONResponse(response, HTTPStatus.FORBIDDEN)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)

    def test_bulk_ignore_all_with_rights(self):
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_2, validation_status=ValidationStatus.PENDING
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.close_entity, validation_status=ValidationStatus.IGNORED
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.far_entity, validation_status=ValidationStatus.VALIDATED
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_in_other_ou, validation_status=ValidationStatus.PENDING
        )
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)
        self.client.force_authenticate(self.user_with_default_ou_rw)
        response = self.client.post(
            "/api/entityduplicates/bulk_ignore/",
            {
                "select_all": True,
                "unselected_ids": [],
                "selected_ids": [],
            },
        )
        self.assertJSONResponse(response, HTTPStatus.NO_CONTENT)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 0)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 3)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)

    def test_bulk_ignore_all_with_rights_and_filters(self):
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_2, validation_status=ValidationStatus.PENDING
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.close_entity, validation_status=ValidationStatus.PENDING
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.far_entity, validation_status=ValidationStatus.PENDING
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_in_other_ou, validation_status=ValidationStatus.PENDING
        )
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 4)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 0)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 0)
        self.client.force_authenticate(self.user_with_default_ou_rw)
        response = self.client.post(
            f"/api/entityduplicates/bulk_ignore/?org_unit={self.another_orgunit.pk}",
            {
                "select_all": True,
                "unselected_ids": [],
                "selected_ids": [],
            },
        )
        self.assertJSONResponse(response, HTTPStatus.NO_CONTENT)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 3)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 0)

    def test_bulk_ignore_all_and_unselect_ids_with_rights(self):
        ignored = m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_2, validation_status=ValidationStatus.PENDING
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.close_entity, validation_status=ValidationStatus.IGNORED
        )
        m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.far_entity, validation_status=ValidationStatus.VALIDATED
        )
        selected = m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_in_other_ou, validation_status=ValidationStatus.PENDING
        )
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)
        self.client.force_authenticate(self.user_with_default_ou_rw)
        response = self.client.post(
            "/api/entityduplicates/bulk_ignore/",
            {
                "select_all": True,
                "unselected_ids": [ignored.id],
                "selected_ids": [],
            },
        )
        self.assertJSONResponse(response, HTTPStatus.NO_CONTENT)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 1)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 1)
        ignored.refresh_from_db()
        self.assertEqual(ignored.validation_status, ValidationStatus.PENDING)
        selected.refresh_from_db()
        self.assertEqual(selected.validation_status, ValidationStatus.IGNORED)

    def test_bulk_ignore_all_and_select_ids_with_rights(self):
        dup_1 = m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_2, validation_status=ValidationStatus.PENDING
        )
        dup_2 = m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.close_entity, validation_status=ValidationStatus.PENDING
        )
        dup_3 = m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.far_entity, validation_status=ValidationStatus.PENDING
        )
        dup_4 = m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.same_entity_in_other_ou, validation_status=ValidationStatus.PENDING
        )
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 4)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 0)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 0)
        self.client.force_authenticate(self.user_with_default_ou_rw)
        response = self.client.post(
            "/api/entityduplicates/bulk_ignore/",
            {
                "select_all": False,
                "unselected_ids": [],
                "selected_ids": [dup_1.id, dup_4.id],
            },
        )
        self.assertJSONResponse(response, HTTPStatus.NO_CONTENT)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.IGNORED).count(), 2)
        self.assertEqual(m.EntityDuplicate.objects.filter(validation_status=ValidationStatus.VALIDATED).count(), 0)
        dup_1.refresh_from_db()
        dup_2.refresh_from_db()
        dup_3.refresh_from_db()
        dup_4.refresh_from_db()
        self.assertEqual(dup_1.validation_status, ValidationStatus.IGNORED)
        self.assertEqual(dup_2.validation_status, ValidationStatus.PENDING)
        self.assertEqual(dup_3.validation_status, ValidationStatus.PENDING)
        self.assertEqual(dup_4.validation_status, ValidationStatus.IGNORED)

    def _create_pii_duplicate(self, non_pii_fields):
        """Configure the PII whitelist of the reference form and create a duplicate between two of its entities."""
        self.default_form.non_pii_fields = non_pii_fields
        self.default_form.save()
        analyze = m.EntityDuplicateAnalyzis.objects.create(
            algorithm="levenshtein",
            metadata={"entity_type_id": self.default_entity_type.id, "fields": ["Prenom", "Nom", "age__int__"]},
        )
        return m.EntityDuplicate.objects.create(
            entity1=self.same_entity_1, entity2=self.far_entity, analyze=analyze, similarity_score=50
        )

    def _detail_fields(self, duplicate):
        resp = self.client.get(f"/api/entityduplicates/detail/?entities={duplicate.entity1.id},{duplicate.entity2.id}")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return {f["the_field"]["field"]: (f["entity1"]["value"], f["entity2"]["value"]) for f in resp.json()["fields"]}

    def test_detail_allowed_fields_without_pii_permission(self):
        """Without the PII permission, the detail only lists the questions whitelisted in `non_pii_fields`."""
        # Case-insensitive match against the question names.
        duplicate = self._create_pii_duplicate(["age__int__", "weight_kgs__double__"])
        self.client.force_authenticate(self.user_with_default_ou_ro)

        fields = self._detail_fields(duplicate)

        # `instanceID` is a technical key (see `TECHNICAL_KEYS`), always allowed.
        self.assertEqual(
            fields,
            {
                "age__int__": ("20", "99"),
                "weight_kgs__double__": ("60.0", "80.0"),
                "instanceID": ("Not Found", "Not Found"),
            },
        )
        self.assertNotIn("same_instance", str(fields))

    def test_detail_allowed_fields_with_pii_permission(self):
        """With the PII permission, the whitelist is ignored and every question is listed."""
        duplicate = self._create_pii_duplicate(["age__int__", "weight_kgs__double__"])
        user = self.create_user_with_profile(
            username="user_with_pii",
            account=self.default_account,
            permissions=[CORE_ENTITIES_DUPLICATES_READ_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION],
            org_units=[self.default_orgunit],
        )
        self.client.force_authenticate(user)

        fields = self._detail_fields(duplicate)

        self.assertEqual(fields["Prenom"], ("same_instance", "Far. Ent."))
        self.assertEqual(fields["Nom"], ("iaso", "Yeeeeeaaaahhhhhhhhhhh"))
        self.assertEqual(fields["age__int__"], ("20", "99"))
        self.assertEqual(fields["weight_kgs__double__"], ("60.0", "80.0"))

    def test_detail_allowed_fields_without_pii_configuration(self):
        """A form without `non_pii_fields` is not filtered, even for a user without the PII permission."""
        duplicate = self._create_pii_duplicate(None)
        self.client.force_authenticate(self.user_with_default_ou_ro)

        fields = self._detail_fields(duplicate)

        self.assertEqual(fields["Prenom"], ("same_instance", "Far. Ent."))
        self.assertEqual(fields["age__int__"], ("20", "99"))

    def test_detail_allowed_fields_empty_whitelist(self):
        """An empty whitelist hides every question but the technical keys from a user without the PII permission."""
        duplicate = self._create_pii_duplicate([])
        self.client.force_authenticate(self.user_with_default_ou_ro)

        self.assertEqual(self._detail_fields(duplicate), {"instanceID": ("Not Found", "Not Found")})

    def _create_analysis(self, account, entity_type_id, fields=("Prenom", "Nom")):
        task = m.Task.objects.create(
            account=account, launcher=self.user_with_default_ou_rw, name="run_deduplication_algo"
        )
        return m.EntityDuplicateAnalyzis.objects.create(
            algorithm="levenshtein",
            metadata={"entity_type_id": entity_type_id, "fields": list(fields)},
            task=task,
        )

    def _post_manual(self, entity1, entity2):
        return self.client.post(
            "/api/entityduplicates/manual/",
            {"entity1_id": str(entity1), "entity2_id": str(entity2)},
            format="json",
        )

    def test_manual_requires_write_permission(self):
        self._create_analysis(self.default_account, self.default_entity_type.id)
        self.client.force_authenticate(self.user_with_default_ou_ro)

        response = self._post_manual(self.same_entity_1.id, self.far_entity.id)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_manual_uses_the_latest_analysis_of_the_account_and_entity_type(self):
        self._create_analysis(self.default_account, self.default_entity_type.id)
        expected = self._create_analysis(self.default_account, str(self.default_entity_type.id))
        self._create_analysis(self.default_account, self.another_entity_type.id)
        self._create_analysis(self.other_account, self.default_entity_type.id)
        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self._post_manual(self.far_entity.uuid, self.same_entity_1.id)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        duplicate = m.EntityDuplicate.objects.get(entity1=self.far_entity, entity2=self.same_entity_1)
        self.assertEqual(duplicate.analyze, expected)
        self.assertEqual(duplicate.validation_status, ValidationStatus.PENDING)
        self.assertEqual(duplicate.metadata["creation_reason"], "manual")
        self.assertEqual(response.json(), {"entity1_id": self.far_entity.id, "entity2_id": self.same_entity_1.id})

    def test_manual_without_analysis_in_the_account(self):
        self._create_analysis(self.other_account, self.default_entity_type.id)
        self._create_analysis(self.default_account, self.another_entity_type.id)
        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self._post_manual(self.same_entity_1.id, self.far_entity.id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(m.EntityDuplicate.objects.filter(entity1=self.far_entity, entity2=self.same_entity_1).exists())

    def test_manual_existing_duplicate(self):
        analysis = self._create_analysis(self.default_account, self.default_entity_type.id)
        m.EntityDuplicate.objects.create(entity1=self.same_entity_1, entity2=self.far_entity, analyze=analysis)
        self.client.force_authenticate(self.user_with_default_ou_rw)

        response = self._post_manual(self.far_entity.id, self.same_entity_1.id)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"entity1_id": self.same_entity_1.id, "entity2_id": self.far_entity.id})
        self.assertEqual(
            m.EntityDuplicate.objects.filter(entity1=self.same_entity_1, entity2=self.far_entity).count(), 1
        )

    def test_manual_entity_of_another_account(self):
        self._create_analysis(self.other_account, self.default_entity_type.id)
        self.client.force_authenticate(self.user_other_account_rw)

        response = self._post_manual(self.same_entity_1.id, self.far_entity.id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
