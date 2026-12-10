from typing import Optional

from django.core.management.base import CommandError

from iaso.models import DataSource, Organization


def add_organization_argument(parser):
    parser.add_argument(
        "--organization_id",
        type=int,
        required=False,
        help="Organization owning the data source, required when the data source doesn't exist yet",
    )


def get_or_create_data_source(name: str, organization_id: Optional[int]) -> DataSource:
    try:
        return DataSource.objects.get(name=name)
    except DataSource.DoesNotExist:
        pass

    if organization_id is None:
        raise CommandError(f"Data source '{name}' doesn't exist: pass --organization_id to create it")
    try:
        organization = Organization.objects.get(pk=organization_id)
    except Organization.DoesNotExist as e:
        raise CommandError(f"Organization {organization_id} doesn't exist") from e
    return DataSource.objects.create(name=name, organization=organization)
