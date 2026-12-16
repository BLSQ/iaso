"""Filters and ordering of the beneficiaries API, shared by the list and its xlsx exports."""

import django_filters

from django import forms
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from iaso.models import OrgUnit
from plugins.wfp.api.beneficiaries.outcomes import NOTHING, account_statuses, in_period, statuses_criteria, with_is_last
from plugins.wfp.models import HOME_VISIT, NUTRITION_PROGRAMMES, REFERRAL, Beneficiary, Journey, Visit
from plugins.wfp.utils.beneficiaries import partner_org_units, visit_scope, visits_in
from plugins.wfp.utils.eligible_export import eligible_beneficiary_ids, export_period


NEW_ADMISSIONS = "new_admissions"
EXISTING_FOLLOWUPS = "existing_followups"
EXITED = "exited"
CATEGORIES = [
    (NEW_ADMISSIONS, _("New admitted")),
    (EXISTING_FOLLOWUPS, _("Existing followups")),
    (EXITED, _("Exited")),
]


class IdFilter(django_filters.NumberFilter):
    """The id of an object: a positive integer (decimals and negative numbers are rejected)."""

    field_class = forms.IntegerField

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("min_value", 1)
        super().__init__(*args, **kwargs)


class ChoiceInFilter(django_filters.BaseInFilter, django_filters.ChoiceFilter):
    """Several choices, separated by commas (e.g. "new_admissions,existing_followups"), each one validated."""


