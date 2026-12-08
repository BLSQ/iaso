from django.core.management.base import CommandError

from iaso.management.data_sources import get_or_create_data_source
from iaso.models import DataSource, Organization
from iaso.test import TestCase


class GetOrCreateDataSourceTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organization = Organization.objects.create(name="Niger")

    def test_existing_data_source_is_returned_without_organization_id(self):
        existing = DataSource.objects.create(name="Pyramid", organization=self.organization)

        self.assertEqual(get_or_create_data_source("Pyramid", None), existing)

    def test_new_data_source_is_created_in_the_given_organization(self):
        source = get_or_create_data_source("Pyramid", self.organization.id)

        self.assertEqual(source.organization, self.organization)

    def test_new_data_source_without_organization_id_is_refused(self):
        with self.assertRaisesMessage(CommandError, "pass --organization_id"):
            get_or_create_data_source("Pyramid", None)

        self.assertFalse(DataSource.objects.exists())

    def test_new_data_source_with_unknown_organization_is_refused(self):
        with self.assertRaisesMessage(CommandError, "Organization 0 doesn't exist"):
            get_or_create_data_source("Pyramid", 0)

        self.assertFalse(DataSource.objects.exists())
