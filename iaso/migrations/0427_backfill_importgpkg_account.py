from collections import defaultdict

from django.db import migrations


def backfill_importgpkg_account(apps, schema_editor):
    """An import goes to the account of its data source's projects; left null when they belong to none or several."""
    ImportGPKG = apps.get_model("iaso", "ImportGPKG")
    DataSource = apps.get_model("iaso", "DataSource")

    account_ids_by_source_id = defaultdict(set)
    for source_id, account_id in DataSource.objects.filter(projects__isnull=False).values_list(
        "id", "projects__account_id"
    ):
        account_ids_by_source_id[source_id].add(account_id)

    source_ids_by_account_id = defaultdict(list)
    for source_id, account_ids in account_ids_by_source_id.items():
        if len(account_ids) == 1:
            source_ids_by_account_id[account_ids.pop()].append(source_id)

    for account_id, source_ids in source_ids_by_account_id.items():
        ImportGPKG.objects.filter(account__isnull=True, data_source_id__in=source_ids).update(account_id=account_id)


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0426_importgpkg_account"),
    ]

    operations = [
        migrations.RunPython(backfill_importgpkg_account, migrations.RunPython.noop),
    ]
