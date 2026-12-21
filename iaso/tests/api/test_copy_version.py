from rest_framework import status

from beanstalk_worker.services import TestTaskService
from iaso.test import APITestCase

from ...models import Account, DataSource, Organization, OrgUnit, OrgUnitType, Project, SourceVersion, Task
from ...permissions.core_permissions import CORE_DATA_TASKS_PERMISSION, CORE_SOURCE_PERMISSION


class CopyVersionTestCase(APITestCase):
    @classmethod
    def setUp(cls):
        organization = Organization.objects.create(name="Cobra Kai")
        source = DataSource.objects.create(name="Valley Championship", organization=organization)
        old_version = SourceVersion.objects.create(number=1, data_source=source)
        cls.new_version = SourceVersion.objects.create(number=2, data_source=source)

        account = Account(name="Cobra Kai", default_version=cls.new_version, organization=organization)
        account.save()

        cls.project = Project(name="The Show", app_id="com.cobrakai.show", account=account)
        cls.project.save()

        unit_type = OrgUnitType(name="Dojo", short_name="dojo", organization=organization)
        unit_type.save()
        cls.project.unit_types.add(unit_type)
        source.projects.add(cls.project)
        OrgUnit.objects.create(version=old_version, name="Myagi", org_unit_type=unit_type, source_ref="nomercy")
        cls.source = source
        cls.johnny = cls.create_user_with_profile(
            username="johnny", account=account, permissions=[CORE_SOURCE_PERMISSION, CORE_DATA_TASKS_PERMISSION]
        )
        cls.miguel = cls.create_user_with_profile(username="miguel", account=account, permissions=[])
        cls.user_with_data_sources_perms = cls.create_user_with_profile(
            username="user_with_data_sources_perms", account=account, permissions=[CORE_SOURCE_PERMISSION]
        )
        cls.user_with_data_tasks_perms = cls.create_user_with_profile(
            username="user_with_data_tasks_perms", account=account, permissions=[CORE_DATA_TASKS_PERMISSION]
        )

    def test_copy_version(self):
        """Copying a version through the api"""

        self.client.force_authenticate(self.johnny)

        data = {
            "source_source_id": self.source.id,
            "destination_source_id": self.source.id,
            "source_version_number": 1,
            "destination_version_number": 2,
        }

        response = self.client.post("/api/copyversion/", data=data, format="json")
        body = response.json()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertHasField(body, "task", object)
        task = body["task"]
        self.assertEqual(task["status"], "QUEUED")
        task_service = TestTaskService()
        task_service.run_all()
        org_unit_copy = OrgUnit.objects.get(version=self.new_version, name="Myagi")
        self.assertEqual(org_unit_copy.source_ref, "nomercy")
        response = self.client.post("/api/copyversion/", data=data, format="json")

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )  # you can't overwrite a version without setting force=true

        data = {
            "source_source_id": self.source.id,
            "destination_source_id": self.source.id,
            "source_version_number": 1,
            "destination_version_number": 2,
            "force": True,
        }
        response = self.client.post("/api/copyversion/", data=data, format="json")

        self.assertEqual(
            response.status_code, status.HTTP_200_OK
        )  # you can overwrite a version when setting force=true

        response = self.client.get(f"/api/tasks/{task['id']}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.json()
        self.assertEqual(body["status"], "SUCCESS")

    def test_copy_version_unauthorized(self):
        self.client.force_authenticate(self.miguel)
        response = self.client.post("/api/copyversion/", data={}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_with_only_data_sources_permissions(self):
        # user needs  both data_sources and data_tasks permissions
        self.client.force_authenticate(self.user_with_data_sources_perms)
        response = self.client.post("/api/copyversion/", data={}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_user_with_only_data_tasks_permissions(self):
        # user needs  both data_sources and data_tasks permissions
        self.client.force_authenticate(self.user_with_data_sources_perms)
        response = self.client.post("/api/copyversion/", data={}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_self_copy(self):
        self.client.force_authenticate(self.johnny)

        data = {
            "source_source_id": self.source.id,
            "destination_source_id": self.source.id,
            "source_version_number": 1,
            "destination_version_number": 1,
        }

        response = self.client.post("/api/copyversion/", data=data, format="json")

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )  # it's a bad idea to copy a version on itself

    def test_copy_version_kill(self):
        """Copying a version through the api"""

        self.client.force_authenticate(self.johnny)

        data = {
            "source_source_id": self.source.id,
            "destination_source_id": self.source.id,
            "source_version_number": 1,
            "destination_version_number": 2,
        }

        response = self.client.post("/api/copyversion/", data=data, format="json")
        body = response.json()
        task = body["task"]

        self.assertEqual(task["status"], "QUEUED")

        task_model = Task.objects.get(id=task["id"])
        task_model.should_be_killed = True
        task_model.save()

        task_service = TestTaskService()

        task_service.run_all()

        response = self.client.get(f"/api/tasks/{task['id']}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.json()
        self.assertEqual(body["status"], "KILLED")


class CopyVersionAccountTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.belgium = Account.objects.create(name="Belgium")
        cls.belgium_source = DataSource.objects.create(name="Belgium pyramid")
        cls.belgium_version = SourceVersion.objects.create(number=1, data_source=cls.belgium_source)
        cls.belgium_source.projects.add(Project.objects.create(name="Belgium", app_id="be.app", account=cls.belgium))
        OrgUnit.objects.create(version=cls.belgium_version, name="Brussels", source_ref="brussels")
        cls.belgian_user = cls.create_user_with_profile(
            username="belgian", account=cls.belgium, permissions=[CORE_SOURCE_PERMISSION, CORE_DATA_TASKS_PERMISSION]
        )

        cls.france = Account.objects.create(name="France")
        cls.france_source = DataSource.objects.create(name="France pyramid")
        cls.france_version = SourceVersion.objects.create(number=1, data_source=cls.france_source)
        cls.france_source.projects.add(Project.objects.create(name="France", app_id="fr.app", account=cls.france))

    def assertRefused(self, data, error):
        self.client.force_authenticate(self.belgian_user)
        response = self.client.post("/api/copyversion/", data=data, format="json")
        self.assertHasError(self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), "non_field_errors", error)
        self.assertFalse(Task.objects.exists(), "no copy task must be created")
        self.assertEqual(
            list(SourceVersion.objects.filter(data_source=self.france_source).values_list("number", flat=True)),
            [1],
            "no version must be added to the other account's source",
        )

    def test_destination_source_of_another_account_is_refused(self):
        for destination_version_number in [None, 1, 2]:
            with self.subTest(destination_version_number=destination_version_number):
                data = {
                    "source_source_id": self.belgium_source.id,
                    "source_version_number": 1,
                    "destination_source_id": self.france_source.id,
                    "force": True,
                }
                if destination_version_number is not None:
                    data["destination_version_number"] = destination_version_number

                self.assertRefused(data, "Unauthorized destination_source_id")

    def test_source_of_another_account_is_refused(self):
        self.assertRefused(
            {
                "source_source_id": self.france_source.id,
                "source_version_number": 1,
                "destination_source_id": self.belgium_source.id,
            },
            "Unauthorized source_source_id",
        )

    def test_non_integer_destination_version_number_is_a_400(self):
        self.client.force_authenticate(self.belgian_user)
        for destination_version_number in ["abc", "1.5"]:
            with self.subTest(destination_version_number=destination_version_number):
                response = self.client.post(
                    "/api/copyversion/",
                    data={
                        "source_source_id": self.belgium_source.id,
                        "source_version_number": 1,
                        "destination_source_id": self.belgium_source.id,
                        "destination_version_number": destination_version_number,
                    },
                    format="json",
                )

                self.assertHasError(
                    self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), "destination_version_number"
                )
        self.assertFalse(Task.objects.exists(), "no copy task must be created")

    def test_copy_without_destination_creates_the_next_version_of_the_same_source(self):
        self.client.force_authenticate(self.belgian_user)

        response = self.client.post(
            "/api/copyversion/",
            data={"source_source_id": self.belgium_source.id, "source_version_number": 1},
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        TestTaskService().run_all()
        copy = OrgUnit.objects.get(version__data_source=self.belgium_source, version__number=2)
        self.assertEqual(copy.source_ref, "brussels")
