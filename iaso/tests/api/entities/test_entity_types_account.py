import json

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import SimpleTestCase
from rest_framework import status

from hat.audit.models import ENTITY_TYPE_API, Modification
from iaso import models as m
from iaso.api.entity_types import codify
from iaso.permissions.core_permissions import CORE_ENTITY_TYPE_WRITE_PERMISSION
from iaso.test import APITestCase


BASE_URL = "/api/entitytypes/"


class CodifyTestCase(SimpleTestCase):
    def test_codify(self):
        cases = {
            ("Pregnant woman", 7): "pregnant_woman_7",
            ("Enfant âgé de moins de 5 ans", 12): "enfant_age_de_moins_de_5_ans_12",
            ("HOUSEHOLD", 1): "household_1",
        }
        for (name, account_id), expected in cases.items():
            with self.subTest(name):
                self.assertEqual(codify(name, account_id), expected)


class EntityTypeAccountAPITestCase(APITestCase):
    """The account of an entity type is the account of the user who writes it, never one sent by the client."""

    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        cls.france = m.Account.objects.create(name="France")

        cls.belgium_project = m.Project.objects.create(
            name="Belgium households", app_id="be.households", account=cls.belgium
        )
        cls.france_project = m.Project.objects.create(
            name="France households", app_id="fr.households", account=cls.france
        )
        cls.belgium_form = m.Form.objects.create(name="Belgium household registration")
        cls.belgium_form.projects.add(cls.belgium_project)
        cls.france_form = m.Form.objects.create(name="France household registration")
        cls.france_form.projects.add(cls.france_project)

        cls.belgium_type = m.EntityType.objects.create(
            name="Household", code="household_be", reference_form=cls.belgium_form, account=cls.belgium
        )
        cls.france_type = m.EntityType.objects.create(
            name="Household", code="household_fr", reference_form=cls.france_form, account=cls.france
        )

        cls.user = cls.create_user_with_profile(
            username="brussels", account=cls.belgium, permissions=[CORE_ENTITY_TYPE_WRITE_PERMISSION]
        )
        cls.reader = cls.create_user_with_profile(username="ghent", account=cls.belgium)
        cls.superuser_without_profile = User.objects.create(username="root", is_superuser=True, is_staff=True)

    def configure_belgium_type(self):
        m.EntityType.objects.filter(pk=self.belgium_type.pk).update(
            fields_list_view=["name", "age"],
            fields_detail_info_view=["name", "age", "phone"],
            fields_duplicate_search=["name"],
            prevent_add_if_duplicate_found=True,
        )

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    @staticmethod
    def entity_type_state(entity_type):
        entity_type = m.EntityType.objects.get(pk=entity_type.pk)
        return {
            "name": entity_type.name,
            "code": entity_type.code,
            "reference_form_id": entity_type.reference_form_id,
            "account_id": entity_type.account_id,
            "fields_list_view": entity_type.fields_list_view,
            "fields_detail_info_view": entity_type.fields_detail_info_view,
            "fields_duplicate_search": entity_type.fields_duplicate_search,
            "prevent_add_if_duplicate_found": entity_type.prevent_add_if_duplicate_found,
        }

    def test_create_uses_the_user_account_not_the_one_sent(self):
        payload = {"name": "Pregnant woman", "reference_form": self.belgium_form.pk, "account": self.france.pk}

        response = self.client.post(BASE_URL, data=payload, format="json")

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        created = m.EntityType.objects.get(name="Pregnant woman")
        self.assertEqual(created.account, self.belgium)
        self.assertEqual(created.code, f"pregnant_woman_{self.belgium.pk}")
        self.assertFalse(m.EntityType.objects.filter(account=self.france, name="Pregnant woman").exists())

    def test_create_without_account_uses_the_user_account(self):
        payload = {"name": "Pregnant woman", "reference_form": self.belgium_form.pk}

        response = self.client.post(BASE_URL, data=payload, format="json")

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        created = m.EntityType.objects.get(name="Pregnant woman")
        self.assertEqual(created.account, self.belgium)
        self.assertEqual(created.code, f"pregnant_woman_{self.belgium.pk}")

    def test_create_from_a_form_encoded_body(self):
        payload = {"name": "Pregnant woman", "reference_form": self.belgium_form.pk}

        response = self.client.post(
            BASE_URL, data=payload, format="multipart"
        )  # request.data is an immutable QueryDict

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        created = m.EntityType.objects.get(name="Pregnant woman")
        self.assertEqual(created.account, self.belgium)
        self.assertEqual(created.code, f"pregnant_woman_{self.belgium.pk}")

    def test_create_ignores_the_code_sent(self):
        payload = {"name": "Pregnant woman", "reference_form": self.belgium_form.pk, "code": "household_fr"}

        response = self.client.post(BASE_URL, data=payload, format="json")

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(m.EntityType.objects.get(name="Pregnant woman").code, f"pregnant_woman_{self.belgium.pk}")

    def test_create_without_a_name_is_rejected(self):
        response = self.client.post(BASE_URL, data={"reference_form": self.belgium_form.pk}, format="json")

        self.assertHasError(self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), "name")
        self.assertEqual(m.EntityType.objects.filter(account=self.belgium).count(), 1)

    def test_user_without_profile_is_forbidden(self):
        """A superuser passes every has_perm check, but has no account to scope entity types to."""
        self.client.force_authenticate(self.superuser_without_profile)
        before = self.entity_type_state(self.belgium_type)
        detail_url = f"{BASE_URL}{self.belgium_type.pk}/"
        requests = {
            "list": lambda: self.client.get(BASE_URL),
            "retrieve": lambda: self.client.get(detail_url),
            "create": lambda: self.client.post(BASE_URL, data={"name": "Pregnant woman"}, format="json"),
            "partial_update": lambda: self.client.patch(detail_url, data={"name": "Renamed"}, format="json"),
            "destroy": lambda: self.client.delete(detail_url),
        }
        for action, send in requests.items():
            with self.subTest(action):
                self.assertJSONResponse(send(), status.HTTP_403_FORBIDDEN)

        self.assertEqual(self.entity_type_state(self.belgium_type), before)
        self.assertFalse(m.EntityType.objects.filter(name="Pregnant woman").exists())

    def test_user_without_write_permission_can_read_but_not_write(self):
        self.client.force_authenticate(self.reader)
        before = self.entity_type_state(self.belgium_type)
        detail_url = f"{BASE_URL}{self.belgium_type.pk}/"

        listed = self.assertJSONResponse(self.client.get(BASE_URL), status.HTTP_200_OK)
        self.assertEqual([t["id"] for t in listed], [self.belgium_type.pk])
        retrieved = self.assertJSONResponse(self.client.get(detail_url), status.HTTP_200_OK)
        self.assertEqual(retrieved["id"], self.belgium_type.pk)

        writes = {
            "create": lambda: self.client.post(BASE_URL, data={"name": "Pregnant woman"}, format="json"),
            "partial_update": lambda: self.client.patch(detail_url, data={"name": "Renamed"}, format="json"),
            "destroy": lambda: self.client.delete(detail_url),
        }
        for action, send in writes.items():
            with self.subTest(action):
                self.assertJSONResponse(send(), status.HTTP_403_FORBIDDEN)

        self.assertEqual(self.entity_type_state(self.belgium_type), before)
        self.assertFalse(m.EntityType.objects.filter(name="Pregnant woman").exists())

    def test_create_with_a_name_already_used_in_the_account_is_rejected(self):
        payload = {"name": "Household", "reference_form": self.belgium_form.pk}

        response = self.client.post(BASE_URL, data=payload, format="json")

        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(m.EntityType.objects.filter(account=self.belgium, name="Household").count(), 1)

    def test_create_with_a_form_of_another_account_is_rejected(self):
        payload = {"name": "Pregnant woman", "reference_form": self.france_form.pk}

        response = self.client.post(BASE_URL, data=payload, format="json")

        self.assertHasError(self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), "reference_form")
        self.assertFalse(m.EntityType.objects.filter(name="Pregnant woman").exists())

    def test_partial_update_of_another_account_type_is_not_found(self):
        before = self.entity_type_state(self.france_type)

        response = self.client.patch(
            f"{BASE_URL}{self.france_type.pk}/", data={"name": "Renamed", "fields_list_view": ["name"]}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.entity_type_state(self.france_type), before)

    def test_partial_update_of_own_type(self):
        response = self.client.patch(
            f"{BASE_URL}{self.belgium_type.pk}/", data={"name": "Renamed", "fields_list_view": ["name"]}, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.belgium_type.refresh_from_db()
        self.assertEqual(self.belgium_type.name, "Renamed")
        self.assertEqual(self.belgium_type.fields_list_view, ["name"])
        self.assertEqual(self.belgium_type.account, self.belgium)

    def test_partial_update_with_a_name_already_used_in_the_account_is_rejected(self):
        patient = m.EntityType.objects.create(name="Patient", code="patient_be", account=self.belgium)
        before = self.entity_type_state(patient)

        response = self.client.patch(f"{BASE_URL}{patient.pk}/", data={"name": "Household"}, format="json")

        self.assertHasError(self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), "name")
        self.assertEqual(self.entity_type_state(patient), before)

    def test_partial_update_with_a_name_used_in_another_account_is_allowed(self):
        patient = m.EntityType.objects.create(name="Patient", code="patient_be", account=self.belgium)
        m.EntityType.objects.create(name="Pregnant woman", code="pregnant_woman_fr", account=self.france)

        response = self.client.patch(f"{BASE_URL}{patient.pk}/", data={"name": "Pregnant woman"}, format="json")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.entity_type_state(patient)["name"], "Pregnant woman")

    def test_partial_update_keeping_its_own_name_is_allowed(self):
        response = self.client.patch(
            f"{BASE_URL}{self.belgium_type.pk}/",
            data={"name": "Household", "fields_list_view": ["name"]},
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.entity_type_state(self.belgium_type)["fields_list_view"], ["name"])

    def test_partial_update_only_changes_the_fields_sent(self):
        self.configure_belgium_type()
        before = self.entity_type_state(self.belgium_type)

        response = self.client.patch(f"{BASE_URL}{self.belgium_type.pk}/", data={"name": "Renamed"}, format="json")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.entity_type_state(self.belgium_type), {**before, "name": "Renamed"})

    def test_partial_update_without_a_name(self):
        self.configure_belgium_type()
        before = self.entity_type_state(self.belgium_type)

        response = self.client.patch(
            f"{BASE_URL}{self.belgium_type.pk}/", data={"prevent_add_if_duplicate_found": False}, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.entity_type_state(self.belgium_type), {**before, "prevent_add_if_duplicate_found": False})

    def test_partial_update_with_null_clears_a_field(self):
        self.configure_belgium_type()
        before = self.entity_type_state(self.belgium_type)

        response = self.client.patch(
            f"{BASE_URL}{self.belgium_type.pk}/", data={"fields_duplicate_search": None}, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.entity_type_state(self.belgium_type), {**before, "fields_duplicate_search": None})

    def test_partial_update_with_the_full_object_read_from_the_api(self):
        """What the web dialog and iaso-campaign-kit do: GET the type, change some values, PATCH it all back."""
        self.configure_belgium_type()
        before = self.entity_type_state(self.belgium_type)
        detail_url = f"{BASE_URL}{self.belgium_type.pk}/"
        body = self.assertJSONResponse(self.client.get(detail_url), status.HTTP_200_OK)

        body["fields_list_view"] = ["name"]
        response = self.client.patch(detail_url, data=body, format="json")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.entity_type_state(self.belgium_type), {**before, "fields_list_view": ["name"]})

    def test_partial_update_does_not_change_code_reference_form_or_account(self):
        other_form = m.Form.objects.create(name="Belgium household follow-up")
        other_form.projects.add(self.belgium_project)
        before = self.entity_type_state(self.belgium_type)
        payload = {"code": "renamed_code", "reference_form": other_form.pk, "account": self.france.pk}

        response = self.client.patch(f"{BASE_URL}{self.belgium_type.pk}/", data=payload, format="json")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.entity_type_state(self.belgium_type), before)

    def test_update_is_not_allowed(self):
        before = self.entity_type_state(self.belgium_type)
        payload = {"name": "Renamed", "reference_form": self.france_form.pk, "account": self.france.pk}

        response = self.client.put(f"{BASE_URL}{self.belgium_type.pk}/", data=payload, format="json")

        self.assertJSONResponse(response, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.entity_type_state(self.belgium_type), before)

    def test_delete_of_another_account_type_is_not_found(self):
        response = self.client.delete(f"{BASE_URL}{self.france_type.pk}/")

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
        self.assertTrue(m.EntityType.objects.filter(pk=self.france_type.pk).exists())

    def test_delete_of_own_type(self):
        response = self.client.delete(f"{BASE_URL}{self.belgium_type.pk}/")

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(m.EntityType.objects.filter(pk=self.belgium_type.pk).exists())

    def test_delete_of_a_type_with_entities_is_refused(self):
        m.Entity.objects.create(name="Dupont family", entity_type=self.belgium_type, account=self.belgium)

        response = self.client.delete(f"{BASE_URL}{self.belgium_type.pk}/")

        res = self.assertJSONResponse(response, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(res["detail"], "Cannot delete EntityType as it is linked to one or more Entitys")
        self.assertTrue(m.EntityType.objects.filter(pk=self.belgium_type.pk).exists())


class EntityTypeAuditAPITestCase(APITestCase):
    """Every write through the entity types API leaves a `Modification`."""

    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        cls.belgium_project = m.Project.objects.create(
            name="Belgium households", app_id="be.households", account=cls.belgium
        )
        cls.belgium_form = m.Form.objects.create(name="Belgium household registration")
        cls.belgium_form.projects.add(cls.belgium_project)
        cls.household = m.EntityType.objects.create(
            name="Household", code="household_be", reference_form=cls.belgium_form, account=cls.belgium
        )
        cls.user = cls.create_user_with_profile(
            username="brussels", account=cls.belgium, permissions=[CORE_ENTITY_TYPE_WRITE_PERMISSION]
        )

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    @staticmethod
    def modifications_of(entity_type_id):
        return list(
            Modification.objects.filter(
                content_type=ContentType.objects.get_for_model(m.EntityType), object_id=str(entity_type_id)
            )
        )

    def assertSingleModification(self, entity_type_id) -> Modification:
        modifications = self.modifications_of(entity_type_id)
        self.assertEqual(len(modifications), 1, f"expected one Modification for entity type {entity_type_id}")
        modification = modifications[0]
        self.assertEqual(modification.source, ENTITY_TYPE_API)
        self.assertEqual(modification.user, self.user)
        return modification

    @staticmethod
    def fields(serialized_instance):
        return serialized_instance[0]["fields"]

    def test_create_is_audited(self):
        payload = {"name": "Pregnant woman", "reference_form": self.belgium_form.pk}

        self.assertJSONResponse(self.client.post(BASE_URL, data=payload, format="json"), status.HTTP_201_CREATED)

        created = m.EntityType.objects.get(name="Pregnant woman")
        modification = self.assertSingleModification(created.pk)
        self.assertEqual(modification.past_value, [])
        self.assertEqual(self.fields(modification.new_value)["name"], "Pregnant woman")
        self.assertEqual(self.fields(modification.new_value)["code"], f"pregnant_woman_{self.belgium.pk}")
        self.assertEqual(self.fields(modification.new_value)["account"], self.belgium.pk)

    def test_partial_update_is_audited(self):
        response = self.client.patch(
            f"{BASE_URL}{self.household.pk}/", data={"name": "Family", "fields_list_view": ["name"]}, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        modification = self.assertSingleModification(self.household.pk)
        self.assertEqual(self.fields(modification.past_value)["name"], "Household")
        self.assertIsNone(self.fields(modification.past_value)["fields_list_view"])
        self.assertEqual(self.fields(modification.new_value)["name"], "Family")
        # Django's serializer stores an ArrayField as a JSON string
        self.assertEqual(json.loads(self.fields(modification.new_value)["fields_list_view"]), ["name"])

    def test_delete_is_audited(self):
        self.assertEqual(self.client.delete(f"{BASE_URL}{self.household.pk}/").status_code, status.HTTP_204_NO_CONTENT)

        self.assertFalse(m.EntityType.objects.filter(pk=self.household.pk).exists())
        modification = self.assertSingleModification(self.household.pk)
        self.assertEqual(self.fields(modification.past_value)["name"], "Household")
        self.assertEqual(self.fields(modification.past_value)["code"], "household_be")
        self.assertEqual(modification.new_value, [])

    def test_refused_writes_are_not_audited(self):
        m.EntityType.objects.create(name="Patient", code="patient_be", account=self.belgium)
        m.Entity.objects.create(name="Dupont family", entity_type=self.household, account=self.belgium)
        detail_url = f"{BASE_URL}{self.household.pk}/"
        refused = {
            "delete with entities": (lambda: self.client.delete(detail_url), status.HTTP_405_METHOD_NOT_ALLOWED),
            "duplicate name": (
                lambda: self.client.patch(detail_url, data={"name": "Patient"}, format="json"),
                status.HTTP_400_BAD_REQUEST,
            ),
            "invalid create": (lambda: self.client.post(BASE_URL, data={}, format="json"), status.HTTP_400_BAD_REQUEST),
        }
        for case, (send, expected_status) in refused.items():
            with self.subTest(case):
                self.assertEqual(send().status_code, expected_status)

        self.assertFalse(Modification.objects.exists())
