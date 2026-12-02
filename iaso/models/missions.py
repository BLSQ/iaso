from typing import TYPE_CHECKING

from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.db import models
from django.db.models import Count
from django.utils.translation import gettext_lazy as _
from polymorphic.managers import PolymorphicManager
from polymorphic.models import PolymorphicModel

from iaso.models.common import CreatedAndUpdatedModel
from iaso.models.querysets import RelatedPolymorphicQuerySet
from iaso.utils.models.soft_deletable import (
    DefaultSoftDeletableQuerySet,
    IncludeDeletedSoftDeletableQuerySet,
    OnlyDeletedSoftDeletableQuerySet,
    SoftDeletableModel,
)


if TYPE_CHECKING:
    from iaso.models.org_unit import OrgUnit


class MissionType(models.TextChoices):
    FORM_FILLING = "FORM_FILLING", _("Form Filling")
    ORG_UNIT_AND_FORM = "ORG_UNIT_AND_FORM", _("Org Unit and Form")
    ENTITY_AND_FORM = "ENTITY_AND_FORM", _("Entity and Form")


class MissionQuerySet(RelatedPolymorphicQuerySet):
    def filter_for_user(self, user: User):
        iaso_profile = getattr(user, "iaso_profile", None)
        account = getattr(iaso_profile, "account", None)
        if not account:
            return self.none()
        return self.filter(account=account)


class DefaultMissionQuerySet(MissionQuerySet, DefaultSoftDeletableQuerySet):
    pass


class IncludeDeletedMissionQuerySet(MissionQuerySet, IncludeDeletedSoftDeletableQuerySet):
    pass


class OnlyDeletedMissionQuerySet(MissionQuerySet, OnlyDeletedSoftDeletableQuerySet):
    pass


