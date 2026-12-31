from unittest import mock

from iaso import models as m
from iaso.modules import MODULE_DEFAULT, MODULE_FORM_AI
from iaso.permissions.core_permissions import CORE_USERS_ADMIN_PERMISSION
from iaso.services.organization.create_account import create_account_in_organization
from iaso.test import TestCase


class CreateAccountInOrganizationTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.template_account = m.Account.objects.create(
            name="template",
            modules=[MODULE_DEFAULT.codename, MODULE_FORM_AI.codename],
            custom_translations={"en": {"hello": "Hi"}},
            enforce_password_validation=False,
            anthropic_api_key="sk-test-key",
            user_manual_path="https://manual",
            forum_path="https://forum",
        )
        cls.organization = cls.template_account.organization
        m.AccountFeatureFlag.objects.create(code="FLAG", name="Flag")
        cls.template_account.feature_flags.set(["FLAG"])

        cls.data_source = m.DataSource.objects.create(name="pyramid", organization=cls.organization)
        cls.source_version = m.SourceVersion.objects.create(data_source=cls.data_source, number=1)
        cls.org_unit_type = m.OrgUnitType.objects.create(name="District", organization=cls.organization)
        cls.other_organization_type = m.OrgUnitType.objects.create(
            name="Region", organization=m.Organization.objects.create(name="other organization")
        )

        cls.creator = cls.create_user_with_profile(
            username="creator", account=cls.template_account, language="fr", email="creator@example.com"
        )

    def create(self, creator=None, name="workspace"):
        return create_account_in_organization(
            name=name,
            source_version=self.source_version,
            creator=creator or self.creator,
            template_account=self.template_account,
        )

    def test_account_is_created_in_the_organization_of_the_source_version(self):
        account = self.create()

        self.assertEqual(account.name, "workspace")
        self.assertEqual(account.organization, self.organization)
        self.assertEqual(account.default_version, self.source_version)

    def test_modules_feature_flags_translations_and_configuration_are_copied_from_the_template(self):
        account = self.create()

        self.assertEqual(account.modules, [MODULE_DEFAULT.codename, MODULE_FORM_AI.codename])
        self.assertEqual(list(account.feature_flags.values_list("code", flat=True)), ["FLAG"])
        self.assertEqual(account.custom_translations, {"en": {"hello": "Hi"}})
        self.assertFalse(account.enforce_password_validation)
        self.assertEqual(account.anthropic_api_key, "sk-test-key")
        self.assertEqual(account.user_manual_path, "https://manual")
        self.assertEqual(account.forum_path, "https://forum")

    def test_project_is_linked_to_the_pyramid_and_the_organization_org_unit_types(self):
        account = self.create()

        project = m.Project.objects.get(account=account)
        self.assertQuerySetEqual(project.data_sources.all(), [self.data_source])
        self.assertQuerySetEqual(project.unit_types.all(), [self.org_unit_type])
        self.assertTrue(project.app_id)
        self.assertTrue(project.feature_flags.exists())
        self.assertTrue(project.has_feature(m.FeatureFlag.REQUIRE_AUTHENTICATION))
        self.assertTrue(project.needs_authentication)

    def test_single_account_creator_becomes_a_multi_account_user(self):
        account = self.create()

        self.creator.refresh_from_db()
        main_user = self.creator.tenant_user.main_user
        self.assertEqual(main_user.username, "creator")
        self.assertEqual(
            set(main_user.tenant_users.values_list("account_user__iaso_profile__account", flat=True)),
            {self.template_account.id, account.id},
        )

    def test_multi_account_creator_gets_one_more_account_user(self):
        self.create(name="first workspace")
        self.creator.refresh_from_db()
        main_user = self.creator.tenant_user.main_user

        account = self.create(creator=self.creator, name="second workspace")

        self.assertEqual(main_user.tenant_users.count(), 3)
        self.assertTrue(main_user.tenant_users.filter(account_user__iaso_profile__account=account).exists())

    def test_creator_account_user_gets_a_profile_and_every_module_permission(self):
        account = self.create()

        account_user = m.Profile.objects.get(account=account).user
        self.assertEqual(account_user.iaso_profile.language, "fr")
        self.assertEqual(account_user.email, "creator@example.com")
        self.assertFalse(account_user.has_usable_password())
        permissions = set(account_user.user_permissions.values_list("codename", flat=True))
        self.assertEqual(permissions, {permission.codename for permission in account.permissions_from_active_modules})
        self.assertIn(CORE_USERS_ADMIN_PERMISSION.codename, permissions)

    def test_active_plugins_set_up_the_new_account(self):
        with mock.patch("iaso.services.organization.create_account.set_up_account") as set_up_account:
            account = self.create()

        set_up_account.assert_called_once_with(account, self.template_account)
