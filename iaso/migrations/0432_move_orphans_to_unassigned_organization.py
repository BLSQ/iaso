from django.db import migrations


UNASSIGNED_ORGANIZATION_NAME = "Unassigned"


def unique_organization_name(Organization, name):
    unique_name = name
    suffix = 2
    while Organization.objects.filter(name=unique_name).exists():
        unique_name = f"{name} ({suffix})"
        suffix += 1
    return unique_name


def get_or_create_unassigned_organization(Organization):
    """An organization without accounts named "Unassigned" is reused, so the migration can run again."""
    existing = Organization.objects.filter(name=UNASSIGNED_ORGANIZATION_NAME, accounts__isnull=True).first()
    if existing:
        return existing
    return Organization.objects.create(name=unique_organization_name(Organization, UNASSIGNED_ORGANIZATION_NAME))


def give_every_account_an_organization(Account, Organization):
    for account in Account.objects.filter(organization__isnull=True).order_by("id"):
        account.organization = Organization.objects.create(name=unique_organization_name(Organization, account.name))
        account.save(update_fields=["organization"])


def move_orphans_to_unassigned_organization(apps, schema_editor):
    Account = apps.get_model("iaso", "Account")
    DataSource = apps.get_model("iaso", "DataSource")
    Organization = apps.get_model("iaso", "Organization")
    OrgUnitType = apps.get_model("iaso", "OrgUnitType")

    give_every_account_an_organization(Account, Organization)

    orphan_sources = DataSource.objects.filter(organization__isnull=True)
    orphan_types = OrgUnitType.objects.filter(organization__isnull=True)
    if not orphan_sources.exists() and not orphan_types.exists():
        return
    unassigned = get_or_create_unassigned_organization(Organization)
    orphan_sources.update(organization=unassigned)
    orphan_types.update(organization=unassigned)


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0431_backfill_metric_types_and_openhexa_workspaces_organization"),
    ]

    operations = [
        migrations.RunPython(move_orphans_to_unassigned_organization, migrations.RunPython.noop),
    ]
