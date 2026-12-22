from unittest import skip

from django.utils import timezone

from iaso.test import IasoMigratorTestCase


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class Test0431BackfillMetricTypesAndOpenhexaWorkspacesOrganization(IasoMigratorTestCase):
    migrate_from = ("iaso", "0430_organization_on_metric_types_and_openhexa_workspaces")
    migrate_to = ("iaso", "0431_backfill_metric_types_and_openhexa_workspaces_organization")

    def prepare(self):
        old_apps = self.old_state.apps
        Organization = old_apps.get_model("iaso", "Organization")
        Account = old_apps.get_model("iaso", "Account")
        MetricType = old_apps.get_model("iaso", "MetricType")
        OpenHEXAInstance = old_apps.get_model("iaso", "OpenHEXAInstance")
        OpenHEXAWorkspace = old_apps.get_model("iaso", "OpenHEXAWorkspace")

        niger_organization = Organization.objects.create(name="Niger")
        other_organization = Organization.objects.create(name="Other")
        niger = Account.objects.create(name="niger", organization=niger_organization)
        di_niger = Account.objects.create(name="DI-Niger", organization=niger_organization)
        no_organization = Account.objects.create(name="no organization")

        MetricType.objects.create(account=niger, name="niger", code="niger")
        MetricType.objects.create(account=di_niger, name="di niger", code="di_niger")
        MetricType.objects.create(account=no_organization, name="no organization", code="no_organization")
        # Already set: kept as is.
        MetricType.objects.create(account=niger, organization=other_organization, name="set", code="set")

        instance = OpenHEXAInstance.objects.create(name="instance", url="https://openhexa.example.com", token="t")
        OpenHEXAWorkspace.objects.create(openhexa_instance=instance, account=niger, slug="niger")
        OpenHEXAWorkspace.objects.create(
            openhexa_instance=instance, account=di_niger, slug="deleted", deleted_at=timezone.now()
        )

    def organization_names(self, model_name, field):
        model = self.new_state.apps.get_model("iaso", model_name)
        return {key: organization for key, organization in model._base_manager.values_list(field, "organization__name")}

    def test_metric_types_take_their_account_organization(self):
        self.assertEqual(
            self.organization_names("MetricType", "code"),
            {"niger": "Niger", "di_niger": "Niger", "no_organization": None, "set": "Other"},
        )

    def test_openhexa_workspaces_take_their_account_organization_even_when_deleted(self):
        self.assertEqual(self.organization_names("OpenHEXAWorkspace", "slug"), {"niger": "Niger", "deleted": "Niger"})
