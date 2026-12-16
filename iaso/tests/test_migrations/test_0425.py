from importlib import import_module
from unittest import skip

from django.apps import apps

from iaso.models import Account, DataSource, OrgUnit, OrgUnitType, Project, SourceVersion
from iaso.test import IasoMigratorTestCase, TestCase


backfill_migration = import_module("iaso.migrations.0425_backfill_sources_and_types_organization")


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class Test0422BackfillSourcesAndTypesOrganization(IasoMigratorTestCase):
    migrate_from = ("iaso", "0424_organization_on_sources_and_types")
    migrate_to = ("iaso", "0425_backfill_sources_and_types_organization")

    def prepare(self):
        old_apps = self.old_state.apps
        Organization = old_apps.get_model("iaso", "Organization")
        Account = old_apps.get_model("iaso", "Account")
        Project = old_apps.get_model("iaso", "Project")
        DataSource = old_apps.get_model("iaso", "DataSource")
        SourceVersion = old_apps.get_model("iaso", "SourceVersion")
        OrgUnitType = old_apps.get_model("iaso", "OrgUnitType")
        OrgUnit = old_apps.get_model("iaso", "OrgUnit")

        def create_account(name):
            organization = Organization.objects.create(name=name)
            account = Account.objects.create(name=name, organization=organization)
            project = Project.objects.create(name=name, account=account, app_id=name)
            return account, project

        def create_version(source_name, projects):
            source = DataSource.objects.create(name=source_name)
            source.projects.set(projects)
            return SourceVersion.objects.create(data_source=source, number=1)

        def create_type(name, projects, versions):
            org_unit_type = OrgUnitType.objects.create(name=name, short_name=name)
            org_unit_type.projects.set(projects)
            for version in versions:
                OrgUnit.objects.create(name=f"{name} unit", org_unit_type=org_unit_type, version=version)

        _, pbf_project = create_account("PBF Mali")
        _, pev_project = create_account("PEVCameroun")
        trash, trash_project = create_account("trash")
        _, later_project = create_account("Later")

        pbf_version = create_version("PBF Mali source", [pbf_project])
        pev_version = create_version("PEVCameroun source", [pev_project])
        trash_version = create_version("trash source", [])
        trash.default_version = trash_version
        trash.save()
        create_version("orphan source", [])

        create_type("PEV district", [pev_project, trash_project], [pev_version, trash_version])
        create_type("PBF zone", [pbf_project, trash_project], [pbf_version])
        create_type("Unused", [later_project, pbf_project], [])
        create_type("Orphan type", [], [])

    def source_organization_name(self, name):
        DataSource = self.new_state.apps.get_model("iaso", "DataSource")
        organization = DataSource.objects.get(name=name).organization
        return organization.name if organization else None

    def org_unit_type(self, name):
        return self.new_state.apps.get_model("iaso", "OrgUnitType").objects.get(name=name)

    def test_source_linked_to_projects_goes_to_their_account_organization(self):
        self.assertEqual(self.source_organization_name("PBF Mali source"), "PBF Mali")

    def test_source_without_project_goes_to_the_account_using_it_as_default_version(self):
        self.assertEqual(self.source_organization_name("trash source"), "trash")

    def test_source_without_project_nor_account_default_stays_unassigned(self):
        self.assertIsNone(self.source_organization_name("orphan source"))

    def test_type_goes_to_the_organization_holding_its_org_units_ignoring_trash(self):
        self.assertEqual(self.org_unit_type("PEV district").organization.name, "PEVCameroun")

    def test_type_without_org_units_goes_to_the_lowest_id_account_organization(self):
        self.assertEqual(self.org_unit_type("Unused").organization.name, "PBF Mali")

    def test_type_without_project_nor_org_units_stays_unassigned(self):
        self.assertIsNone(self.org_unit_type("Orphan type").organization)

    def test_type_links_to_other_organizations_projects_are_removed(self):
        self.assertEqual(list(self.org_unit_type("PBF zone").projects.values_list("name", flat=True)), ["PBF Mali"])
        self.assertEqual(
            list(self.org_unit_type("PEV district").projects.values_list("name", flat=True)), ["PEVCameroun"]
        )
        self.assertEqual(list(self.org_unit_type("Unused").projects.values_list("name", flat=True)), ["PBF Mali"])


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class BackfillSourcesAndTypesConflictTestCase(TestCase):
    def setUp(self):
        self.niger_project = Project.objects.create(name="niger", account=Account.objects.create(name="niger"))
        self.mali_project = Project.objects.create(name="Mali", account=Account.objects.create(name="Mali"))

    def create_version(self, name, projects):
        source = DataSource.objects.create(name=name)
        source.projects.set(projects)
        return SourceVersion.objects.create(data_source=source, number=1)

    def test_source_linked_to_projects_of_two_organizations_fails_the_migration(self):
        self.create_version("shared", [self.niger_project, self.mali_project])

        with self.assertRaisesMessage(RuntimeError, "Data sources linked to projects belong to several organizations"):
            backfill_migration.backfill_sources_and_types_organization(apps, None)

    def test_type_with_org_units_in_two_organizations_fails_the_migration(self):
        district = OrgUnitType.objects.create(name="District")
        for version in (
            self.create_version("niger source", [self.niger_project]),
            self.create_version("Mali source", [self.mali_project]),
        ):
            OrgUnit.objects.create(name="District unit", org_unit_type=district, version=version)

        with self.assertRaisesMessage(RuntimeError, "Org-unit types with org units belong to several organizations"):
            backfill_migration.backfill_sources_and_types_organization(apps, None)
