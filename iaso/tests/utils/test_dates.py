import datetime

from django.db.models import Q
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from iaso.utils.dates import created_or_updated_on_day


class CreatedOrUpdatedOnDayTestCase(SimpleTestCase):
    def test_matches_created_or_updated_during_the_utc_day(self):
        query = created_or_updated_on_day("2026-10-14", "created_in")

        day_start = datetime.datetime(2026, 10, 14, tzinfo=datetime.timezone.utc)
        day_end = datetime.datetime(2026, 10, 14, 23, 59, 59, 999999, tzinfo=datetime.timezone.utc)
        self.assertEqual(
            Q(created_at__range=(day_start, day_end)) | Q(updated_at__range=(day_start, day_end)),
            query,
        )

    def test_invalid_date_names_the_parameter(self):
        with self.assertRaisesMessage(ValidationError, "Parameter 'created_in' must be a valid ISO date"):
            created_or_updated_on_day("14-10-2026", "created_in")
