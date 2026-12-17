from datetime import datetime, timezone
from unittest import skip

from django.conf import settings
from django.db import IntegrityError, connection, transaction

from iaso.test import IasoMigratorTestCase


@skip("skipping because this migration was successfully applied on prod - keeping it for future reference")
class Test0419DirectMigration(IasoMigratorTestCase):
    migrate_from = ("iaso", "0418_alter_devicelog_user")
    migrate_to = ("iaso", "0419_stockitem_unique_stock_item_per_org_unit_sku_and_more")

    def prepare(self):
        Account = self.old_state.apps.get_model("iaso", "Account")
        DataSource = self.old_state.apps.get_model("iaso", "DataSource")
        SourceVersion = self.old_state.apps.get_model("iaso", "SourceVersion")
        Project = self.old_state.apps.get_model("iaso", "Project")
        OrgUnit = self.old_state.apps.get_model("iaso", "OrgUnit")
        Form = self.old_state.apps.get_model("iaso", "Form")
        User = self.old_state.apps.get_model(settings.AUTH_USER_MODEL, require_ready=False)
        StockKeepingUnit = self.old_state.apps.get_model("iaso", "StockKeepingUnit")
        StockItem = self.old_state.apps.get_model("iaso", "StockItem")
        StockLedgerItem = self.old_state.apps.get_model("iaso", "StockLedgerItem")

        account = Account.objects.create(name="account")
        data_source = DataSource.objects.create(name="source")
        version = SourceVersion.objects.create(data_source=data_source, number=1)
        project = Project.objects.create(name="project", app_id="app.id", account=account)
        self.user = User.objects.create(username="user")

        self.ou_1 = OrgUnit.objects.create(name="Clinic 1", version=version)
        self.ou_2 = OrgUnit.objects.create(name="Clinic 2", version=version)
        form = Form.objects.create(name="Stock Form")

        # Historical Instance models built by Django's MigrationExecutor duplicate `file_size`
        # (SizedFileField injects it before migration 0397's explicit AddField), so insert via SQL.
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO iaso_instance
                    (form_id, org_unit_id, project_id, created_at, updated_at, deleted, to_export, general_validation_status)
                VALUES (%s, %s, %s, NOW(), NOW(), FALSE, FALSE, 'NEW')
                RETURNING id
                """,
                [form.id, self.ou_1.id, project.id],
            )
            self.submission_id = cursor.fetchone()[0]

        self.sku_1 = StockKeepingUnit.objects.create(name="Vaccine A", short_name="VAC_A", account=account)
        self.sku_2 = StockKeepingUnit.objects.create(name="Vaccine B", short_name="VAC_B", account=account)

        t0 = datetime(2025, 1, 1, 8, 0, tzinfo=timezone.utc)
        t1 = datetime(2025, 1, 10, 8, 0, tzinfo=timezone.utc)
        t2 = datetime(2025, 1, 15, 8, 0, tzinfo=timezone.utc)
        t3 = datetime(2025, 1, 20, 8, 0, tzinfo=timezone.utc)

        # Manual RESET entries with submission=None and question="" — must ALL be preserved
        self.manual_reset_old = StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.ou_1,
            submission_id=None,
            question="",
            value=100,
            impact="RESET",
            created_by=self.user,
            created_at=t0,
        )
        self.manual_reset_latest = StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.ou_1,
            submission_id=None,
            question="",
            value=50,
            impact="RESET",
            created_by=self.user,
            created_at=t1,
        )

        # Three duplicate StockLedgerItems for (sku_1, submission, "qty_received"):
        # keep the most recently received one (value=15) and delete the older two.
        dup_1 = StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.ou_1,
            submission_id=self.submission_id,
            question="qty_received",
            value=10,
            impact="ADD",
            created_by=self.user,
            created_at=t2,
        )
        StockLedgerItem.objects.filter(pk=dup_1.pk).update(received_at=t1)

        dup_2 = StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.ou_1,
            submission_id=self.submission_id,
            question="qty_received",
            value=12,
            impact="ADD",
            created_by=self.user,
            created_at=t2,
        )
        StockLedgerItem.objects.filter(pk=dup_2.pk).update(received_at=t2)

        self.kept_ledger_item = StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.ou_1,
            submission_id=self.submission_id,
            question="qty_received",
            value=15,
            impact="ADD",
            created_by=self.user,
            created_at=t2,
        )
        StockLedgerItem.objects.filter(pk=self.kept_ledger_item.pk).update(received_at=t3)

        # Same (sku_1, submission), different question — must be preserved
        self.other_question_item = StockLedgerItem.objects.create(
            sku=self.sku_1,
            org_unit=self.ou_1,
            submission_id=self.submission_id,
            question="qty_used",
            value=4,
            impact="SUBTRACT",
            created_by=self.user,
            created_at=t3,
        )

        # Same (submission, question), different SKU — must be preserved
        self.other_sku_item = StockLedgerItem.objects.create(
            sku=self.sku_2,
            org_unit=self.ou_1,
            submission_id=self.submission_id,
            question="qty_received",
            value=7,
            impact="ADD",
            created_by=self.user,
            created_at=t2,
        )

        # Duplicate StockItems for (ou_1, sku_1) with stale values — should merge into 1 and recompute to 50 + 15 - 4 = 61
        si_1_old = StockItem.objects.create(org_unit=self.ou_1, sku=self.sku_1, value=999)
        StockItem.objects.filter(pk=si_1_old.pk).update(updated_at=t1)
        si_1_new = StockItem.objects.create(org_unit=self.ou_1, sku=self.sku_1, value=888)
        StockItem.objects.filter(pk=si_1_new.pk).update(updated_at=t2)

        # Duplicate StockItems for (ou_2, sku_1) with NO ledger items — keep newest value (42)
        si_2_old = StockItem.objects.create(org_unit=self.ou_2, sku=self.sku_1, value=7)
        StockItem.objects.filter(pk=si_2_old.pk).update(updated_at=t1)
        si_2_new = StockItem.objects.create(org_unit=self.ou_2, sku=self.sku_1, value=42)
        StockItem.objects.filter(pk=si_2_new.pk).update(updated_at=t2)

        # Unaffected StockItem for (ou_1, sku_2)
        StockItem.objects.create(org_unit=self.ou_1, sku=self.sku_2, value=7)

    def test_migration(self):
        StockItem = self.new_state.apps.get_model("iaso", "StockItem")
        StockLedgerItem = self.new_state.apps.get_model("iaso", "StockLedgerItem")

        # 2 duplicates deleted: 2 manual resets + 1 kept qty_received + 1 qty_used + 1 sku_2 = 5
        self.assertEqual(StockLedgerItem.objects.count(), 5)
        self.assertSetEqual(
            set(StockLedgerItem.objects.values_list("id", flat=True)),
            {
                self.manual_reset_old.id,
                self.manual_reset_latest.id,
                self.kept_ledger_item.id,
                self.other_question_item.id,
                self.other_sku_item.id,
            },
        )
        kept = StockLedgerItem.objects.get(pk=self.kept_ledger_item.pk)
        self.assertEqual(kept.value, 15)

        # Duplicate StockItems merged and balances recomputed
        self.assertEqual(StockItem.objects.count(), 3)
        self.assertEqual(StockItem.objects.get(org_unit_id=self.ou_1.id, sku_id=self.sku_1.id).value, 61)
        self.assertEqual(StockItem.objects.get(org_unit_id=self.ou_2.id, sku_id=self.sku_1.id).value, 42)
        self.assertEqual(StockItem.objects.get(org_unit_id=self.ou_1.id, sku_id=self.sku_2.id).value, 7)

        # UniqueConstraint on StockItem(org_unit, sku) is enforced
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockItem.objects.create(org_unit_id=self.ou_1.id, sku_id=self.sku_1.id, value=0)

        # UniqueConstraint on StockLedgerItem(sku, submission, question) is enforced
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockLedgerItem.objects.create(
                sku_id=self.sku_1.id,
                org_unit_id=self.ou_1.id,
                submission_id=self.submission_id,
                question="qty_received",
                value=1,
                impact="ADD",
                created_by_id=self.user.id,
                created_at=datetime(2025, 2, 1, 8, 0, tzinfo=timezone.utc),
            )

        # Manual entries with submission=None remain allowed
        StockLedgerItem.objects.create(
            sku_id=self.sku_1.id,
            org_unit_id=self.ou_1.id,
            submission_id=None,
            question="",
            value=99,
            impact="RESET",
            created_by_id=self.user.id,
            created_at=datetime(2025, 2, 2, 8, 0, tzinfo=timezone.utc),
        )
