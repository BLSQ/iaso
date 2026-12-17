from iaso import models as m
from iaso.test import TestCase


class DeviceOfAccountTestCase(TestCase):
    """A phone used in two accounts has one device per account: lookups must stay in the account."""

    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        cls.france = m.Account.objects.create(name="France")
        cls.belgium_project = m.Project.objects.create(name="Belgium survey", app_id="be.survey", account=cls.belgium)
        cls.france_project = m.Project.objects.create(name="France survey", app_id="fr.survey", account=cls.france)
        cls.form = m.Form.objects.create(name="Household visit", device_field="deviceid")

    def submission(self, installation_id: str) -> m.Instance:
        return m.Instance.objects.create(
            form=self.form, project=self.belgium_project, json={"deviceid": installation_id}
        )

    def test_reuses_the_oldest_device_of_the_account(self):
        oldest = m.Device.objects.create(installation_id="phone-1", account=self.belgium)
        m.Device.objects.create(installation_id="phone-1", account=self.belgium)
        m.Device.objects.create(installation_id="phone-1", account=self.france)

        device, created = m.Device.objects.get_or_create_for_account("phone-1", self.belgium)

        self.assertEqual((device, created), (oldest, False))

    def test_creates_the_device_in_the_account(self):
        m.Device.objects.create(installation_id="phone-1", account=self.france)

        device, created = m.Device.objects.get_or_create_for_account("phone-1", self.belgium)

        self.assertTrue(created)
        self.assertEqual((device.installation_id, device.account), ("phone-1", self.belgium))

    def test_submission_of_a_phone_with_a_device_in_two_accounts(self):
        belgium_device = m.Device.objects.create(installation_id="phone-1", account=self.belgium)
        m.Device.objects.create(installation_id="phone-1", account=self.france)
        instance = self.submission("phone-1")

        instance.convert_device()

        instance.refresh_from_db()
        self.assertEqual(instance.device, belgium_device)
        self.assertQuerySetEqual(belgium_device.projects.all(), [self.belgium_project])

    def test_submission_of_a_phone_known_only_in_another_account(self):
        france_device = m.Device.objects.create(installation_id="phone-1", account=self.france)
        france_device.projects.add(self.france_project)
        instance = self.submission("phone-1")

        instance.convert_device()

        instance.refresh_from_db()
        self.assertNotEqual(instance.device, france_device)
        self.assertEqual((instance.device.installation_id, instance.device.account), ("phone-1", self.belgium))
        self.assertQuerySetEqual(instance.device.projects.all(), [self.belgium_project])
        self.assertQuerySetEqual(france_device.projects.all(), [self.france_project], msg="other account untouched")

    def test_submission_without_project_gets_no_device(self):
        instance = self.submission("phone-1")
        instance.project = None

        instance.convert_device()

        self.assertIsNone(instance.device, "the account is unknown without project")
        self.assertFalse(m.Device.objects.filter(installation_id="phone-1").exists())
