from django.contrib.auth.models import User
from django.urls import reverse

from iaso.models import Account, Organization
from iaso.test import TestCase


class OrganizationAdminTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser("admin", "admin@example.com", "password")
        cls.organization = Organization.objects.create(name="Country")
        cls.account = Account.objects.create(name="Workspace", organization=cls.organization)

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_organization_change_page_lists_its_accounts(self):
        response = self.client.get(reverse("admin:iaso_organization_change", args=[self.organization.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Workspace")

    def test_account_changelist_shows_organization(self):
        response = self.client.get(reverse("admin:iaso_account_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Country")
