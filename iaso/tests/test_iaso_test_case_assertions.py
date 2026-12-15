from iaso import models as m
from iaso.test import TestCase
from iaso.tests.base_app.utils.test_models.soft_deletable.models import TestSoftDeletableModel


class RowAssertionsTestCase(TestCase):
    """assertExists, assertSoftDeleted and assertDeleted of IasoTestCaseMixin."""

    def setUp(self):
        self.organization = m.Organization.objects.create(name="organization")
        self.soft_deletable = TestSoftDeletableModel.objects.create(name="soft deletable")
        self.instance = m.Instance.objects.create()

    def test_kept_rows(self):
        self.assertExists(self.organization, self.soft_deletable, self.instance)

        for row in (self.organization, self.soft_deletable, self.instance):
            with self.assertRaisesMessage(AssertionError, "was kept, it should have been deleted"):
                self.assertDeleted(row)
        with self.assertRaisesMessage(AssertionError, "was kept, it should have been soft-deleted"):
            self.assertSoftDeleted(self.soft_deletable)

    def test_soft_deleted_rows(self):
        self.soft_deletable.delete()  # sets deleted_at
        self.instance.soft_delete()  # sets deleted

        self.assertSoftDeleted(self.soft_deletable, self.instance)

        for row in (self.soft_deletable, self.instance):
            with self.assertRaisesMessage(AssertionError, "was soft-deleted, it should have been kept"):
                self.assertExists(row)
            with self.assertRaisesMessage(AssertionError, "was soft-deleted, it should have been deleted"):
                self.assertDeleted(row)

    def test_deleted_rows(self):
        # Deleted through querysets: deleting an instance clears its pk.
        m.Organization.objects.filter(pk=self.organization.pk).delete()
        TestSoftDeletableModel.objects_include_deleted.filter(pk=self.soft_deletable.pk).delete_hard()
        m.Instance.objects.filter(pk=self.instance.pk).delete()

        self.assertDeleted(self.organization, self.soft_deletable, self.instance)

        with self.assertRaisesMessage(AssertionError, f"Organization[{self.organization.pk}] was deleted"):
            self.assertExists(self.organization)
        with self.assertRaisesMessage(AssertionError, "was deleted, it should have been soft-deleted"):
            self.assertSoftDeleted(self.instance)

    def test_soft_deleted_needs_a_soft_deletable_model(self):
        with self.assertRaisesMessage(AssertionError, "Organization rows can't be soft-deleted"):
            self.assertSoftDeleted(self.organization)
