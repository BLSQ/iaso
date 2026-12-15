from __future__ import annotations

from typing import TYPE_CHECKING

from autoslug import AutoSlugField
from autoslug.utils import crop_slug, get_prepopulated_value
from django.db import models
from django.db.models import Prefetch
from django.db.models.expressions import Case, OuterRef, Subquery, When
from django.utils.translation import gettext_lazy as _


if TYPE_CHECKING:
    from iaso.models import ValidationWorkflow


class CreatedAndUpdatedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ValidationWorkflowArtefactStatus(models.TextChoices):
    APPROVED = "APPROVED", _("Approved")
    REJECTED = "REJECTED", _("Rejected")
    PENDING = "PENDING", _("Pending")


class ValidationWorkflowArtefactQuerySet(models.QuerySet):
    def with_rejection_comment(self):
        from iaso.models import ValidationNode
        from iaso.models.validation_workflow.validation_node import ValidationNodeStatus

        return self.annotate(
            rejection_comment=Case(
                When(
                    general_validation_status=ValidationWorkflowArtefactStatus.REJECTED,
                    then=Subquery(
                        ValidationNode.objects.filter(instance=OuterRef("pk"), status=ValidationNodeStatus.REJECTED)
                        .order_by("-updated_at")
                        .values("comment")[:1]
                    ),
                ),
                default=None,
            ),
        )

    def with_last_updated_at(self):
        from iaso.models import ValidationNode

        return self.annotate(
            last_updated_at=Subquery(
                ValidationNode.objects.filter(instance=OuterRef("pk")).order_by("-updated_at").values("updated_at")[:1]
            )
        )

    def with_all_validation_nodes(
        self,
        workflow: ValidationWorkflow | None = None,
        ordering: list[str] | None = None,
        select_related: list[str] | None = None,
    ):
        if not ordering:
            ordering = ["-updated_at"]

        if not select_related:
            select_related = ["created_by", "updated_by", "node"]

        from iaso.models import ValidationNode

        return self.prefetch_related(
            Prefetch(
                "validationnode_set",
                queryset=ValidationNode.objects.filter(**{"node__workflow": workflow} if workflow else {})
                .order_by(*ordering)
                .select_related(*select_related),
                to_attr="all_validation_nodes",
            )
        )


class ValidationWorkflowArtefact(models.Model):
    general_validation_status = models.CharField(
        choices=ValidationWorkflowArtefactStatus.choices, blank=True, default="", max_length=20
    )

    class Meta:
        abstract = True

    def has_workflow(self, workflow):
        return self.validationnode_set.filter(node__workflow=workflow).exists()

    def get_next_pending_nodes(self, workflow=None):
        from iaso.models.validation_workflow.validation_node import ValidationNodeStatus

        return self.validationnode_set.filter(
            status=ValidationNodeStatus.UNKNOWN, **{"node__workflow": workflow} if workflow else {}
        )


class BulkAutoSlugField(AutoSlugField):
    def generate_slug_for_bulk_create(self, instance, existing_slugs=None):
        if existing_slugs is None:
            existing_slugs = set()

        value = self.value_from_object(instance)

        # autopopulate
        if self.always_update or (self.populate_from and not value):
            value = get_prepopulated_value(self, instance)

            # pragma: nocover
            if __debug__ and not value and not self.blank:
                print(f"Failed to populate slug {instance._meta.object_name}.{self.name} from {self.populate_from}")

        slug = None
        if value:
            slug = self.slugify(value)
        if not slug:
            slug = None

            if not self.blank:
                slug = instance._meta.model_name
            elif not self.null:
                slug = ""

        if slug:
            slug = self.slugify(crop_slug(self, slug))

        # ensure the slug is unique
        if self.unique or self.unique_with:
            base_slug = slug
            i = 1
            while slug in existing_slugs:
                slug = f"{base_slug}-{i}"
                i += 1
        return slug
