import datetime

from typing import Optional

import pytz

from django.db.models import Q
from rest_framework.exceptions import ValidationError


def get_beginning_of_day(date_str: str, parameter_name: str) -> Optional[datetime.datetime]:
    if date_str:
        date = _parse_date(date_str, parameter_name)
        return datetime.datetime.combine(date, datetime.time.min).replace(tzinfo=pytz.UTC)
    return None


def get_end_of_day(date_str: str, parameter_name: str) -> Optional[datetime.datetime]:
    if date_str:
        date = _parse_date(date_str, parameter_name)
        return datetime.datetime.combine(date, datetime.time.max).replace(tzinfo=pytz.UTC)
    return None


def created_or_updated_on_day(date_str: str, parameter_name: str) -> Q:
    """Filter on the rows created or updated on the given day (yyyy-MM-dd, UTC).

    Raises a ValidationError (400) naming `parameter_name` when the date is invalid.
    """
    day_range = (get_beginning_of_day(date_str, parameter_name), get_end_of_day(date_str, parameter_name))
    return Q(created_at__range=day_range) | Q(updated_at__range=day_range)


def _parse_date(date: str, key: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(date)
    except ValueError:
        raise ValidationError(f"Parameter '{key}' must be a valid ISO date (yyyy-MM-dd), received '{date}'") from None
