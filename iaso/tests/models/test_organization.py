from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from iaso.models import Account, MetricType, OpenHEXAInstance, OpenHEXAWorkspace, Organization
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


class OrganizationFromAccountMixinTestCase(TestCase):
    """MetricType and OpenHEXAWorkspace take their account's organization when none is given."""

    @classmethod
    def setUpTestData(cls):
        cls.account = Account.objects.create(name="Niger")
        cls.other_organization = Organization.objects.create(name="Other")
        cls.openhexa_instance = OpenHEXAInstance.objects.create(
            name="instance", url="https://oh.example.com", token="t"
        )

    def test_metric_type_takes_its_account_organization(self):
        metric_type = MetricType.objects.create(account=self.account, name="Population", code="POP")

        metric_type.refresh_from_db()
        self.assertEqual(metric_type.organization, self.account.organization)

    def test_openhexa_workspace_takes_its_account_organization(self):
        workspace = OpenHEXAWorkspace.objects.create(
            openhexa_instance=self.openhexa_instance, account=self.account, slug="niger"
        )

        workspace.refresh_from_db()
        self.assertEqual(workspace.organization, self.account.organization)

    def test_given_organization_is_kept(self):
        metric_type = MetricType.objects.create(
            account=self.account, organization=self.other_organization, name="Population", code="POP"
        )

        metric_type.refresh_from_db()
        self.assertEqual(metric_type.organization, self.other_organization)

    def test_save_with_update_fields_persists_the_organization(self):
        metric_type = MetricType.objects.create(account=self.account, name="Population", code="POP")
        MetricType.objects.filter(pk=metric_type.pk).update(organization=None)
        metric_type.refresh_from_db()

        metric_type.name = "Total population"
        metric_type.save(update_fields=["name"])

        metric_type.refresh_from_db()
        self.assertEqual(metric_type.name, "Total population")
        self.assertEqual(metric_type.organization, self.account.organization)

    def test_organization_cannot_be_deleted_while_metric_types_use_it(self):
        MetricType.objects.create(account=self.account, organization=self.other_organization, name="Pop", code="POP")

        with self.assertRaises(ProtectedError):
            self.other_organization.delete()
