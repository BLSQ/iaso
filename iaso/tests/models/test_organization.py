from django.db import IntegrityError
from django.db.models import ProtectedError

from iaso.models import Account, Organization
from iaso.test import TestCase


class OrganizationModelTestCase(TestCase):
    def test_name_unique(self):
        Organization.objects.create(name="Country")
        with self.assertRaises(IntegrityError):
            Organization.objects.create(name="Country")

    def test_account_organization_is_optional(self):
        account = Account.objects.create(name="Account")
        self.assertIsNone(account.organization)

    def test_organization_lists_its_accounts(self):
        organization = Organization.objects.create(name="Country")
        first = Account.objects.create(name="First", organization=organization)
        second = Account.objects.create(name="Second", organization=organization)
        Account.objects.create(name="Other")

        self.assertQuerySetEqual(organization.accounts.order_by("name"), [first, second])

    def test_delete_organization_with_accounts_is_protected(self):
        organization = Organization.objects.create(name="Country")
        Account.objects.create(name="Account", organization=organization)

        with self.assertRaises(ProtectedError):
            organization.delete()
