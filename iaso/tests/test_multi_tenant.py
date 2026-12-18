import json

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from iaso.test import APITestCase

from ..models import Account, DataSource, Form, Instance, Organization, OrgUnit, OrgUnitType, Project, SourceVersion
from ..permissions.core_permissions import (
    CORE_FORMS_PERMISSION,
    CORE_MAPPINGS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION,
    CORE_USERS_ADMIN_PERMISSION,
)


class MultiTenantTestCase(APITestCase):
    def setUp(self):
        organization = Organization.objects.create(name="Star Wars")
        source = DataSource.objects.create(name="Jedi Academy", organization=organization)
        version = SourceVersion.objects.create(data_source=source, number=1)
        account = Account.objects.create(name="Star Wars", default_version=version, organization=organization)

        self.project = Project(
            name="Hydroponic gardens", app_id="stars.empire.agriculture.hydroponics", account=account
        )
        self.project.save()

        source.projects.add(self.project)

        unit_type = OrgUnitType(name="Empire", short_name="Emp", organization=organization)
        unit_type.save()
        self.project.unit_types.add(unit_type)

        self.empire_unit_type = unit_type

        unit_type_2 = OrgUnitType(name="Planet", short_name="Plan", organization=organization)
        unit_type_2.save()

        self.project.unit_types.add(unit_type_2)
        unit_type.sub_unit_types.add(unit_type_2)

        self.form = Form(name="Hydroponics study", single_per_period=False)
        self.form.save()
        self.project.forms.add(self.form)

        self.yoda = self.create_user_with_profile(
            username="yoda",
            account=account,
            permissions=[CORE_ORG_UNITS_PERMISSION, CORE_FORMS_PERMISSION, CORE_USERS_ADMIN_PERMISSION],
        )
        self.yoda_client = APIClient()
        self.yoda_client.force_authenticate(user=self.yoda)

        account = Account.objects.create(name="Marvel")
        self.raccoon = self.create_user_with_profile(
            username="raccoon",
            account=account,
            permissions=[CORE_MAPPINGS_PERMISSION, CORE_USERS_ADMIN_PERMISSION, CORE_FORMS_PERMISSION],
        )
        self.raccoon_client = APIClient()
        self.raccoon_client.force_authenticate(user=self.raccoon)

        OrgUnit.objects.create(name="Tatooine", org_unit_type=unit_type_2)

    def test_org_unit_access(self):
        """Checking access to org units based on account"""
        yoda_client = self.yoda_client
        raccoon_client = self.raccoon_client
        planet_unit_type = OrgUnitType.objects.get(name="Planet")
        uuid = "f6ec1671-aa59-4fb2-a4a0-4af80573e2ae"
        name = "Coruscant"
        unit_body = {
            "id": uuid,
            "latitude": 0,
            "created_at": 1565194077692,
            "updated_at": 1565194077693,
            "orgUnitTypeId": planet_unit_type.id,
            "parentId": None,
            "longitude": 0,
            "accuracy": 0,
            "altitude": 0,
            "time": 0,
            "name": name,
        }

        response = yoda_client.post(
            "/api/orgunits/?app_id=stars.empire.agriculture.hydroponics", data=[unit_body], format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        json_response = json.loads(response.content)
        coruscant_id = json_response[0]["id"]

        response = raccoon_client.get("/api/orgunits/", accept="application/json")
        json_response = json.loads(response.content)

        units = json_response["orgUnits"]
        self.assertEqual(len(units), 0)

        response = raccoon_client.get(f"/api/orgunits/{coruscant_id}/", accept="application/json")
        self.assertEqual(
            response.status_code, status.HTTP_404_NOT_FOUND
        )  # raccoon not authorized to see Star Wars data

        response = yoda_client.get(f"/api/orgunits/{coruscant_id}/", accept="application/json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)  # yoda authorized to see Star Wars data

    def test_instance_access(self):
        """Checking access to org units based on account"""

        yoda_client = self.yoda_client
        raccoon_client = self.raccoon_client
        c = APIClient()
        planet_unit_type = OrgUnitType.objects.get(name="Planet")

        unit_uuid = "f6ec1671-aa49-4fb2-a4a0-4af8e573e2ae"
        name = "Kashyyyk"
        unit_body = {
            "id": unit_uuid,
            "latitude": 0,
            "created_at": 1565194077692,
            "updated_at": 1565194077693,
            "orgUnitTypeId": planet_unit_type.id,
            "parentId": None,
            "longitude": 0,
            "accuracy": 0,
            "altitude": 0,
            "time": 0,
            "name": name,
        }

        c.post("/api/orgunits/?app_id=stars.empire.agriculture.hydroponics", data=[unit_body], format="json")
        instance_uuid = "4b7c3954-f69a-4b99-83b1-db73957b32b4"
        name = "Wooooh wooooh woo riii"

        instance_body = [
            {
                "id": instance_uuid,
                "latitude": 4.4,
                "created_at": 1565258153704,
                "updated_at": 1565258153704,
                "orgUnitId": unit_uuid,
                "formId": self.form.id,
                "longitude": 4.4,
                "accuracy": 10,
                "altitude": 100,
                "file": "hydroponics_test_upload.xml",
                "name": name,
            }
        ]

        response = c.post(
            "/api/instances/?app_id=stars.empire.agriculture.hydroponics", data=instance_body, format="json"
        )
        # if you don't provide an app id, the instances will not be added to a project, and consequently, not be shown to anybody
        # notice that the instance won't appear in the /instances/ endpoint until a file is uploaded. You can access it directly through its id, though.

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        instance = Instance.objects.get(uuid=instance_uuid)

        response = yoda_client.get(f"/api/instances/{instance.id}/", accept="application/json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)  # yoda authorized to see Star Wars data

        response = raccoon_client.get(f"/api/instances/{instance.id}/", accept="application/json")
        self.assertEqual(
            response.status_code, status.HTTP_404_NOT_FOUND
        )  # raccoon not authorized to see Star Wars data

        # now uploading the file content, so that it will appear in /instances/ for the Star Wars account
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as fp:
            c.post(
                "/sync/form_upload/",
                {"name": "hydroponics_test_upload.xml", "xml_submission_file": fp},
                format="multipart",
            )

        response = yoda_client.get("/api/instances/", accept="application/json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)  # yoda authorized to see Star Wars data
        content = json.loads(response.content)
        instances = content["instances"]
        found = False
        for instance in instances:
            if instance["uuid"] == instance_uuid:
                found = True

        self.assertTrue(found)  # yoda authorized to see Star Wars data

        response = raccoon_client.get("/api/instances/", accept="application/json")

        content = json.loads(response.content)
        instances = content["instances"]
        found = False
        for instance in instances:
            if instance["uuid"] == instance_uuid:
                found = True

        self.assertFalse(found)  # raccoon not supposed to see Star Wars data

        response = yoda_client.get("/api/devices/", accept="application/json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        content = json.loads(response.content)

        # uploading the xml file should have associated the device id with the project
        self.assertEqual(len(content["results"]), 1)
        self.assertEqual(content["results"][0]["installation_id"], "358544083104930")

        response = raccoon_client.get("/api/devices/", accept="application/json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        content = json.loads(response.content)

        # uploading the xml file should have associated the device id with the project
        self.assertEqual(len(content["results"]), 0)

        # taking the opportunity to test if the filter on hasInstances is working in the search
        response = yoda_client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","hasInstances":"true","orgUnitParentId":null}]&limit=50'
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["orgunits"][0]["name"], "Kashyyyk")

        response = yoda_client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","hasInstances":"false","orgUnitParentId":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 0)

    def test_source_access(self):
        response = self.raccoon_client.get("/api/datasources/", accept="application/json")
        content = json.loads(response.content)
        self.assertEqual(content["sources"], [])
        response = self.yoda_client.get("/api/datasources/", accept="application/json")
        content = json.loads(response.content)
        self.assertEqual(len(content["sources"]), 1)

    def test_profile_access(self):
        response = self.raccoon_client.get(reverse("profiles-list"), data={"fields": ":all"}, accept="application/json")
        content = json.loads(response.content)
        self.assertEqual(content["results"][0]["user_name"], "raccoon")

        response = self.yoda_client.get(reverse("profiles-list"), accept="application/json")
        content = json.loads(response.content)
        self.assertEqual(len(content["results"]), 1)

    def test_version_access(self):
        response = APIClient().get("/api/sourceversions/", accept="application/json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        response = self.raccoon_client.get("/api/sourceversions/", accept="application/json")

        content = json.loads(response.content)
        self.assertEqual(content["versions"], [])

        response = self.yoda_client.get("/api/sourceversions/", accept="application/json")
        content = json.loads(response.content)
        self.assertEqual(len(content["versions"]), 1)
