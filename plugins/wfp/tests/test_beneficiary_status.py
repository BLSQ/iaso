from django.core.exceptions import ValidationError

from iaso import models as m
from iaso.test import TestCase
from plugins.wfp.models import BeneficiaryStatus


class BeneficiaryStatusTestCase(TestCase):
    """The key of a `BeneficiaryStatus` is any value computed by the ETL, a referral is the one of a programme."""

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="WFP")

    def _status(self, **fields):
        return BeneficiaryStatus(account=self.account, label="Label", **fields)

    def test_valid_statuses(self):
        for fields in (
            {"type": "home_visit", "key": "missed_visit"},
            {"type": "home_visit", "programme": "TSFP", "key": "defaulter"},
            {"type": "referral", "programme": "TSFP", "programme_type": "U5", "key": "sc"},
            {"type": "referral", "programme": "TSFP", "key": "transferred_to_phc"},
        ):
            with self.subTest(**fields):
                self._status(**fields).full_clean()

    def test_invalid_statuses(self):
        for fields, field in (
            ({"type": "referral", "key": "transfer_to_otp"}, "programme"),
            ({"type": "home_visit", "key": ""}, "key"),
        ):
            with self.subTest(**fields):
                with self.assertRaises(ValidationError) as error:
                    self._status(**fields).full_clean()
                self.assertIn(field, error.exception.message_dict)

    def test_a_key_once_by_type_programme_and_programme_type(self):
        fields = {"type": "referral", "programme": "TSFP", "key": "phc"}
        self._status(**fields).save()
        self._status(**fields, programme_type="PLW").full_clean()
        with self.assertRaises(ValidationError):
            self._status(**fields).full_clean()
