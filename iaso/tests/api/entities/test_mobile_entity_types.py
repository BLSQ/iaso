from rest_framework import status

from iaso import models as m
from iaso.test import APITestCase


BASE_URL = "/api/mobile/entitytypes/"
APP_ID = "be.health.households"


class MobileEntityTypesReadOnlyAPITestCase(APITestCase):
    """The mobile entity types API only serves reads: the app never creates, updates or deletes entity types."""

    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        cls.project = m.Project.objects.create(name="Households", app_id=APP_ID, account=cls.belgium)
        cls.form = m.Form.objects.create(name="Household registration")
        cls.form.projects.add(cls.project)
        cls.other_form = m.Form.objects.create(name="Household visit")
        cls.other_form.projects.add(cls.project)
        cls.entity_type = m.EntityType.objects.create(
            name="Household", code="household", reference_form=cls.form, account=cls.belgium
        )
        cls.user = cls.create_user_with_profile(username="brussels", account=cls.belgium)

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    def entity_type_state(self):
        entity_type = m.EntityType.objects.get(pk=self.entity_type.pk)
        return {
            "name": entity_type.name,
            "code": entity_type.code,
            "reference_form_id": entity_type.reference_form_id,
            "account_id": entity_type.account_id,
        }

    def assertMethodNotAllowed(self, method, url, data=None):
        before = self.entity_type_state()
        response = getattr(self.client, method)(f"{url}?app_id={APP_ID}", data, format="json")
        self.assertJSONResponse(response, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.entity_type_state(), before, f"{method.upper()} {url} changed the entity type")
        self.assertEqual(m.EntityType.objects.count(), 1, f"{method.upper()} {url} created or deleted entity types")

    def test_list_and_retrieve_are_allowed(self):
        response = self.client.get(f"{BASE_URL}?app_id={APP_ID}")
        res = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([entity_type["id"] for entity_type in res["results"]], [self.entity_type.pk])

        response = self.client.get(f"{BASE_URL}{self.entity_type.pk}/?app_id={APP_ID}")
        res = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(res["code"], "household")

    def test_entities_of_a_type_are_allowed(self):
        response = self.client.get(f"{BASE_URL}{self.entity_type.pk}/entities/?app_id={APP_ID}")
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_create_is_not_allowed(self):
        self.assertMethodNotAllowed(
            "post", BASE_URL, {"name": "Person", "reference_form": self.form.pk, "account": self.belgium.pk}
        )

    def test_update_is_not_allowed(self):
        detail_url = f"{BASE_URL}{self.entity_type.pk}/"
        data = {"name": "Renamed", "code": "renamed", "reference_form": self.other_form.pk}
        self.assertMethodNotAllowed("put", detail_url, data)
        self.assertMethodNotAllowed("patch", detail_url, data)

    def test_delete_is_not_allowed(self):
        self.assertMethodNotAllowed("delete", f"{BASE_URL}{self.entity_type.pk}/")
