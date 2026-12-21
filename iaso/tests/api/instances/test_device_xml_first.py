from rest_framework import status

from iaso import models as m
from iaso.test import APITestCase


INSTALLATION_ID = "358544083104930"  # <deviceid> of the XML fixture
FILE_NAME = "land_speeder.xml"
UUID = "7ff9b3b4-9404-4702-bbe4-efe2407aef02"


class DeviceOfSubmissionUploadedXmlFirstTestCase(APITestCase):
    """The XML reaches /sync/form_upload/ before POST /api/instances/ (network errors): no project yet."""

    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        cls.france = m.Account.objects.create(name="France")
        cls.project = m.Project.objects.create(
            name="Belgium survey", app_id="be.survey", account=cls.belgium, needs_authentication=False
        )
        health_centre = m.OrgUnitType.objects.create(name="Health centre", short_name="HC")
        cls.ixelles = m.OrgUnit.objects.create(name="Ixelles", org_unit_type=health_centre)
        cls.form = m.Form.objects.create(name="Household visit", form_id="household_visit", device_field="deviceid")
        cls.project.forms.add(cls.form)
        cls.france_device = m.Device.objects.create(installation_id=INSTALLATION_ID, account=cls.france)

    def upload_xml(self):
        with open(f"iaso/tests/fixtures/{FILE_NAME}") as xml:
            self.client.post("/sync/form_upload/", {"xml_submission_file": xml}, format="multipart")

    def post_instance(self):
        body = [
            {
                "id": UUID,
                "created_at": 1565258153704,
                "updated_at": 1565258153704,
                "orgUnitId": self.ixelles.id,
                "formId": self.form.id,
                "file": rf"\/storage\/emulated\/0\/odk\/instances\/{FILE_NAME}",
                "name": FILE_NAME,
            }
        ]
        response = self.client.post(f"/api/instances/?app_id={self.project.app_id}", data=body, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_xml_alone_has_no_device(self):
        self.upload_xml()

        instance = m.Instance.objects.get(file_name=FILE_NAME)
        self.assertIsNone(instance.json, "XML not parsed: no form before POST /api/instances/")
        self.assertIsNone(instance.device)
        self.assertEqual(m.Device.objects.filter(installation_id=INSTALLATION_ID).count(), 1)

    def test_instance_posted_first_gets_its_device_from_the_xml(self):
        self.post_instance()

        self.upload_xml()

        instance = m.Instance.objects.get(uuid=UUID)
        self.assertEqual((instance.device.installation_id, instance.device.account), (INSTALLATION_ID, self.belgium))
