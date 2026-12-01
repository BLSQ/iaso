from collections import defaultdict

from django.db import migrations
from django.db.models import F


# Same exclusion as 0420: "trash" holds leftovers of other accounts' pyramids,
# its org units must not decide which organization owns a type.
NEVER_GROUPED_ACCOUNT_NAMES = {"trash"}


def single_organization_by_id(pairs, what):
    organization_ids_by_id = defaultdict(set)
    for object_id, organization_id in pairs:
        organization_ids_by_id[object_id].add(organization_id)

    conflicts = {
        object_id: sorted(organization_ids)
        for object_id, organization_ids in organization_ids_by_id.items()
        if len(organization_ids) > 1
    }
    if conflicts:
        raise RuntimeError(f"{what} belong to several organizations (id: organization ids): {conflicts}")

    return {object_id: organization_ids.pop() for object_id, organization_ids in organization_ids_by_id.items()}


def source_organizations(DataSource, Account):
    from_projects = single_organization_by_id(
        DataSource.objects.filter(projects__account__organization__isnull=False)
        .values_list("id", "projects__account__organization_id")
        .distinct(),
        "Data sources linked to projects",
    )
    from_default_versions = single_organization_by_id(
        Account.objects.filter(default_version__isnull=False, organization__isnull=False)
        .exclude(default_version__data_source_id__in=from_projects.keys())
        .values_list("default_version__data_source_id", "organization_id")
        .distinct(),
        "Data sources used as account default version",
    )
    return {**from_default_versions, **from_projects}


def org_unit_type_organizations(OrgUnitType, OrgUnit, trash_organization_ids):
    from_org_units = single_organization_by_id(
        OrgUnit.objects.filter(org_unit_type__isnull=False, version__data_source__organization__isnull=False)
        .exclude(version__data_source__organization_id__in=trash_organization_ids)
        .values_list("org_unit_type_id", "version__data_source__organization_id")
        .distinct(),
        "Org-unit types with org units",
    )

    from_lowest_account = {}
    project_links = (
        OrgUnitType.objects.filter(projects__account__organization__isnull=False)
        .exclude(id__in=from_org_units.keys())
        .order_by("id", "projects__account_id")
        .values_list("id", "projects__account__organization_id")
    )
    for org_unit_type_id, organization_id in project_links:
        from_lowest_account.setdefault(org_unit_type_id, organization_id)

    return {**from_lowest_account, **from_org_units}


def assign_organizations(Model, organization_by_id):
    ids_by_organization = defaultdict(list)
    for object_id, organization_id in organization_by_id.items():
        ids_by_organization[organization_id].append(object_id)
    for organization_id, ids in ids_by_organization.items():
        Model.objects.filter(id__in=ids).update(organization_id=organization_id)


def remove_project_links_from_other_organizations(OrgUnitType):
    OrgUnitType.projects.through.objects.filter(
        orgunittype__organization__isnull=False,
        project__account__organization__isnull=False,
    ).exclude(project__account__organization_id=F("orgunittype__organization_id")).delete()


def backfill_sources_and_types_organization(apps, schema_editor):
    Account = apps.get_model("iaso", "Account")
    DataSource = apps.get_model("iaso", "DataSource")
    OrgUnit = apps.get_model("iaso", "OrgUnit")
    OrgUnitType = apps.get_model("iaso", "OrgUnitType")

    assign_organizations(DataSource, source_organizations(DataSource, Account))

    trash_organization_ids = list(
        Account.objects.filter(name__in=NEVER_GROUPED_ACCOUNT_NAMES).values_list("organization_id", flat=True)
    )
    assign_organizations(OrgUnitType, org_unit_type_organizations(OrgUnitType, OrgUnit, trash_organization_ids))
    remove_project_links_from_other_organizations(OrgUnitType)


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0421_organization_on_sources_and_types"),
    ]

    operations = [
        migrations.RunPython(backfill_sources_and_types_organization, migrations.RunPython.noop),
    ]
