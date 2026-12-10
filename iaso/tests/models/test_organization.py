from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from iaso.models import Account, Organization
from iaso.test import TestCase


class OrganizationModelTestCase(TestCase):
    def test_name_unique(self):
        Organization.objects.create(name="Country")
        with self.assertRaises(IntegrityError):
            Organization.objects.create(name="Country")

    def test_account_creation_creates_an_organization_named_after_it(self):
        account = Account.objects.create(name="Account")

        self.assertEqual(account.organization.name, "Account")

    def test_account_creation_keeps_the_given_organization(self):
        organization = Organization.objects.create(name="Country")

        account = Account.objects.create(name="Account", organization=organization)

        self.assertEqual(account.organization, organization)
        self.assertEqual(Organization.objects.count(), 1)

    def test_account_creation_suffixes_a_taken_organization_name(self):
        Organization.objects.create(name="Account")

        account = Account.objects.create(name="Account")

        self.assertEqual(account.organization.name, "Account (2)")

    def test_account_save_with_update_fields_persists_the_created_organization(self):
        """An account left without organization (before the backfill) gets one on its next partial save."""
        account = Account.objects.create(name="Account")
        Account.objects.filter(pk=account.pk).update(organization=None)
        account.refresh_from_db()

        account.name = "Renamed"
        account.save(update_fields=["name"])
        account.refresh_from_db()

        self.assertEqual(account.organization.name, "Renamed")

    def test_failed_account_creation_does_not_leave_an_organization(self):
        Account.objects.create(name="Account")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Account.objects.create(name="Account")

        self.assertEqual(Organization.objects.count(), 1)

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
