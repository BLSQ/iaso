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


class OrganizationFromAccountMixin(models.Model):
    """
    For models still owned by an account that will move to its organization: `organization` is
    filled from the account when it is empty, so every create path sets it. Nothing reads it yet.
    """

    organization = models.ForeignKey(
        "iaso.Organization", null=True, blank=True, on_delete=models.PROTECT, related_name="%(class)ss"
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.organization_id is None and self.account_id is not None:
            self.organization_id = self.account.organization_id
            update_fields = kwargs.get("update_fields")
            if update_fields is not None and self.organization_id is not None:
                kwargs["update_fields"] = {*update_fields, "organization"}
        return super().save(*args, **kwargs)
