from importlib import import_module
from unittest import skip

from django.apps import apps

from iaso.models import Organization, OrgUnitType
from iaso.test import IasoMigratorTestCase, TestCase


backfill_migration = import_module("iaso.migrations.0423_backfill_account_organization")


def create_account_with_pyramid(models, name, org_unit_types, organization=None):
    account = models.get_model("iaso", "Account").objects.create(name=name, organization=organization)
    project = models.get_model("iaso", "Project").objects.create(name=name, account=account, app_id=name)
    source = models.get_model("iaso", "DataSource").objects.create(name=name)
    source.projects.set([project])
    version = models.get_model("iaso", "SourceVersion").objects.create(data_source=source, number=1)
    for org_unit_type in org_unit_types:
        models.get_model("iaso", "OrgUnit").objects.create(
            name=f"{name} {org_unit_type.name}", org_unit_type=org_unit_type, version=version
        )
    return account


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class Test0420BackfillAccountOrganization(IasoMigratorTestCase):
    migrate_from = ("iaso", "0422_organization")
    migrate_to = ("iaso", "0423_backfill_account_organization")

    def prepare(self):
        old_apps = self.old_state.apps
        OldOrgUnitType = old_apps.get_model("iaso", "OrgUnitType")
        OldOrganization = old_apps.get_model("iaso", "Organization")

        district = OldOrgUnitType.objects.create(name="District")
        health_facility = OldOrgUnitType.objects.create(name="Health facility")
        region = OldOrgUnitType.objects.create(name="Region")
        country = OldOrgUnitType.objects.create(name="Country")

        create_account_with_pyramid(old_apps, "niger", [district])
        create_account_with_pyramid(old_apps, "DI-Niger", [district, health_facility])
        create_account_with_pyramid(old_apps, "niger malaria", [health_facility])
        create_account_with_pyramid(old_apps, "Mali", [region])
        create_account_with_pyramid(old_apps, "trash", [region])
        create_account_with_pyramid(old_apps, "no pyramid", [])
        already_set = OldOrganization.objects.create(name="Already set")
        create_account_with_pyramid(old_apps, "set by hand", [country], organization=already_set)
        create_account_with_pyramid(old_apps, "joins the hand set one", [country])
        OldOrganization.objects.create(name="Senegal")
        create_account_with_pyramid(old_apps, "Senegal", [])

    def organization_name(self, account_name):
        NewAccount = self.new_state.apps.get_model("iaso", "Account")
        return NewAccount.objects.get(name=account_name).organization.name

    def test_accounts_sharing_org_unit_types_are_grouped_transitively_under_the_oldest(self):
        self.assertEqual(self.organization_name("niger"), "niger")
        self.assertEqual(self.organization_name("DI-Niger"), "niger")
        self.assertEqual(self.organization_name("niger malaria"), "niger")

    def test_trash_is_never_grouped(self):
        self.assertEqual(self.organization_name("Mali"), "Mali")
        self.assertEqual(self.organization_name("trash"), "trash")

    def test_account_without_org_units_gets_its_own_organization(self):
        self.assertEqual(self.organization_name("no pyramid"), "no pyramid")

    def test_existing_organization_is_kept_and_extended_to_its_group(self):
        self.assertEqual(self.organization_name("set by hand"), "Already set")
        self.assertEqual(self.organization_name("joins the hand set one"), "Already set")

    def test_taken_organization_name_gets_a_suffix(self):
        self.assertEqual(self.organization_name("Senegal"), "Senegal (2)")

    def test_every_account_has_an_organization(self):
        NewAccount = self.new_state.apps.get_model("iaso", "Account")
        self.assertFalse(NewAccount.objects.filter(organization__isnull=True).exists())


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class BackfillAccountOrganizationConflictTestCase(TestCase):
    def test_accounts_sharing_types_in_different_organizations_fail_the_migration(self):
        district = OrgUnitType.objects.create(name="District")
        create_account_with_pyramid(apps, "niger", [district], Organization.objects.create(name="Niger"))
        create_account_with_pyramid(apps, "DI-Niger", [district], Organization.objects.create(name="DI-Niger"))

        with self.assertRaisesMessage(RuntimeError, "already belong to different organizations"):
            backfill_migration.backfill_account_organization(apps, None)


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class AccountGroupsTestCase(TestCase):
    def test_union_is_transitive(self):
        groups = backfill_migration.AccountGroups([1, 2, 3, 4])
        groups.union({1, 2})
        groups.union({2, 3})

        self.assertEqual(groups.find(1), groups.find(3))
        self.assertNotEqual(groups.find(1), groups.find(4))
