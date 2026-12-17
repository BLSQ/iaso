import copy

from rest_framework import status

from hat.audit.models import log_modification
from iaso import models as m
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_PERMISSION
from iaso.test import APITestCase


class InstanceLogsAPITestCase(APITestCase):
    """
    GET /api/instances/<pk>/instance_logs/<log_id>/
    """

    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        cls.belgium_project = m.Project.objects.create(name="Belgium project", account=cls.belgium, app_id="be.app")
        cls.belgium_form = m.Form.objects.create(name="Belgium form")
        cls.belgium_form.projects.set([cls.belgium_project])
        cls.user = cls.create_user_with_profile(
            username="belgium_user", account=cls.belgium, permissions=[CORE_SUBMISSIONS_PERMISSION]
        )
        cls.instance, cls.instance_log = cls.create_edited_instance(
            cls.belgium_form, cls.belgium_project, cls.user, "Namur"
        )
        _, cls.other_instance_log = cls.create_edited_instance(cls.belgium_form, cls.belgium_project, cls.user, "Liège")

        france = m.Account.objects.create(name="France")
        france_project = m.Project.objects.create(name="France project", account=france, app_id="fr.app")
        france_form = m.Form.objects.create(name="France form")
        france_form.projects.set([france_project])
        france_user = cls.create_user_with_profile(username="france_user", account=france)
        _, cls.france_instance_log = cls.create_edited_instance(france_form, france_project, france_user, "Paris")

    @staticmethod
    def create_edited_instance(form, project, user, city):
        instance = m.Instance.objects.create(form=form, project=project, json={"city": city})
        before = copy.deepcopy(instance)
        instance.json = {"city": f"{city} edited"}
        instance.save()
        log = log_modification(before, instance, source="test", user=user)
        return instance, log

    def get_log(self, instance_id, log_id):
        self.client.force_authenticate(self.user)
        return self.client.get(f"/api/instances/{instance_id}/instance_logs/{log_id}/")

    def test_log_of_the_instance(self):
        response = self.get_log(self.instance.pk, self.instance_log.pk)

        result = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(result["id"], self.instance_log.pk)
        self.assertEqual(result["object_id"], str(self.instance.pk))
        self.assertEqual(result["past_value"][0]["fields"]["json"], {"city": "Namur"})
        self.assertEqual(result["new_value"][0]["fields"]["json"], {"city": "Namur edited"})

    def test_log_of_another_instance_of_the_account(self):
        response = self.get_log(self.instance.pk, self.other_instance_log.pk)

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_log_of_an_instance_of_another_account(self):
        response = self.get_log(self.instance.pk, self.france_instance_log.pk)

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_log_of_another_model_with_the_same_object_id(self):
        org_unit = m.OrgUnit.objects.create(id=self.instance.pk, name="Namur")
        before = copy.deepcopy(org_unit)
        org_unit.name = "Namur edited"
        org_unit.save()
        org_unit_log = log_modification(before, org_unit, source="test", user=self.user)
        org_unit_log.refresh_from_db()
        self.assertEqual(org_unit_log.object_id, str(self.instance.pk))

        response = self.get_log(self.instance.pk, org_unit_log.pk)

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
