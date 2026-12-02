from datetime import datetime, timezone

from django.db import IntegrityError

from iaso import models as m
from iaso.test import TestCase


class StockItemModelTestCase(TestCase):
    """
    Test StockItem model.
    """

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account 1")
        cls.sku_1 = m.StockKeepingUnit.objects.create(name="SKU 1", short_name="S1", account=cls.account)
        cls.org_unit_1 = m.OrgUnit.objects.create(name="OrgUnit 1")
        cls.stock_item_1 = m.StockItem.objects.create(sku=cls.sku_1, org_unit=cls.org_unit_1, value=10)

    def test_unicity(self):
        with self.assertRaises(IntegrityError):
            m.StockItem.objects.create(sku=self.sku_1, org_unit=self.org_unit_1, value=20)


class StockLedgerItemModelTestCase(TestCase):
    """
    Test StockLedgerItem model.
    """

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account 1")
        cls.user = cls.create_user_with_profile(username="user", account=cls.account)
        cls.sku_1 = m.StockKeepingUnit.objects.create(name="SKU 1", short_name="S1", account=cls.account)
        cls.org_unit_1 = m.OrgUnit.objects.create(name="OrgUnit 1")
        cls.submission = m.Instance.objects.create()

        cls.stock_ledger_item_1 = m.StockLedgerItem.objects.create(
            sku=cls.sku_1,
            org_unit=cls.org_unit_1,
            submission=cls.submission,
            question="question",
            value=10,
            created_at=datetime.now(tz=timezone.utc),
            created_by=cls.user,
            impact=m.StockImpacts.ADD,
        )
        cls.stock_ledger_item_reset = m.StockLedgerItem.objects.create(
            sku=cls.sku_1,
            org_unit=cls.org_unit_1,
            submission=None,
            question="",
            value=20,
            created_at=datetime.now(tz=timezone.utc),
            created_by=cls.user,
            impact=m.StockImpacts.RESET,
        )

    def test_unicity_fail(self):
        with self.assertRaises(IntegrityError):
            m.StockLedgerItem.objects.create(
                sku=self.sku_1,
                org_unit=self.org_unit_1,
                submission=self.submission,
                question="question",
                value=20,
                created_at=datetime.now(tz=timezone.utc),
                created_by=self.user,
            )

    def test_unicity_succeed(self):
        m.StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.org_unit_1,
            submission=self.submission,
            question="question2",
            value=20,
            created_at=datetime.now(tz=timezone.utc),
            created_by=self.user,
        )

    def test_unicity_reset_succeed(self):
        m.StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.org_unit_1,
            submission=None,
            question="",
            value=40,
            created_at=datetime.now(tz=timezone.utc),
            created_by=self.user,
            impact=m.StockImpacts.RESET,
        )