class MissionManager(PolymorphicManager.from_queryset(DefaultMissionQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class IncludeDeletedMissionManager(PolymorphicManager.from_queryset(IncludeDeletedMissionQuerySet)):
    def get_queryset(self):
        return super().get_queryset()


class OnlyDeletedMissionManager(PolymorphicManager.from_queryset(OnlyDeletedMissionQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=False)


class Mission(SoftDeletableModel, CreatedAndUpdatedModel, PolymorphicModel):
    class Meta:
        ordering = ("id",)

    MISSION_TYPE = None

    objects = MissionManager()
    objects_only_deleted = OnlyDeletedMissionManager()
    objects_include_deleted = IncludeDeletedMissionManager()

    name = models.CharField(max_length=200)
    description = models.CharField(max_length=500, blank=True)
    account = models.ForeignKey("Account", on_delete=models.CASCADE, related_name="missions")
    mission_type = models.CharField(max_length=30, choices=MissionType.choices)
    created_by = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)

    def has_form_assignments(self, org_unit: "OrgUnit") -> bool:
        raise NotImplementedError

    def get_form_assignments(self, org_unit: "OrgUnit") -> list["MissionFormThroughForm"]:
        raise NotImplementedError

    def save(self, *args, **kwargs):
        self.mission_type = self.MISSION_TYPE
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class MissionWithFormsQuerySet(RelatedPolymorphicQuerySet):
    def annotate_with_form_count(self):
        return self.annotate(forms_count=Count("forms"))

    def filter_for_user(self, user: User):
        iaso_profile = getattr(user, "iaso_profile", None)
        account = getattr(iaso_profile, "account", None)
        if not account:
            return self.none()
        return self.filter(account=account)


class MissionWithFormsManager(PolymorphicManager.from_queryset(MissionWithFormsQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class MissionWithForms(Mission):
    """
    Represents a mission that has forms as M2M to avoid duplication of table
    """

    forms = models.ManyToManyField("Form", related_name="mission_forms", through="MissionFormThroughForm")

    objects = MissionWithFormsManager()

    class Meta:
        ordering = ("id",)
        verbose_name_plural = "Missions with forms"
        verbose_name = "Mission with forms"


class MissionFormThroughForm(models.Model):
    mission_form = models.ForeignKey("MissionWithForms", on_delete=models.CASCADE)
    form = models.ForeignKey("Form", on_delete=models.CASCADE)
    min_cardinality = models.PositiveIntegerField(
        default=1, help_text="Minimum number of times this form should be filled"
    )
    max_cardinality = models.PositiveIntegerField(
        null=True, blank=True, help_text="Maximum number of times this form can be filled (null = unlimited)"
    )

    class Meta:
        unique_together = (("mission_form", "form"),)

    def __str__(self) -> str:
        return f"{self.mission_form} - {self.form}"


class MissionForm(MissionWithForms):
    """Contains the information for the FORM_FILLING mission type"""

    class Meta:
        ordering = ("id",)

    MISSION_TYPE = MissionType.FORM_FILLING

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._cache: dict[int, list[MissionFormThroughForm]] = {}

    def has_form_assignments(self, org_unit: "OrgUnit") -> bool:
        return len(self.get_form_assignments(org_unit)) > 0

    def get_form_assignments(self, org_unit: "OrgUnit") -> list[MissionFormThroughForm]:
        cached = self._cache.get(org_unit.id, None)
        if cached is not None:
            return cached
        out_forms = {f.id for f in org_unit.org_unit_type.form_set.all()}

        forms = [tf for tf in self.missionformthroughform_set.all() if tf.form_id in out_forms]
        self._cache[org_unit.id] = forms
        return forms


class MissionOrgUnitType(MissionWithForms):
    """Contains the information for the ORG_UNIT_AND_FORM mission type"""

    MISSION_TYPE = MissionType.ORG_UNIT_AND_FORM

    org_unit_type = models.ForeignKey("OrgUnitType", on_delete=models.PROTECT, related_name="mission_org_unit_type")
    min_cardinality = models.PositiveIntegerField(
        default=1, help_text="Minimum number of times this form should be filled"
    )
    max_cardinality = models.PositiveIntegerField(
        null=True, blank=True, help_text="Maximum number of times this form can be filled (null = unlimited)"
    )

    def has_form_assignments(self, org_unit: "OrgUnit") -> bool:
        # We need to filter on OrgUnit which are parent of the type
        related_out = self.org_unit_type_id
        assignment_out = org_unit.org_unit_type_id

        sub_unit_type_ids = {t.id for t in org_unit.org_unit_type.sub_unit_types.all()}

        return related_out == assignment_out or related_out in sub_unit_type_ids

    def get_form_assignments(self, org_unit: "OrgUnit") -> list[MissionFormThroughForm]:
        return []


class MissionEntityType(MissionWithForms):
    """Contains the information for the ENTITY_AND_FORM mission type"""

    MISSION_TYPE = MissionType.ENTITY_AND_FORM

    entity_type = models.ForeignKey("EntityType", on_delete=models.PROTECT, related_name="mission_entity_type")
    min_cardinality = models.PositiveIntegerField(
        default=1, help_text="Minimum number of times this form should be filled"
    )
    max_cardinality = models.PositiveIntegerField(
        null=True, blank=True, help_text="Maximum number of times this form can be filled (null = unlimited)"
    )

    def has_form_assignments(self, org_unit: "OrgUnit") -> bool:
        # We always assign entities as there are no enforcement on entities and OrgUnit types.
        return True

    def get_form_assignments(self, org_unit: "OrgUnit") -> list[MissionFormThroughForm]:
        return []


class MissionArtefact(models.Model):
    mission = models.ForeignKey(
        "Mission", on_delete=models.SET_NULL, blank=True, null=True, related_name="%(class)ss"
    )  # double s to make it plural
    planning = models.ForeignKey(
        "Planning",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        help_text=_("The mission it fulfills, within planning"),
        related_name="%(class)ss",
    )  # double s to make it plural

    class Meta:
        abstract = True
