from iaso.test import IasoMigratorTestCase


MIGRATE_FROM = ("iaso", "0431_backfill_metric_types_and_openhexa_workspaces_organization")
MIGRATE_TO = ("iaso", "0432_move_orphans_to_unassigned_organization")


class Test0432MoveOrphansToUnassignedOrganization(IasoMigratorTestCase):
    migrate_from = MIGRATE_FROM
    migrate_to = MIGRATE_TO

    def prepare(self):
        old_apps = self.old_state.apps
        Organization = old_apps.get_model("iaso", "Organization")
        Account = old_apps.get_model("iaso", "Account")
        DataSource = old_apps.get_model("iaso", "DataSource")
        OrgUnitType = old_apps.get_model("iaso", "OrgUnitType")

        niger = Organization.objects.create(name="Niger")
        Account.objects.create(name="niger", organization=niger)
        DataSource.objects.create(name="niger pyramid", organization=niger)
        OrgUnitType.objects.create(name="District", organization=niger)
        Account.objects.create(name="no organization")
        DataSource.objects.create(name="orphan pyramid")
        OrgUnitType.objects.create(name="Orphan type")

    def organization_name(self, model_name, name):
        model = self.new_state.apps.get_model("iaso", model_name)
        return model.objects.get(name=name).organization.name

    def test_orphan_sources_and_types_move_to_the_unassigned_organization(self):
        self.assertEqual(self.organization_name("DataSource", "orphan pyramid"), "Unassigned")
        self.assertEqual(self.organization_name("OrgUnitType", "Orphan type"), "Unassigned")

    def test_sources_and_types_with_an_organization_are_unchanged(self):
        self.assertEqual(self.organization_name("DataSource", "niger pyramid"), "Niger")
        self.assertEqual(self.organization_name("OrgUnitType", "District"), "Niger")

    def test_account_without_organization_gets_one_named_after_it(self):
        self.assertEqual(self.organization_name("Account", "no organization"), "no organization")


class Test0432ReusesAnUnassignedOrganizationWithoutAccounts(IasoMigratorTestCase):
    migrate_from = MIGRATE_FROM
    migrate_to = MIGRATE_TO

    def prepare(self):
        old_apps = self.old_state.apps
        old_apps.get_model("iaso", "Organization").objects.create(name="Unassigned")
        old_apps.get_model("iaso", "DataSource").objects.create(name="orphan pyramid")

    def test_existing_unassigned_organization_is_reused(self):
        Organization = self.new_state.apps.get_model("iaso", "Organization")
        self.assertEqual(Organization.objects.filter(name__startswith="Unassigned").count(), 1)
        self.assertEqual(
            self.new_state.apps.get_model("iaso", "DataSource").objects.get().organization.name, "Unassigned"
        )


class Test0432KeepsAnAccountNamedUnassigned(IasoMigratorTestCase):
    migrate_from = MIGRATE_FROM
    migrate_to = MIGRATE_TO

    def prepare(self):
        old_apps = self.old_state.apps
        organization = old_apps.get_model("iaso", "Organization").objects.create(name="Unassigned")
        old_apps.get_model("iaso", "Account").objects.create(name="Unassigned", organization=organization)
        old_apps.get_model("iaso", "OrgUnitType").objects.create(name="Orphan type")

    def test_orphans_go_to_a_new_organization_beside_the_account_one(self):
        orphan_type = self.new_state.apps.get_model("iaso", "OrgUnitType").objects.get()
        self.assertEqual(orphan_type.organization.name, "Unassigned (2)")


class Test0432WithoutOrphans(IasoMigratorTestCase):
    migrate_from = MIGRATE_FROM
    migrate_to = MIGRATE_TO

    def prepare(self):
        old_apps = self.old_state.apps
        niger = old_apps.get_model("iaso", "Organization").objects.create(name="Niger")
        old_apps.get_model("iaso", "DataSource").objects.create(name="niger pyramid", organization=niger)

    def test_no_unassigned_organization_is_created(self):
        Organization = self.new_state.apps.get_model("iaso", "Organization")
        self.assertFalse(Organization.objects.filter(name__startswith="Unassigned").exists())
