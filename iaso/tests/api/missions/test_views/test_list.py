from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework import status

from iaso.models import (
    Account,
    EntityType,
    Form,
    MissionEntityType,
    MissionForm,
    MissionFormThroughForm,
    MissionOrgUnitType,
    OrgUnit,
    OrgUnitType,
    Planning,
    Project,
    Team,
)
from iaso.models.missions import MissionType
from iaso.permissions.core_permissions import CORE_MISSION_READ_PERMISSION, CORE_MISSION_WRITE_PERMISSION
from iaso.test import APITestCase, SwaggerTestCaseMixin


class MissionAPIListTestCase(SwaggerTestCaseMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        super(APITestCase, cls).setUpTestData()
        cls.account = Account.objects.create(name="account")
        cls.other_account = Account.objects.create(name="other_account")

        cls.user_other_account = cls.create_user_with_profile(
            username="jane_doe", email="", password="", account=cls.other_account
        )
        cls.user_account_no_perm = cls.create_user_with_profile(
            username="john_doe", email="", password="", account=cls.other_account
        )
        cls.user_account_read_perm = cls.create_user_with_profile(
            username="john_wick_read",
            email="",
            password="",
            account=cls.account,
            permissions=[CORE_MISSION_READ_PERMISSION],
        )
        cls.user_account_write_perm = cls.create_user_with_profile(
            username="john_wick_write",
            email="",
            password="",
            account=cls.account,
            permissions=[CORE_MISSION_WRITE_PERMISSION],
        )
        cls.superuser = cls.create_user_with_profile(
            username="john_wick_superuser",
            email="",
            password="",
            account=cls.account,
            permissions=[],
            is_superuser=True,
        )

        # create some data

        cls.project = Project.objects.create(name="project", account=cls.account)
        cls.project_other_account = Project.objects.create(name="project", account=cls.other_account)

        # entity types
        cls.et = EntityType.objects.create(name="et", account=cls.account)
        cls.et_2 = EntityType.objects.create(name="et2", account=cls.account)
        cls.et_3 = EntityType.objects.create(name="et3", account=cls.account)
        cls.et_other_account = EntityType.objects.create(name="et3", account=cls.other_account)

        # out

        cls.out = OrgUnitType.objects.create(name="out", organization=cls.account.organization)
        cls.out_2 = OrgUnitType.objects.create(name="out2", organization=cls.account.organization)
        cls.out_3 = OrgUnitType.objects.create(name="out2", organization=cls.account.organization)
        cls.out_other_account = OrgUnitType.objects.create(
            name="out_other_account", organization=cls.other_account.organization
        )

        cls.out.projects.add(cls.project)
        cls.out_2.projects.add(cls.project)
        cls.out_other_account.projects.add(cls.project_other_account)

        # forms
        cls.form_1 = Form.objects.create(name="form_1")
        cls.form_2 = Form.objects.create(name="form_2")
        cls.form_3 = Form.objects.create(name="form_3")
        cls.form_4 = Form.objects.create(name="form_4")
        cls.form_5 = Form.objects.create(name="form_5")

        cls.form_1.projects.add(cls.project)
        cls.form_2.projects.add(cls.project)
        cls.form_3.projects.add(cls.project)
        cls.form_4.projects.add(cls.project)
        cls.form_5.projects.add(cls.project)

        cls.form_6 = Form.objects.create(name="form_6")
        cls.form_7 = Form.objects.create(name="form_7")

        cls.form_6.projects.add(cls.project_other_account)
        cls.form_7.projects.add(cls.project_other_account)

        # missions
        cls.mission_form_1 = MissionForm.objects.create(name="mission_form_1", account=cls.account)
        cls.mission_form_2 = MissionForm.objects.create(name="mission_form_2", account=cls.account)
        cls.mission_form_3 = MissionForm.objects.create(name="mission_form_3", account=cls.other_account)

        MissionFormThroughForm.objects.bulk_create(
            [
                MissionFormThroughForm(
                    mission_form=cls.mission_form_1, form=cls.form_1, min_cardinality=1, max_cardinality=3
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_form_1, form=cls.form_2, min_cardinality=2, max_cardinality=3
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_form_1, form=cls.form_3, min_cardinality=3, max_cardinality=3
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_form_2, form=cls.form_4, min_cardinality=4, max_cardinality=5
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_form_2, form=cls.form_5, min_cardinality=5, max_cardinality=6
                ),
            ]
        )

        cls.mission_out_1 = MissionOrgUnitType.objects.create(
            name="mission_out_1", account=cls.account, org_unit_type=cls.out, min_cardinality=1, max_cardinality=3
        )
        cls.mission_out_2 = MissionOrgUnitType.objects.create(
            name="mission_out_2", account=cls.account, org_unit_type=cls.out_2, min_cardinality=2, max_cardinality=4
        )
        cls.mission_out_3 = MissionOrgUnitType.objects.create(
            name="mission_out_3", account=cls.other_account, org_unit_type=cls.out_other_account
        )

        MissionFormThroughForm.objects.bulk_create(
            [
                MissionFormThroughForm(
                    mission_form=cls.mission_out_1, form=cls.form_1, min_cardinality=1, max_cardinality=3
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_out_1, form=cls.form_2, min_cardinality=2, max_cardinality=3
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_out_2, form=cls.form_3, min_cardinality=3, max_cardinality=3
                ),
            ]
        )

        cls.mission_et_1 = MissionEntityType.objects.create(
            name="mission_et_1", account=cls.account, entity_type=cls.et
        )
        cls.mission_et_2 = MissionEntityType.objects.create(
            name="mission_et_2", account=cls.account, entity_type=cls.et_2
        )
        cls.mission_et_3 = MissionEntityType.objects.create(
            name="mission_et_3", account=cls.other_account, entity_type=cls.et_other_account
        )

        MissionFormThroughForm.objects.bulk_create(
            [
                MissionFormThroughForm(
                    mission_form=cls.mission_et_1, form=cls.form_1, min_cardinality=1, max_cardinality=3
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_et_1, form=cls.form_2, min_cardinality=2, max_cardinality=3
                ),
                MissionFormThroughForm(
                    mission_form=cls.mission_et_2, form=cls.form_3, min_cardinality=3, max_cardinality=3
                ),
            ]
        )

        # deleted missions
        cls.soft_deleted_mission = MissionForm.objects.create(name="soft_deleted_mission_form", account=cls.account)
        cls.soft_deleted_mission.delete()

        # planning

        cls.team = Team.objects.create(project=cls.project, name="team1", manager=cls.user_account_write_perm)
        cls.org_unit = OrgUnit.objects.create(name="Test Country", org_unit_type=cls.out)

        cls.planning = Planning.objects.create(
            name="planning", org_unit=cls.org_unit, project=cls.project, team=cls.team
        )
        cls.planning.missions.add(cls.mission_form_1)
        cls.planning.missions.add(cls.mission_out_1)

        cls.planning_2 = Planning.objects.create(
            name="planning_2", org_unit=cls.org_unit, project=cls.project, team=cls.team
        )

        cls.planning_3 = Planning.objects.create(
            name="planning_3", org_unit=cls.org_unit, project=cls.project, team=cls.team
        )
        cls.planning_3.missions.add(cls.mission_et_1)

    def assertValidData(self, data, expected_length):
        self.assertValidListData(list_data=data, paginated=True, results_key="results", expected_length=expected_length)
        self.assertResponseCompliantToSwagger(data, "PaginatedMissionPolymorphicListList")

    def test_permissions(self):
        res = self.client.get(reverse("missions-list"))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.user_account_no_perm)
        res = self.client.get(reverse("missions-list"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.user_account_read_perm)
        res = self.client.get(reverse("missions-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.user_account_write_perm)
        res = self.client.get(reverse("missions-list"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.superuser)
        res = self.client.get(reverse("missions-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_num_queries(self):
        self.client.force_authenticate(self.user_account_read_perm)

        ContentType.objects.clear_cache()

        with self.assertNumQueries(11):
            res = self.client.get(reverse("missions-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidData(res_data, 6)

    def test_filters(self):
        self.client.force_authenticate(self.user_account_read_perm)

        res = self.client.get(reverse("missions-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidData(res_data, 6)

        with self.subTest("Mission type filter"):
            res = self.client.get(reverse("missions-list"), data={"mission_type": MissionType.FORM_FILLING})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 2)

            self.assertCountEqual(
                [x["id"] for x in res_data["results"]], [self.mission_form_1.pk, self.mission_form_2.pk]
            )

            res = self.client.get(reverse("missions-list"), data={"mission_type": MissionType.ORG_UNIT_AND_FORM})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 2)

            self.assertCountEqual(
                [x["id"] for x in res_data["results"]], [self.mission_out_1.pk, self.mission_out_2.pk]
            )

            res = self.client.get(reverse("missions-list"), data={"mission_type": MissionType.ENTITY_AND_FORM})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 2)

            self.assertCountEqual([x["id"] for x in res_data["results"]], [self.mission_et_1.pk, self.mission_et_2.pk])

        with self.subTest("Search filter"):
            res = self.client.get(reverse("missions-list"), data={"search": "MISSION_FORM"})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 2)

            self.assertCountEqual(
                [x["id"] for x in res_data["results"]], [self.mission_form_1.pk, self.mission_form_2.pk]
            )

            res = self.client.get(reverse("missions-list"), data={"search": "mission_form"})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 2)

            self.assertCountEqual(
                [x["id"] for x in res_data["results"]], [self.mission_form_1.pk, self.mission_form_2.pk]
            )

        with self.subTest("Planning ids"):
            res = self.client.get(reverse("missions-list"), data={"planning_ids": f"{self.planning.pk}"})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 2)
            self.assertCountEqual(
                [x["id"] for x in res_data["results"]], [self.mission_form_1.pk, self.mission_out_1.pk]
            )

            res = self.client.get(reverse("missions-list"), data={"planning_ids": f"{self.planning_2.pk}"})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 0)

            res = self.client.get(
                reverse("missions-list"), data={"planning_ids": f"{self.planning.pk},{self.planning_3.pk}"}
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 3)
            self.assertCountEqual(
                [x["id"] for x in res_data["results"]],
                [self.mission_form_1.pk, self.mission_out_1.pk, self.mission_et_1.pk],
            )

            res = self.client.get(reverse("missions-list"), data={"planning_ids": "10000"})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidData(res_data, 0)

    def test_should_see_missions_belonging_to_account(self):
        self.client.force_authenticate(self.user_account_read_perm)

        res = self.client.get(reverse("missions-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidData(res_data, 6)

        results_pk = [x["id"] for x in res_data["results"]]
        self.assertNotIn(self.mission_et_3.pk, results_pk)
        self.assertNotIn(self.mission_out_3.pk, results_pk)
        self.assertNotIn(self.mission_form_3.pk, results_pk)

    def test_should_not_see_soft_deleted_mission(self):
        self.assertIsNotNone(self.soft_deleted_mission.deleted_at)

        self.client.force_authenticate(self.user_account_read_perm)
        res = self.client.get(reverse("missions-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidData(res_data, 6)
        results_pk = [x["id"] for x in res_data["results"]]
        self.assertNotIn(self.soft_deleted_mission.pk, results_pk)

    def test_list(self):
        self.client.force_authenticate(self.user_account_read_perm)

        res = self.client.get(reverse("missions-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidData(res_data, 6)

        results = res_data["results"]

        first_result = results[0]

        self.assertEqual(first_result["id"], self.mission_form_1.pk)
        self.assertEqual(first_result["mission_type"], MissionType.FORM_FILLING.value)
        self.assertEqual(first_result["forms_count"], 3)
        self.assertIsNotNone(first_result["created_at"])

        second_result = results[1]

        self.assertEqual(second_result["id"], self.mission_form_2.pk)
        self.assertEqual(second_result["mission_type"], MissionType.FORM_FILLING.value)
        self.assertEqual(second_result["forms_count"], 2)
        self.assertIsNotNone(second_result["created_at"])

        third_result = results[2]
        self.assertEqual(third_result["id"], self.mission_out_1.pk)
        self.assertEqual(third_result["mission_type"], MissionType.ORG_UNIT_AND_FORM.value)
        self.assertEqual(third_result["forms_count"], 2)
        self.assertEqual(third_result["org_unit_type"], {"id": self.out.pk, "name": self.out.name})
        self.assertIsNotNone(third_result["created_at"])

        fourth_result = results[3]
        self.assertEqual(fourth_result["id"], self.mission_out_2.pk)
        self.assertEqual(fourth_result["mission_type"], MissionType.ORG_UNIT_AND_FORM.value)
        self.assertEqual(fourth_result["forms_count"], 1)
        self.assertEqual(fourth_result["org_unit_type"], {"id": self.out_2.pk, "name": self.out_2.name})
        self.assertIsNotNone(fourth_result["created_at"])

        fifth_result = results[4]
        self.assertEqual(fifth_result["id"], self.mission_et_1.pk)
        self.assertEqual(fifth_result["mission_type"], MissionType.ENTITY_AND_FORM.value)
        self.assertEqual(fifth_result["forms_count"], 2)
        self.assertEqual(fifth_result["entity_type"], {"id": self.et.pk, "name": self.et.name})
        self.assertIsNotNone(fifth_result["created_at"])

        sixth_result = results[5]
        self.assertEqual(sixth_result["id"], self.mission_et_2.pk)
        self.assertEqual(sixth_result["mission_type"], MissionType.ENTITY_AND_FORM.value)
        self.assertEqual(sixth_result["forms_count"], 1)
        self.assertEqual(sixth_result["entity_type"], {"id": self.et_2.pk, "name": self.et_2.name})
        self.assertIsNotNone(sixth_result["created_at"])