class BeneficiaryFilter(django_filters.FilterSet):
    """Beneficiaries of the page, restricted to the visits of `org_units` (the partner, facility and user scope).

    `visit_date_after` / `visit_date_before` keep the beneficiaries visited in the period (in the scope) for a journey
    they didn't exit yet (no exit type). `category` keeps, for such a journey, those admitted in the period without
    any followup in it (`new_admissions`, the admission being the first visit of the journey) or those with at least
    one followup in the period (`existing_followups`, any later visit): a beneficiary is in one of them only. `exited`
    keeps instead those who exited a journey in the period (an exit type, its `end_date` in the period, as the exit
    outcomes of `outcomes.py`, with a visit in the scope) and have no journey still ongoing. Several categories can be
    given, separated by commas: the beneficiaries of any of them. Without a period, the category is checked on all
    the visits of the scope, except for the eligible export, which has a default period.

    `eligible` (the Beneficiary Export page) keeps the beneficiaries exported by the eligible export with the same
    filters: an ongoing journey whose last visit of the period has the colour of its programme (see `eligible_export`),
    with the default period of the export when no date is given.

    `home_visit` and `referral` (the Beneficiary Extraction page: the `BeneficiaryStatus` of the account, see
    `outcomes.py`, for the journeys of `programme` when given) keep the
    beneficiaries to whom it happened in the period, in the scope: then the period applies to them only, and not to the
    other visits, as most of them end the journey (e.g. a defaulter).

    This filterset is meant to be used only in `BeneficiaryViewSet`: when filtering, the visit scope is handed to
    the view (`set_visit_scope`), reached through `request.parser_context["view"]`, as its counts,
    journeys and exports are restricted to the same visits.
    """

    entity_type = IdFilter(field_name="entity__entity_type_id")
    programme = django_filters.ChoiceFilter(choices=NUTRITION_PROGRAMMES, method="filter_programme")
    org_unit_group = IdFilter(method="applied_by_filter_queryset", help_text="The cooperation partner")
    facility = IdFilter(
        method="applied_by_filter_queryset", help_text="An integrated nutrition facility of the partner"
    )
    search = django_filters.CharFilter(method="filter_search", help_text="Entity id, start of the UUID or progress id")
    # both applied together on the same visits, by `filter_visits_in_period`
    visit_date = django_filters.DateFromToRangeFilter(method="applied_by_filter_queryset")
    category = ChoiceInFilter(
        choices=CATEGORIES,
        method="applied_by_filter_queryset",
        help_text="new_admissions (admitted in the period), existing_followups (followed up in the period) and/or "
        "exited (exited in the period, without any journey still ongoing), separated by commas",
    )
    eligible = django_filters.BooleanFilter(
        method="applied_by_filter_queryset",
        help_text="Only the beneficiaries of the eligible export of the same filters (the Beneficiary Export page)",
    )
    # the `BeneficiaryStatus` of the account, checked by `filter_outcomes`
    home_visit = django_filters.CharFilter(
        method="applied_by_filter_queryset",
        help_text="The key of a home visit `BeneficiaryStatus` of the account (of `programme` when given)",
    )
    referral = django_filters.CharFilter(
        method="applied_by_filter_queryset",
        help_text="The key of a referral `BeneficiaryStatus` of the account (of `programme` when given)",
    )

    class Meta:
        model = Beneficiary
        fields = []

    def filter_queryset(self, queryset):
        data = self.form.cleaned_data
        self.org_units = visit_scope(self.request.user, data.get("org_unit_group"), data.get("facility"))

        # this FilterSet is used to filter both the Beneficiary queryset and the Visit queryset, the latter is used later by the view
        self.request.parser_context["view"].set_visit_scope(self.org_units)
        if self.org_units is not None:
            queryset = queryset.filter(id__in=visits_in(self.org_units).values("journey__beneficiary_id"))
        queryset = self.filter_visits_in_period(super().filter_queryset(queryset))
        if self.form.cleaned_data.get("eligible") and not self._is_eligible_export():
            queryset = queryset.filter(id__in=eligible_beneficiary_ids(queryset, self.org_units, *self._period()))
        return queryset

    def _is_eligible_export(self):
        return self.request.parser_context["view"].action == "export_eligible"

    def applied_by_filter_queryset(self, queryset, name, value):
        # the scope, period and category are applied together by `filter_queryset`, rather than one at a time
        return queryset

    def filter_programme(self, queryset, name, value):
        # Subquery rather than a join, so that the counts of the page still cover all the journeys.
        return queryset.filter(id__in=Journey.objects.filter(nutrition_programme=value).values("beneficiary_id"))

    def filter_search(self, queryset, name, value):
        value = value.strip()
        criteria = Q(progress_id__istartswith=value) | Q(entity__uuid__startswith=value)
        if value.isdigit():
            criteria |= Q(entity_id=value)
        return queryset.filter(criteria)

    def _period(self):
        """(start, stop) days of the visits, each one None when not given, except for the eligible export and the
        list of its beneficiaries (`eligible`): the period of the export."""
        period = self.form.cleaned_data.get("visit_date")
        # the filter gives the datetimes of the start and the end of the days
        start, stop = (day.date() if day else None for day in (period.start, period.stop)) if period else (None, None)
        if self._is_eligible_export() or self.form.cleaned_data.get("eligible"):
            return export_period(start, stop, timezone.localdate())
        return start, stop

    def filter_outcomes(self, queryset, start, stop):
        """The beneficiaries of the home visit and the referral of the filters (both when both are given), as created
        for the account by its `BeneficiaryStatus`. A 400 for an option the account doesn't have (for `programme`)."""
        data = self.form.cleaned_data
        account = self.request.user.iaso_profile.account
        programme = data.get("programme")
        today = timezone.localdate()
        criteria = []
        for type_ in (HOME_VISIT, REFERRAL):
            key = data.get(type_)
            if not key:
                continue
            statuses = account_statuses(account, type_, key, programme)
            if not statuses:
                raise ValidationError({type_: _("Not an option of the account for this programme.")})
            criteria.append(statuses_criteria(statuses, start, stop, today, programme))

        visits = with_is_last(visits_in(self.org_units))
        for criterion in criteria:
            queryset = queryset.filter(id__in=visits.filter(criterion).values("journey__beneficiary_id"))
        return queryset, bool(criteria)

    def filter_visits_in_period(self, queryset):
        """The beneficiaries with a visit in the period (in the scope, for a journey not exited) of the categories, or
        who exited a journey in it (`exited`)."""
        categories = set(self.form.cleaned_data.get("category") or [])
        start, stop = self._period()
        queryset, with_outcomes = self.filter_outcomes(queryset, start, stop)
        # the period is the one of the outcomes then, unless a category is also asked
        if with_outcomes and not categories:
            return queryset
        if not (start or stop or categories):
            return queryset

        # `org_units` is set by `filter_queryset`, before the filters are applied.
        visits = visits_in(self.org_units)
        ongoing_in_period = Q(journey__exit_type__isnull=True) & in_period("date__date", start, stop)
        if not categories:
            return queryset.filter(id__in=visits.filter(ongoing_in_period).values("journey__beneficiary_id"))

        # the admission is the first visit of the journey (numbered from 0 or 1 by the ETL), wherever it was made
        earlier = Q(Exists(Visit.objects.filter(journey_id=OuterRef("journey_id"), number__lt=OuterRef("number"))))
        criteria = NOTHING
        if NEW_ADMISSIONS in categories:
            # admitted in the period, and not followed up yet in it
            followups = visits.filter(ongoing_in_period & earlier)
            criteria |= ongoing_in_period & ~earlier & ~Q(journey_id__in=followups.values("journey_id"))
        if EXISTING_FOLLOWUPS in categories:
            criteria |= ongoing_in_period & earlier
        if EXITED in categories:
            ongoing = Journey.objects.filter(beneficiary_id=OuterRef("journey__beneficiary_id"), exit_type__isnull=True)
            criteria |= (
                Q(journey__exit_type__isnull=False) & in_period("journey__end_date", start, stop) & ~Q(Exists(ongoing))
            )
        return queryset.filter(id__in=visits.filter(criteria).values("journey__beneficiary_id"))


class FacilityFilter(django_filters.FilterSet):
    """Facilities of a cooperation partner that the user can see, none without `org_unit_group`."""

    org_unit_group = IdFilter(method="filter_org_unit_group", help_text="The cooperation partner")

    class Meta:
        model = OrgUnit
        fields = []

    def filter_queryset(self, queryset):
        if not self.form.cleaned_data.get("org_unit_group"):
            return queryset.none()
        return super().filter_queryset(queryset)

    def filter_org_unit_group(self, queryset, name, value):
        return queryset.filter(id__in=partner_org_units(self.request.user, value).values("id"))


ORDER_FIELDS = (
    "entity_id",
    "progress_id",
    "birth_date",
    "gender",
    "journeys_count",
    "visits_count",
    "last_visit_date",
)


def ordering_from_param(order: str):
    """The ordering of the `order` query param (e.g. "-last_visit_date,entity_id"), most recent visits by default."""
    ordering = []
    for key in (order or "-last_visit_date").split(","):
        field_name = key.lstrip("-")
        if field_name not in ORDER_FIELDS:
            continue

        expression = F(field_name)
        ordering.append(expression.desc(nulls_last=True) if key.startswith("-") else expression.asc(nulls_last=True))
    return [*ordering, "-id"]
