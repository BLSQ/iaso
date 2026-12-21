from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError

from iaso import models as m
from iaso.test import TestCase


class DataSourceModelTestCase(TestCase):
    """
    Test DataSource model.
    """

    @classmethod
    def setUpTestData(cls):
        cls.data_source = m.DataSource.objects.create(
            name="DataSource 1",
            description="Description 1",
        )

    def test_full_clean_should_raise_for_invalid_choice(self):
        self.data_source.tree_config_status_fields = ["FOO"]
        with self.assertRaises(ValidationError) as error:
            self.data_source.full_clean()
        self.assertIn("Value 'FOO' is not a valid choice.", error.exception.messages[0])

    def test_clean_should_remove_duplicates(self):
        self.data_source.tree_config_status_fields = [m.OrgUnit.VALIDATION_NEW, m.OrgUnit.VALIDATION_NEW]
        self.data_source.clean()
        self.assertEqual(self.data_source.tree_config_status_fields, [m.OrgUnit.VALIDATION_NEW])


class DataSourceFilterForUserTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account, cls.source, _version, cls.project = cls.create_account_datasource_version_project(
            "Belgium source", "Belgium", "Belgium project"
        )
        cls.other_account, cls.other_source, _version, _project = cls.create_account_datasource_version_project(
            "France source", "France", "France project"
        )
        # A second project of the same account must not return the source twice.
        cls.source.projects.add(m.Project.objects.create(name="Belgium project 2", account=cls.account))
        cls.source_without_project = m.DataSource.objects.create(name="Source without project")
        cls.user = cls.create_user_with_profile(username="belgium_user", account=cls.account)

    def test_only_the_sources_of_the_user_account(self):
        self.assertEqual([self.source], list(m.DataSource.objects.filter_for_user(self.user)))

    def test_none_for_anonymous_user(self):
        self.assertEqual([], list(m.DataSource.objects.filter_for_user(AnonymousUser())))
