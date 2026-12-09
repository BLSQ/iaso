from collections import defaultdict

from django.db import migrations


def backfill_organization_from_account(apps, schema_editor):
    """Metric types and OpenHEXA workspaces (soft-deleted ones included) take their account's organization."""
    Account = apps.get_model("iaso", "Account")

    account_ids_by_organization_id = defaultdict(list)
    for account_id, organization_id in Account.objects.exclude(organization_id=None).values_list(
        "id", "organization_id"
    ):
        account_ids_by_organization_id[organization_id].append(account_id)

    for model_name in ["MetricType", "OpenHEXAWorkspace"]:
        model = apps.get_model("iaso", model_name)
        for organization_id, account_ids in account_ids_by_organization_id.items():
            model._base_manager.filter(organization_id=None, account_id__in=account_ids).update(
                organization_id=organization_id
            )


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0428_organization_on_metric_types_and_openhexa_workspaces"),
    ]

    operations = [
        migrations.RunPython(backfill_organization_from_account, migrations.RunPython.noop),
    ]
