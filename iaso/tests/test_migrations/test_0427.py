from unittest import skip

from iaso.models import ImportGPKG as CurrentImportGPKG
from iaso.test import IasoMigratorTestCase


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class Test0427BackfillImportGpkgAccount(IasoMigratorTestCase):
    migrate_from = ("iaso", "0426_importgpkg_account")
    migrate_to = ("iaso", "0427_backfill_importgpkg_account")

    def prepare(self):
        old_apps = self.old_state.apps
        Organization = old_apps.get_model("iaso", "Organization")
        Account = old_apps.get_model("iaso", "Account")
        Project = old_apps.get_model("iaso", "Project")
        DataSource = old_apps.get_model("iaso", "DataSource")

        organization = Organization.objects.create(name="Niger")
        niger = Account.objects.create(name="niger", organization=organization)
        di_niger = Account.objects.create(name="DI-Niger", organization=organization)
        niger_project = Project.objects.create(name="niger", account=niger, app_id="niger")
        niger_project_2 = Project.objects.create(name="niger 2", account=niger, app_id="niger2")
        di_niger_project = Project.objects.create(name="DI-Niger", account=di_niger, app_id="di-niger")

        def create_import(source_name, projects):
            source = DataSource.objects.create(name=source_name)
            source.projects.set(projects)
            # Historical ImportGPKG models duplicate `file_size` (injected by SizedFileField, see test_0419): 0427 only
            # moves data, so the current model matches the schema at 0426.
            CurrentImportGPKG.objects.create(data_source_id=source.id, file=f"{source_name}.gpkg")

        create_import("one account", [niger_project, niger_project_2])
        create_import("two accounts", [niger_project, di_niger_project])
        create_import("no project", [])

    def import_account_name(self, source_name):
        ImportGPKG = self.new_state.apps.get_model("iaso", "ImportGPKG")
        account = ImportGPKG.objects.get(data_source__name=source_name).account
        return account.name if account else None

    def test_import_goes_to_the_only_account_using_the_source(self):
        self.assertEqual(self.import_account_name("one account"), "niger")

    def test_import_of_a_source_used_by_several_accounts_stays_unassigned(self):
        self.assertIsNone(self.import_account_name("two accounts"))

    def test_import_of_a_source_without_project_stays_unassigned(self):
        self.assertIsNone(self.import_account_name("no project"))
