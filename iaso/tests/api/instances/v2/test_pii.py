import json
import uuid

from django.contrib.auth.models import Group, Permission
from rest_framework import status

from hat.audit.models import Modification
from iaso import models as m
from iaso.permissions.core_permissions import (
    CORE_SUBMISSIONS_PII_PERMISSION,
    CORE_SUBMISSIONS_UPDATE_PERMISSION,
)
from iaso.tests.api.instances.v2.fixtures import URL, InstancesV2TestCase, requires_odk_cli


@requires_odk_cli
class InstancesV2PiiTestCase(InstancesV2TestCase):
    """A form with personal data (all but `population` and `child_age`), read and changed with and without the
    permission to see it. `user`, who created the instance, doesn't have it."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.form.non_pii_fields = ["population", "child_age"]
        cls.form.possible_fields = [{"name": name} for name in ("head_name", "population", "child_name", "child_age")]
        cls.form.save()
        permissions = [CORE_SUBMISSIONS_UPDATE_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION]
        cls.pii_editor = cls.create_user_with_profile(
            username="pii_editor", account=cls.account, permissions=permissions
        )
        cls.role_editor = cls.create_user_with_profile(username="role_editor", account=cls.account)
        role = m.UserRole.objects.create(
            account=cls.account, group=cls.create_group("belgium_pii_editors", permissions)
        )
        cls.role_editor.iaso_profile.user_roles.add(role)
        cls.role_editor.groups.add(role.group)
        cls.superuser = cls.create_user_with_profile(username="root", account=cls.account, is_superuser=True)
        cls.other_editor = cls.create_user_with_profile(
            username="other_editor", account=cls.account, permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION]
        )

    @classmethod
    def create_group(cls, name, permissions):
        group = Group.objects.create(name=name)
        group.permissions.set(Permission.objects.filter(codename__in=[p.codename for p in permissions]))
        return group

    def setUp(self):
        super().setUp()
        self.instance = self.create(uuid=str(uuid.uuid4()), content={"child": [{"child_name": "Bob", "child_age": 2}]})

    def patch(self, body, query=""):
        return self.client.patch(f"{URL}{self.instance.id}/{query}", body, format="json")

    def test_get_hides_personal_data(self):
        data = self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_200_OK)

        self.assertResponseCompliantToSwagger(data, "InstanceV2")
        self.assertEqual(data["content"]["population"], "3")
        self.assertEqual(data["content"]["child"], [{"child_age": "2"}])
        self.assertEqual(data["hidden_fields"], ["head_name", "child_name"])
        for name in ("Alice", "Bob"):
            self.assertNotIn(name, json.dumps(data))

    def test_patch_refused_without_the_permission(self):
        modifications = Modification.objects.count()
        for body in ({"content": {"population": 5}}, {"content": {"double_population": 7}}, {"period": "202612"}):
            for query in ("", "?dry_run=true"):
                with self.subTest(body=body, query=query):
                    data = self.assertJSONResponse(self.patch(body, query), status.HTTP_403_FORBIDDEN)
                    self.assertEqual(set(data), {"detail", "import_id"})
        self.instance.refresh_from_db()
        self.assertEqual((self.instance.json["population"], self.instance.period), ("3", "202611"))
        self.assertEqual(Modification.objects.count(), modifications)

    def test_whoever_sees_personal_data_reads_and_patches_as_usual(self):
        for population, user in enumerate((self.pii_editor, self.role_editor, self.superuser), start=10):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                read = self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_200_OK)
                self.assertEqual((read["content"]["head_name"], read["hidden_fields"]), ("Alice", []))

                data = self.assertJSONResponse(self.patch({"content": {"population": population}}), status.HTTP_200_OK)

                self.assertEqual(data["instance"]["content"]["head_name"], "Alice")
                self.instance.refresh_from_db()
                self.assertEqual(self.instance.json["population"], str(population))

    def test_a_form_without_configuration_is_not_restricted(self):
        m.Form.objects.filter(id=self.form.id).update(non_pii_fields=None)

        read = self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_200_OK)
        self.assertEqual((read["content"]["head_name"], read["hidden_fields"]), ("Alice", []))
        self.assertJSONResponse(self.patch({"content": {"population": 5}}), status.HTTP_200_OK)

    def test_post_doesnt_confirm_a_guess(self):
        sent = self.payload(uuid=self.instance.uuid, content={"child": [{"child_name": "Bob", "child_age": 2}]})
        # a retry of what they sent themselves
        data = self.assertJSONResponse(self.post(sent), status.HTTP_201_CREATED)
        self.assertEqual(data["results"][0]["status"], "unchanged")

        for user, right_guess in ((self.other_editor, "CONFLICT"), (self.pii_editor, "unchanged")):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                result = self.post(sent).json()["results"][0]
                self.assertEqual(result["errors"][0]["code"] if "errors" in result else result["status"], right_guess)
                wrong = self.post({**sent, "content": {"head_name": "Eve"}}).json()["results"][0]
                self.assertEqual(wrong["errors"][0]["code"], "CONFLICT")
        self.assertEqual(m.Instance.objects.count(), 1)
