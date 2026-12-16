from iaso import models as m
from iaso.test import TestCase


class MetricVisibilityTestCase(TestCase):
    """MetricType.objects.visible_to and MetricValue.objects.visible_to."""

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="account")
        # Same organization: its layers stay invisible until they move to the organization.
        cls.sibling_account = m.Account.objects.create(name="sibling", organization=cls.account.organization)
        cls.other_account = m.Account.objects.create(name="other")

        cls.metric_type = m.MetricType.objects.create(account=cls.account, code="POP", name="Population")
        cls.sibling_metric_type = m.MetricType.objects.create(account=cls.sibling_account, code="POP", name="Pop")
        cls.other_metric_type = m.MetricType.objects.create(account=cls.other_account, code="POP", name="Pop")

        cls.value = m.MetricValue.objects.create(metric_type=cls.metric_type, year=2025, value=1)
        m.MetricValue.objects.create(metric_type=cls.sibling_metric_type, year=2025, value=2)
        m.MetricValue.objects.create(metric_type=cls.other_metric_type, year=2025, value=3)

    def test_metric_types_visible_to_their_account_only(self):
        self.assertQuerySetEqual(m.MetricType.objects.visible_to(self.account), [self.metric_type])

    def test_metric_values_visible_through_their_metric_type(self):
        self.assertQuerySetEqual(m.MetricValue.objects.visible_to(self.account), [self.value])

    def test_visible_to_chains_with_other_filters(self):
        self.assertFalse(m.MetricType.objects.filter(code="OTHER").visible_to(self.account).exists())
        self.assertFalse(m.MetricValue.objects.visible_to(self.account).filter(year=2024).exists())
