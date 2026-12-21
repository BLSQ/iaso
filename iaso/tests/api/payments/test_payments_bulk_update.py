from django.contrib.contenttypes.models import ContentType
from rest_framework import status

from hat.audit import models as am
from iaso import models as m
from iaso.models import QUEUED, Task
from iaso.models.payments import PaymentStatuses
from iaso.permissions.core_permissions import (
    CORE_DATA_TASKS_PERMISSION,
    CORE_FORMS_PERMISSION,
    CORE_PAYMENTS_PERMISSION,
    CORE_SOURCE_PERMISSION,
)
from iaso.tests.tasks.task_api_test_case import TaskAPITestCase


class TestPaymentsBulkUpdate(TaskAPITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.url = "/api/tasks/create/paymentsbulkupdate/"
        organization = m.Organization.objects.create(name="Organization")
        data_source = m.DataSource.objects.create(name="Data source", organization=organization)
        version = m.SourceVersion.objects.create(number=1, data_source=data_source)
        account = m.Account.objects.create(name="Account", default_version=version, organization=organization)
        other_account = m.Account.objects.create(
            name="Other Account", default_version=version, organization=organization
        )
        project = m.Project.objects.create(name="Project", app_id="app.id", account=account)
        data_source.projects.add(project)
        data_source.save()
        account.default_version = version
        account.save()
        org_unit_type = m.OrgUnitType.objects.create(name="Stable", short_name="Cnc", organization=organization)
        org_unit = m.OrgUnit.objects.create(
            name="Woodland",
            org_unit_type=org_unit_type,
            version=version,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )
        # The data souces and data tasks permissions are needed because we use the task API for task related assertions
        cls.user = cls.create_user_with_profile(
            username="user",
            permissions=[CORE_PAYMENTS_PERMISSION, CORE_SOURCE_PERMISSION, CORE_DATA_TASKS_PERMISSION],
            account=account,
        )
        # The data souces and data tasks permissions are needed because we use the task API for task related assertions
        cls.user_no_perm = cls.create_user_with_profile(
            username="user no perm",
            permissions=[CORE_FORMS_PERMISSION, CORE_SOURCE_PERMISSION, CORE_DATA_TASKS_PERMISSION],
            account=account,
        )
        cls.other_user = cls.create_user_with_profile(
            username="other user",
            permissions=[CORE_PAYMENTS_PERMISSION, CORE_SOURCE_PERMISSION, CORE_DATA_TASKS_PERMISSION],
            account=other_account,
        )
        cls.payment_beneficiary = cls.create_user_with_profile(username="payment_beneficiary", account=account)
        cls.payment_lot = m.PaymentLot.objects.create(name="Test Payment Lot", created_by=cls.user, updated_by=cls.user)
        cls.payment = m.Payment.objects.create(
            created_by=cls.user,
            payment_lot=cls.payment_lot,
            status=PaymentStatuses.PENDING,
            user=cls.payment_beneficiary,
        )
        cls.change_request = m.OrgUnitChangeRequest.objects_include_deleted.create(
            org_unit=org_unit,
            new_name="Dueling Peaks",
            status=m.OrgUnitChangeRequest.Statuses.APPROVED,
            payment=cls.payment,
        )
        cls.second_payment = m.Payment.objects.create(
            created_by=cls.user,
            payment_lot=cls.payment_lot,
            status=PaymentStatuses.PENDING,
            user=cls.payment_beneficiary,
        )
        cls.second_change_request = m.OrgUnitChangeRequest.objects_include_deleted.create(
            org_unit=org_unit,
            new_name="Serenne",
            status=m.OrgUnitChangeRequest.Statuses.APPROVED,
            payment=cls.second_payment,
        )

    def assertPaymentLotTask(self, task):
        self.payment_lot.refresh_from_db()
        self.assertEqual(self.payment_lot.task, task)

    def test_user_not_authenticated(self):
        """POST /api/tasks/create/paymentsbulkupdate/, no auth -> 401"""

        response = self.client.post(
            self.url,
            data={"select_all": True, "status": PaymentStatuses.PAID},
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

        self.assertEqual(Task.objects.filter(status=QUEUED).count(), 0)

    def test_user_wrong_account(self):
        """POST /api/tasks/create/paymentsbulkupdate/ with a payment lot of another account: 404, no task"""

        self.client.force_authenticate(self.other_user)
        response = self.client.post(
            self.url,
            data={
                "select_all": False,
                "selected_ids": [self.payment.pk],
                "status": PaymentStatuses.REJECTED,
                "payment_lot_id": self.payment_lot.pk,
            },
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Task.objects.exists())
        self.payment_lot.refresh_from_db()
        self.assertIsNone(self.payment_lot.task)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatuses.PENDING)

    def test_unknown_payment_lot(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.url,
            data={"select_all": True, "status": PaymentStatuses.PAID, "payment_lot_id": 999999999},
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Task.objects.exists())

    def test_payment_lot_deleted_before_the_task_runs(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.url,
            data={"select_all": True, "status": PaymentStatuses.PAID, "payment_lot_id": self.payment_lot.pk},
            format="json",
        )
        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        task = self.assertValidTaskAndInDB(data["task"], status="QUEUED", name="payments_bulk_update")
        self.payment_lot.delete()

        task = self.runAndValidateTask(task, "ERRORED")

        self.assertEqual(task.result, {"result": "ERRORED", "message": "Payment Lot not found"})
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatuses.PENDING)

    def test_user_wrong_permission(self):
        """POST /orgunits/bulkupdate (authenticated user, wrong permission)--> 403"""

        self.client.force_authenticate(self.user_no_perm)
        response = self.client.post(
            self.url,
            data={
                "select_all": False,
                "selected_ids": [self.payment.pk],
                "status": PaymentStatuses.REJECTED,
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_payment_bulkupdate_select_some(self):
        """POST /orgunits/bulkupdate happy path. Select some"""

        self.client.force_authenticate(self.user)
        operation_payload = {
            "select_all": False,
            "selected_ids": [self.payment.pk],
            "status": PaymentStatuses.PAID,
            "payment_lot_id": self.payment_lot.pk,
        }
        response = self.client.post(self.url, data=operation_payload, format="json")

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        data = response.json()
        task = self.assertValidTaskAndInDB(data["task"], status="QUEUED", name="payments_bulk_update")
        self.assertEqual(task.launcher, self.user)
        self.assertPaymentLotTask(task)

        # Run the task
        self.runAndValidateTask(task, "SUCCESS")

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatuses.PAID)

        # We expect 1 log for the PaymentLot and 1 for the payment updated
        self.assertEqual(2, am.Modification.objects.count())

        modification_payment = am.Modification.objects.filter(
            object_id=self.payment.pk
        ).first()  # am.Modification.objects.get(object_id=self.payment.pk)
        self.assertEqual(ContentType.objects.get_for_model(m.Payment), modification_payment.content_type)
        self.assertEqual(self.user, modification_payment.user)
        self.assertEqual(am.PAYMENT_API_BULK, modification_payment.source)
        self.assertEqual(PaymentStatuses.PENDING, modification_payment.past_value[0]["fields"]["status"])
        self.assertEqual(PaymentStatuses.PAID, modification_payment.new_value[0]["fields"]["status"])

        self.assertPaymentLotTask(None)
        self.assertEqual(self.payment_lot.status, m.PaymentLot.Statuses.PARTIALLY_PAID)

    def test_payment_bulkupdate_select_all(self):
        """POST /api/tasks/create/paymentsbulkupdate/ happy path (select all)"""

        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.url,
            data={"select_all": True, "status": PaymentStatuses.PAID, "payment_lot_id": self.payment_lot.pk},
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        data = response.json()
        task = self.assertValidTaskAndInDB(data["task"], status="QUEUED", name="payments_bulk_update")
        self.assertEqual(task.launcher, self.user)

        # Run the task
        self.runAndValidateTask(task, "SUCCESS")

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatuses.PAID)
        self.second_payment.refresh_from_db()
        self.assertEqual(self.second_payment.status, PaymentStatuses.PAID)

        self.assertEqual(3, am.Modification.objects.count())
        self.assertPaymentLotTask(None)
        self.assertEqual(self.payment_lot.status, m.PaymentLot.Statuses.PAID)

    def test_payment_bulkupdate_task_select_all_but_some(self):
        """POST /orgunits/bulkupdate/ happy path (select all except some)"""

        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.url,
            data={
                "select_all": True,
                "status": PaymentStatuses.PAID,
                "unselected_ids": [self.second_payment.pk],
                "payment_lot_id": self.payment_lot.pk,
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        data = response.json()
        task = self.assertValidTaskAndInDB(data["task"], status="QUEUED", name="payments_bulk_update")
        self.assertEqual(task.launcher, self.user)

        # Run the task
        self.runAndValidateTask(task, "SUCCESS")

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatuses.PAID)
        self.second_payment.refresh_from_db()
        self.assertEqual(self.second_payment.status, PaymentStatuses.PENDING)

        self.assertEqual(2, am.Modification.objects.count())
        self.assertPaymentLotTask(None)
        self.assertEqual(self.payment_lot.status, m.PaymentLot.Statuses.PARTIALLY_PAID)

    def test_payment_update_task_kill(self):
        """Launch the task and then kill it
        Note this actually doesn't work if it's killed while in the transaction part.
        """
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.url,
            data={
                "select_all": True,
                "status": PaymentStatuses.PAID,
                "unselected_ids": [self.second_payment.pk],
                "payment_lot_id": self.payment_lot.pk,
            },
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        data = response.json()
        self.assertValidTaskAndInDB(data["task"])

        task = Task.objects.get(id=data["task"]["id"])
        task.should_be_killed = True
        task.save()
        self.assertPaymentLotTask(task)
        self.runAndValidateTask(task, "KILLED")
