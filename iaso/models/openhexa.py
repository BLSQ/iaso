from django.db import models

from iaso.models.organization import OrganizationFromAccountMixin
from iaso.utils.models.encrypted_text_field import EncryptedTextField
from iaso.utils.models.soft_deletable import (
    DefaultSoftDeletableManager,
    IncludeDeletedSoftDeletableManager,
    OnlyDeletedSoftDeletableManager,
    SoftDeletableModel,
)


class OpenHEXAInstance(models.Model):
    name = models.CharField(max_length=255, unique=True)
    url = models.URLField()
    token = EncryptedTextField()
    description = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "OpenHEXA Instance"
        verbose_name_plural = "OpenHEXA Instances"

    def __str__(self) -> str:
        return f"{self.name} {self.url}"


class OpenHEXAWorkspace(OrganizationFromAccountMixin, SoftDeletableModel):
    class Meta:
        indexes = [
            models.Index(fields=["slug"]),
        ]
        unique_together = ("openhexa_instance", "account", "slug")
        verbose_name = "OpenHEXA Workspace"
        verbose_name_plural = "OpenHEXA Workspaces"

    openhexa_instance = models.ForeignKey(
        OpenHEXAInstance, on_delete=models.CASCADE, related_name="openhexa_workspaces"
    )
    account = models.ForeignKey("iaso.Account", on_delete=models.CASCADE)
    slug = models.SlugField(max_length=255)
    description = models.TextField(null=True, blank=True)
    config = models.JSONField(blank=True, default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Managers
    objects = DefaultSoftDeletableManager()
    objects_only_deleted = OnlyDeletedSoftDeletableManager()
    objects_include_deleted = IncludeDeletedSoftDeletableManager()

    def __str__(self):
        return f"{self.openhexa_instance_id} {self.account_id} {self.slug}"
