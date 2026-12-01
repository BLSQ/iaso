"""The "Home visit" and "Referral" filters of the Beneficiary Extraction page: what happened to a beneficiary.

Their options are the `BeneficiaryStatus` of each account, created in the Django admin: nothing is defined here. The
key of a status is a value computed by the ETL, found in the visit period (`visit_date_after` / `visit_date_before`,
both optional):
- a `Visit.status` (only computed for Bangladesh): a visit of the period with it,
- a `Journey.exit_type`: a journey ended in the period (`Journey.end_date`) with it,
- `missed_visit`: a journey not exited yet, whose last visit planned the next one in the period, before today. The
  ETL only makes the beneficiary a defaulter once a buffer after that date has passed (see `ETL._check_defaulter`).

The statuses of a type and programme with the same label are one option: its value is their keys, sorted and
separated by commas (e.g. "transfer_to_tsfp,transferred_out").
"""

from functools import reduce
from operator import or_

from django.db.models import Exists, OuterRef, Q, QuerySet

from plugins.wfp.models import HOME_VISIT, MISSED_VISIT, REFERRAL, VISIT_STATUSES, BeneficiaryStatus, Visit


NOTHING = Q(pk__in=[])
VISIT_STATUS_KEYS = {value for value, _ in VISIT_STATUSES}


def option_value(keys) -> str:
    return ",".join(sorted(set(keys)))


def status_criteria(status: BeneficiaryStatus, start, stop, today, programme=None) -> Q:
    """The visits showing `status` in the period, on a queryset of `with_is_last`.

    For the journeys of its programme and programme type, of `programme` (the one of the filters) when given.
    """
    if status.key in VISIT_STATUS_KEYS:
        criteria = Q(status=status.key) & _in_period("date__date", start, stop)
    elif status.key == MISSED_VISIT:
        criteria = Q(is_last=True, journey__exit_type__isnull=True, next_visit_date__lt=today) & _in_period(
            "next_visit_date", start, stop
        )
    else:
        criteria = Q(journey__exit_type=status.key) & _in_period("journey__end_date", start, stop)
    if programme or status.programme:
        criteria &= Q(journey__nutrition_programme=programme or status.programme)
    if status.programme_type:
        criteria &= Q(journey__programme_type=status.programme_type)
    return criteria


def _options(statuses) -> dict[tuple[str, str], list[BeneficiaryStatus]]:
    """The statuses of each option: by programme and label."""
    options: dict[tuple[str, str], list[BeneficiaryStatus]] = {}
    for status in statuses:
        options.setdefault((status.programme, status.label), []).append(status)
    return options


def account_statuses(account, type_, value, programme=None) -> list[BeneficiaryStatus]:
    """The statuses of the option `value` (see `option_value`) of the account, of `programme` when given."""
    statuses = BeneficiaryStatus.objects.filter(account=account, type=type_).order_by("id")
    if programme:
        statuses = statuses.filter(programme__in=[programme, ""])
    return [
        status
        for option in _options(statuses).values()
        if option_value(s.key for s in option) == value
        for status in option
    ]


def statuses_criteria(statuses, start, stop, today, programme=None) -> Q:
    """The visits showing one of `statuses` (the statuses of an option) in the period."""
    return reduce(or_, (status_criteria(s, start, stop, today, programme) for s in statuses), NOTHING)


def with_is_last(visits: QuerySet) -> QuerySet:
    """`visits` with `is_last`: no later visit in their journey."""
    later = Visit.objects.filter(journey_id=OuterRef("journey_id"), number__gt=OuterRef("number"))
    return visits.annotate(is_last=~Exists(later))


def _in_period(field, start, stop) -> Q:
    criteria = Q()
    if start:
        criteria &= Q(**{f"{field}__gte": start})
    if stop:
        criteria &= Q(**{f"{field}__lte": stop})
    return criteria


def outcome_options(account) -> dict:
    """The choices of the filters: the options of the `BeneficiaryStatus` of the account (by programme and label).

    `home_visits`: with their programme (None: of all the programmes). `referrals`: those of each programme.
    """
    statuses = BeneficiaryStatus.objects.filter(account=account).order_by("id")
    home_visits = [
        {"value": option_value(s.key for s in option), "label": label, "programme": programme or None}
        for (programme, label), option in _options(statuses.filter(type=HOME_VISIT)).items()
    ]
    referrals: dict[str, list[dict]] = {}
    for (programme, label), option in _options(statuses.filter(type=REFERRAL)).items():
        referrals.setdefault(programme, []).append({"value": option_value(s.key for s in option), "label": label})
    return {"home_visits": home_visits, "referrals": referrals}
