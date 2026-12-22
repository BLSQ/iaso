import typing

from uuid import uuid4

from rest_framework import status

from iaso import models as m
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION
from iaso.test import APITestCase


class DevicesPositionAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        star_wars = m.Account.objects.create(name="Star Wars")

        cls.yoda = cls.create_user_with_profile(username="yoda", account=star_wars, permissions=[CORE_FORMS_PERMISSION])

        cls.project_1 = m.Project.objects.create(
            name="Hydroponic gardens",
            app_id="stars.empire.agriculture.hydroponics",
            account=star_wars,
            needs_authentication=False,
        )

        cls.project_2 = m.Project.objects.create(
            name="New Land Speeder concept",
            app_id="stars.empire.agriculture.land_speeder",
            account=star_wars,
            needs_authentication=True,
        )

        cls.device_1 = m.Device.objects.create(installation_id="device1", account=star_wars)
        cls.device_1.projects.set([cls.project_1])
        cls.device_2 = m.Device.objects.create(installation_id="device2", account=star_wars)
        cls.device_2.projects.set([cls.project_2])

    def test_post_ok_no_auth(self):
        """POST /devicespositions/ without auth: should work"""

        devices_position_body = [
            {
                "device_id": "372",
                "transport": "car",
                "uuid": "4fafc197-054c-4b41-a527-47299f88f9fa",
                "latitude": 6.0,
                "longitude": 2.0,
                "altitude": 115.0,
                "accuracy": 14.6,
                "captured_at": 120000.0,
            }
        ]
        response = self.client.post(
            f"/api/devicespositions/?app_id={self.project_1.app_id}", devices_position_body, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertValidDevicePositionListData(response.json(), 1, with_result_key=False)
        self.assertAPIImport("devicesposition", request_body=devices_position_body, has_problems=False)

    def test_post_ok_no_auth_many(self):
        """POST /devicespositions/ without auth and many positions"""

        devices_position_body = [
            {
                "captured_at": 1590506880 + i,
                "uuid": str(uuid4()),
                "device_id": str(uuid4()),
                "latitude": 0.4,
                "longitude": 44.56,
                "altitude": 33.1,
                "accuracy": 22.5,
                "transport": "foot",
            }
            for i in range(50)
        ]
        response = self.client.post(
            f"/api/devicespositions/?app_id={self.project_1.app_id}", devices_position_body, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertValidDevicePositionListData(response.json(), 50, with_result_key=False)
        self.assertAPIImport("devicesposition", request_body=devices_position_body, has_problems=False)

    def test_post_ko_no_auth(self):
        """POST /devicespositions/ without auth for "authentication required" project"""

        devices_position_body = [
            {
                "device_id": "f1fe21c6-f23d-4d0f-97c7-c2b8b19c8adb",
                "transport": "car",
                "uuid": "e0acfadf-cd17-42c4-8513-a545c767eaad",
                "latitude": 5.0,
                "longitude": 5.0,
                "altitude": 125.0,
                "accuracy": 10.0,
                "captured_at": 120000.0,
            }
        ]
        response = self.client.post(
            f"/api/devicespositions/?app_id={self.project_2.app_id}", devices_position_body, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertDictEqual(response.json(), {"res": "a problem happened, but your data was saved"})
        self.assertAPIImport(
            "devicesposition",
            request_body=devices_position_body,
            has_problems=True,
            exception_contains_string="Could not find project for user",
        )

    def test_post_ok_with_auth(self):
        devices_position_body = [
            {
                "device_id": "f1fe21c6-f23d-4d0f-97c7-c2b8b19c8adb",
                "transport": "car",
                "uuid": "e0acfadf-cd17-42c4-8513-a545c767eaad",
                "latitude": 5.0,
                "longitude": 5.0,
                "altitude": 125.0,
                "accuracy": 10.0,
                "captured_at": 120000.0,
            }
        ]
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            f"/api/devicespositions/?app_id={self.project_2.app_id}", devices_position_body, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertValidDevicePositionListData(response.json(), 1, with_result_key=False)

    def test_post_ko_invalid_device_id(self):
        devices_position_body = [
            {
                "device_id": "",
                "transport": "car",
                "uuid": "e0acfadf-cd17-42c4-8513-a545c767eaad",
                "latitude": 5.0,
                "longitude": 5.0,
                "altitude": 125.0,
                "accuracy": 10.0,
                "captured_at": 120000.0,
            }
        ]
        response = self.client.post(
            f"/api/devicespositions/?app_id={self.project_1.app_id}", devices_position_body, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertDictEqual(response.json(), {"res": "a problem happened, but your data was saved"})
        self.assertAPIImport(
            "devicesposition",
            request_body=devices_position_body,
            has_problems=True,
            exception_contains_string="device_id",
        )

    def test_post_phone_with_a_device_in_two_accounts(self):
        """POST /devicespositions/: the position goes to the device of the project's account"""
        other_account = m.Account.objects.create(name="France")
        m.Device.objects.create(installation_id=self.device_1.installation_id, account=other_account)
        body = [
            {
                "device_id": self.device_1.installation_id,
                "transport": "car",
                "uuid": "0b5c3f4e-6a1d-4f7e-9c2b-8d3e1a2f4b51",
                "latitude": 50.85,
                "longitude": 4.35,
                "altitude": 60.0,
                "accuracy": 5.0,
                "captured_at": 120000.0,
            }
        ]

        response = self.client.post(f"/api/devicespositions/?app_id={self.project_1.app_id}", body, format="json")

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        position = m.DevicePosition.objects.get(uuid=body[0]["uuid"])
        self.assertEqual(position.device, self.device_1)
        self.assertEqual(m.Device.objects.filter(installation_id=self.device_1.installation_id).count(), 2)

    def position(self, device_id: str) -> dict:
        return {
            "device_id": device_id,
            "transport": "car",
            "uuid": str(uuid4()),
            "latitude": 50.85,
            "longitude": 4.35,
            "altitude": 60.0,
            "accuracy": 5.0,
            "captured_at": 120000.0,
        }

    def test_post_with_auth_new_device_is_owned_by_the_user(self):
        """POST /devicespositions/ authenticated, phone known only in another account: new device, owned by the user"""
        other_account = m.Account.objects.create(name="France")
        m.Device.objects.create(installation_id="phone-1", account=other_account)
        self.client.force_authenticate(self.yoda)

        response = self.client.post(
            f"/api/devicespositions/?app_id={self.project_2.app_id}", [self.position("phone-1")], format="json"
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        device = m.Device.objects.get(installation_id="phone-1", account=self.project_2.account)
        self.assertQuerySetEqual(
            m.DeviceOwnership.objects.filter(device__installation_id="phone-1").values_list(
                "device", "user", "project"
            ),
            [(device.id, self.yoda.id, self.project_2.id)],
        )

    def test_post_with_auth_existing_device_gets_no_new_owner(self):
        """POST /devicespositions/ authenticated, device already in the account: ownership unchanged"""
        self.client.force_authenticate(self.yoda)

        response = self.client.post(
            f"/api/devicespositions/?app_id={self.project_2.app_id}",
            [self.position(self.device_2.installation_id)],
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertFalse(m.DeviceOwnership.objects.filter(device=self.device_2).exists())

    def test_get_details_requires_auth(self):
        response = self.client.get(f"/api/devicespositions/1/?app_id={self.project_1.app_id}")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_get_list_requires_auth(self):
        response = self.client.get(f"/api/devicespositions/?app_id={self.project_1.app_id}")
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def assertValidDevicePositionListData(
        self, list_data: typing.Mapping, expected_length: int, with_result_key=True, paginated: bool = False
    ):
        self.assertValidListData(
            list_data=list_data, expected_length=expected_length, results_key=None, paginated=paginated
        )

        device_positions = list_data["devicesposition"] if with_result_key else list_data

        for form_data in device_positions:
            self.assertValidDevicePositionData(form_data)

    def assertValidDevicePositionData(self, form_data: typing.Mapping):
        self.assertHasField(form_data, "uuid", str)
        self.assertHasField(form_data, "transport", str)
        self.assertHasField(form_data, "device_id", str)
        self.assertHasField(form_data, "latitude", float)
        self.assertHasField(form_data, "longitude", float)
        self.assertHasField(form_data, "altitude", float)
        self.assertHasField(form_data, "accuracy", float)
        self.assertHasField(form_data, "captured_at", float)
