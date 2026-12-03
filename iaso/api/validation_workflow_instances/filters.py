from __future__ import annotations

import django_filters

from django.db import models
from django.db.models import Case, DateTimeField, F, Q, QuerySet, Value, When
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import FilterSet
from django_filters.widgets import QueryArrayWidget

from iaso.api.common import NumberInFilter
from iaso.models import Instance, OrgUnit
from iaso.models.common import ValidationWorkflowArtefactStatus


class ValidationQueueCategory(models.TextChoices):
    """Where a submission stands for the current user in their validation queue (the `queue` filter)."""

    AWAITING_MY_ACTION = "awaiting_my_action", _("Awaiting my action")
    AWAITING_OTHERS = "awaiting_others", _("Awaiting others")
    HANDLED_BY_ME = "handled_by_me", _("Handled by me")
    REJECTED = "rejected", _("Rejected")


# Relies on the annotations added by ValidationWorkflowInstanceViewSet._annotate_for_queue
QUEUE_FILTERS: dict[ValidationQueueCategory, Q] = {
    ValidationQueueCategory.AWAITING_MY_ACTION: Q(annotate_requires_user_action=True),
    ValidationQueueCategory.AWAITING_OTHERS: Q(
        general_validation_status=ValidationWorkflowArtefactStatus.PENDING, annotate_requires_user_action=False
    ),
    ValidationQueueCategory.HANDLED_BY_ME: Q(annotate_handled_by_me=True),
    ValidationQueueCategory.REJECTED: Q(general_validation_status=ValidationWorkflowArtefactStatus.REJECTED),
}


class ValidationWorkflowInstancesListFilters(FilterSet):
    status = django_filters.ChoiceFilter(
        field_name="general_validation_status", choices=ValidationWorkflowArtefactStatus.choices
    )
    validation_workflows = NumberInFilter(field_name="form__validation_workflow", widget=QueryArrayWidget)
    forms = NumberInFilter(field_name="form_id", widget=QueryArrayWidget)
    projects = NumberInFilter(field_name="project_id", widget=QueryArrayWidget)
    requires_user_action = django_filters.BooleanFilter(field_name="annotate_requires_user_action")
    org_units = NumberInFilter(method="filter_org_unit_ids", label=_("Org unit IDs (comma-separated)"))
    queue = django_filters.ChoiceFilter(
        method="filter_queue", choices=ValidationQueueCategory.choices, label=_("Validation queue")
    )

    class Meta:
        model = Instance
        fields = []

    @staticmethod
    def filter_org_unit_ids(queryset: QuerySet, _: str, value: list[int] | None) -> QuerySet:
        if value is None:
            return queryset
        org_units = OrgUnit.objects.hierarchy(OrgUnit.objects.filter(id__in=value))
        return queryset.filter(org_unit__id__in=org_units.values_list("id", flat=True))

    @staticmethod
    def filter_queue(queryset: QuerySet, _: str, value: ValidationQueueCategory | None) -> QuerySet:
        if not value:
            return queryset
        return queryset.filter(QUEUE_FILTERS[ValidationQueueCategory(value)])


class ValidationWorkflowInstancesCountsFilters(ValidationWorkflowInstancesListFilters):
    """
    Same filters as the list, except `queue`: the counts cover every queue, so `queue` doesn't remove submissions.
    It only selects, in the `queue_pending_since` annotation, the pending dates used for `oldest_pending_since`.
    """

    @staticmethod
    def filter_queue(queryset: QuerySet, _: str, value: ValidationQueueCategory | None) -> QuerySet:
        return queryset  # applied as an annotation in filter_queryset

    def filter_queryset(self, queryset: QuerySet) -> QuerySet:
        queryset = super().filter_queryset(queryset)
        queue = self.form.cleaned_data.get("queue")
        if not queue:
            return queryset.annotate(queue_pending_since=F("pending_since"))
        return queryset.annotate(
            queue_pending_since=Case(
                When(QUEUE_FILTERS[ValidationQueueCategory(queue)], then=F("pending_since")),
                default=Value(None),
                output_field=DateTimeField(),
            )
        )
