from django.core.validators import MinLengthValidator
from django.db import models

from iaso.models.common import CreatedAndUpdatedModel


class OrganizationQuerySet(models.QuerySet):
    def create_with_unique_name(self, name: str) -> "Organization":
        unique_name = name
        suffix = 2
        while self.filter(name=unique_name).exists():
            unique_name = f"{name} ({suffix})"
            suffix += 1
        return self.create(name=unique_name)


class Organization(CreatedAndUpdatedModel):
    """Groups accounts (workspaces) and owns what they share: pyramids, base data layers and configuration."""

    name = models.TextField(unique=True, validators=[MinLengthValidator(1)])

    objects = models.Manager.from_queryset(OrganizationQuerySet)()

    def __str__(self):
        return self.name
