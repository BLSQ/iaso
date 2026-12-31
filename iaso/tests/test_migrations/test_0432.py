from iaso.test import IasoMigratorTestCase


class Test0432SyncProjectNeedsAuthentication(IasoMigratorTestCase):
    migrate_from = ("iaso", "0431_backfill_metric_types_and_openhexa_workspaces_organization")
    migrate_to = ("iaso", "0432_sync_project_needs_authentication")

    def prepare(self):
        old_apps = self.old_state.apps
        Account = old_apps.get_model("iaso", "Account")
        FeatureFlag = old_apps.get_model("iaso", "FeatureFlag")
        Project = old_apps.get_model("iaso", "Project")
        ProjectFeatureFlags = old_apps.get_model("iaso", "ProjectFeatureFlags")

        belgium = Account.objects.create(name="Belgium")
        france = Account.objects.create(name="France")
        require_authentication, _created = FeatureFlag.objects.get_or_create(
            code="REQUIRE_AUTHENTICATION",
            defaults={"name": "Authentication"},
        )
        zip_sync, _created = FeatureFlag.objects.get_or_create(
            code="MOBILE_SYNCHRONIZE_WITH_ZIP",
            defaults={"name": "Synchronize with zip"},
        )

        flagged = Project.objects.create(
            name="Belgium flagged",
            account=belgium,
            app_id="be.flagged",
            needs_authentication=False,
        )
        ProjectFeatureFlags.objects.create(project=flagged, featureflag=require_authentication)

        already_set = Project.objects.create(
            name="Belgium already set",
            account=belgium,
            app_id="be.already",
            needs_authentication=True,
        )
        ProjectFeatureFlags.objects.create(project=already_set, featureflag=require_authentication)

        unflagged = Project.objects.create(
            name="France unflagged",
            account=france,
            app_id="fr.unflagged",
            needs_authentication=False,
        )
        ProjectFeatureFlags.objects.create(project=unflagged, featureflag=zip_sync)

        auth_without_flag = Project.objects.create(
            name="France auth without flag",
            account=france,
            app_id="fr.auth",
            needs_authentication=True,
        )
        self.project_ids = {
            "flagged": flagged.id,
            "already_set": already_set.id,
            "unflagged": unflagged.id,
            "auth_without_flag": auth_without_flag.id,
        }

    def test_projects_with_the_authentication_flag_require_authentication(self):
        Project = self.new_state.apps.get_model("iaso", "Project")
        needs_authentication = {
            name: Project.objects.get(id=project_id).needs_authentication
            for name, project_id in self.project_ids.items()
        }
        self.assertEqual(
            needs_authentication,
            {
                "flagged": True,
                "already_set": True,
                "unflagged": False,
                "auth_without_flag": True,
            },
        )
