from collections import defaultdict

from django.db import migrations


# Checked on production on 2026-11-27: "trash" holds leftovers of other accounts' pyramids,
# grouping on them would merge unrelated countries.
NEVER_GROUPED_ACCOUNT_NAMES = {"trash"}


class AccountGroups:
    """Union-find over account ids: accounts sharing an org-unit type end up in the same group."""

    def __init__(self, account_ids):
        self.parent = {account_id: account_id for account_id in account_ids}

    def find(self, account_id):
        while self.parent[account_id] != account_id:
            self.parent[account_id] = self.parent[self.parent[account_id]]
            account_id = self.parent[account_id]
        return account_id

    def union(self, account_ids):
        roots = [self.find(account_id) for account_id in account_ids]
        for root in roots[1:]:
            self.parent[root] = roots[0]


def accounts_by_org_unit_type(OrgUnit, grouped_account_ids):
    pairs = (
        OrgUnit.objects.filter(
            org_unit_type__isnull=False,
            version__data_source__projects__account_id__in=grouped_account_ids,
        )
        .values_list("org_unit_type_id", "version__data_source__projects__account_id")
        .distinct()
    )
    account_ids_by_type = defaultdict(set)
    for org_unit_type_id, account_id in pairs:
        account_ids_by_type[org_unit_type_id].add(account_id)
    return account_ids_by_type


def unique_organization_name(Organization, name):
    unique_name = name
    suffix = 2
    while Organization.objects.filter(name=unique_name).exists():
        unique_name = f"{name} ({suffix})"
        suffix += 1
    return unique_name


def backfill_account_organization(apps, schema_editor):
    Account = apps.get_model("iaso", "Account")
    Organization = apps.get_model("iaso", "Organization")
    OrgUnit = apps.get_model("iaso", "OrgUnit")

    accounts = list(Account.objects.order_by("created_at", "id"))
    grouped_account_ids = [account.id for account in accounts if account.name not in NEVER_GROUPED_ACCOUNT_NAMES]

    groups = AccountGroups([account.id for account in accounts])
    for account_ids in accounts_by_org_unit_type(OrgUnit, grouped_account_ids).values():
        groups.union(account_ids)

    accounts_by_group = defaultdict(list)
    for account in accounts:
        accounts_by_group[groups.find(account.id)].append(account)

    for group in accounts_by_group.values():
        existing_organization_ids = {account.organization_id for account in group if account.organization_id}
        if len(existing_organization_ids) > 1:
            raise RuntimeError(
                f"Accounts {sorted(account.name for account in group)} share org-unit types "
                f"but already belong to different organizations {sorted(existing_organization_ids)}"
            )

        if existing_organization_ids:
            organization_id = existing_organization_ids.pop()
        else:
            oldest_account = group[0]
            organization_id = Organization.objects.create(
                name=unique_organization_name(Organization, oldest_account.name)
            ).id

        Account.objects.filter(
            id__in=[account.id for account in group],
            organization__isnull=True,
        ).update(organization_id=organization_id)


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0422_organization"),
    ]

    operations = [
        migrations.RunPython(backfill_account_organization, migrations.RunPython.noop),
    ]
