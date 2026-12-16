from django.contrib.auth import get_user_model

from iaso import models as m
from iaso.models.tenant_users import UserCreationData, UsernameAlreadyExistsError, get_unique_username
from iaso.test import TestCase


User = get_user_model()


class TenantUserModelTestCase(TestCase):
    """
    Test `TenantUser` model.
    """

    @classmethod
    def setUpTestData(cls):
        cls.account_1 = m.Account.objects.create(name="Account 1")
        cls.account_2 = m.Account.objects.create(name="Account 2")

        cls.single_user = cls.create_user_with_profile(username="john", email="john@doe.com", account=cls.account_1)

        cls.multi_main_user = User.objects.create(username="main_user", email="main_user@health.org")
        cls.multi_main_user.set_password("p4ssword")
        cls.multi_main_user.save()
        cls.multi_account_user_1 = cls.create_user_with_profile(
            username="user_1", email="user_1@health.org", account=cls.account_1
        )
        cls.multi_account_user_2 = cls.create_user_with_profile(
            username="user_2", email="user_2@health.org", account=cls.account_2
        )

        cls.tenant_user_1 = m.TenantUser.objects.create(
            main_user=cls.multi_main_user, account_user=cls.multi_account_user_1
        )
        cls.tenant_user_2 = m.TenantUser.objects.create(
            main_user=cls.multi_main_user, account_user=cls.multi_account_user_2
        )

    def test_str(self):
        user_without_profile = User.objects.create(username="no_profile", email="no_profile@health.org")
        tenant_user_without_profile = m.TenantUser.objects.create(
            main_user=self.multi_main_user, account_user=user_without_profile
        )

        self.assertEqual(str(tenant_user_without_profile), "main_user -- no_profile (Unknown)")
        self.assertEqual(str(self.tenant_user_1), "main_user -- user_1 (Account 1)")
        self.assertEqual(str(self.tenant_user_2), "main_user -- user_2 (Account 2)")

    def test_account(self):
        """
        Test the `account` property.
        """
        self.assertEqual(self.tenant_user_1.account, self.account_1)
        self.assertEqual(self.tenant_user_2.account, self.account_2)

    def test_get_other_accounts(self):
        self.assertQuerysetEqual(self.tenant_user_1.get_other_accounts(), [self.account_2])
        self.assertQuerysetEqual(self.tenant_user_2.get_other_accounts(), [self.account_1])

    def test_get_all_account_users(self):
        self.assertCountEqual(
            self.tenant_user_1.get_all_account_users(), [self.multi_account_user_1, self.multi_account_user_2]
        )
        self.assertCountEqual(
            self.tenant_user_2.get_all_account_users(), [self.multi_account_user_1, self.multi_account_user_2]
        )

    def test_is_multi_account_user(self):
        self.assertFalse(m.TenantUser.is_multi_account_user(self.single_user))
        self.assertFalse(m.TenantUser.is_multi_account_user(self.multi_main_user))
        self.assertTrue(m.TenantUser.is_multi_account_user(self.multi_account_user_1))
        self.assertTrue(m.TenantUser.is_multi_account_user(self.multi_account_user_2))


class TenantUserManagerTestCase(TestCase):
    """
    Test `TenantUserManager` model's manager.
    """

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Account")
        cls.user_creation_data = UserCreationData(
            username="john_doe",
            email="john@doe.com",
            first_name="John",
            last_name="Doe",
            account=cls.account,
        )

    def test_get_unique_username(self):
        username = "user"
        account_name = "account foo"
        unique_username = get_unique_username(username, account_name)
        self.assertEqual(unique_username, "user_account_foo")

        username = "x" * User._meta.get_field("username").max_length
        account_name = "too_long"
        unique_username = get_unique_username(username, account_name)
        self.assertEqual(len(unique_username), 150)

    def test_create_user_or_tenant_user_with_no_preexisting_user(self):
        """
        No preexisting user.
        """
        new_user, tenant_main_user, tenant_account_user = m.TenantUser.objects.create_user_or_tenant_user(
            data=self.user_creation_data
        )
        self.assertIsNotNone(new_user)
        self.assertIsNone(tenant_main_user)
        self.assertIsNone(tenant_account_user)

        # Users.
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(new_user.username, self.user_creation_data.username)
        self.assertEqual(new_user.email, self.user_creation_data.email)
        self.assertEqual(new_user.first_name, self.user_creation_data.first_name)
        self.assertEqual(new_user.last_name, self.user_creation_data.last_name)

        # Tenant Users.
        self.assertEqual(m.TenantUser.objects.count(), 0)

        # Iaso Profiles.
        self.assertFalse(hasattr(new_user, "iaso_profile"))

    def test_create_user_or_tenant_user_with_preexisting_user_for_same_account(self):
        self.create_user_with_profile(
            username=self.user_creation_data.username, email=self.user_creation_data.email, account=self.account
        )
        with self.assertRaises(UsernameAlreadyExistsError):
            m.TenantUser.objects.create_user_or_tenant_user(data=self.user_creation_data)

    def test_create_user_or_tenant_user_refuses_preexisting_user_of_another_account_by_default(self):
        other_account = m.Account.objects.create(name="Other Account")
        other_account_user = self.create_user_with_profile(
            username=self.user_creation_data.username, email="john@doe.com", account=other_account
        )
        other_account_user.set_password("p4ssword")
        other_account_user.save()

        with self.assertRaisesMessage(UsernameAlreadyExistsError, "Username already exists."):
            m.TenantUser.objects.create_user_or_tenant_user(data=self.user_creation_data)

        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(m.TenantUser.objects.count(), 0)
        other_account_user.refresh_from_db()
        self.assertEqual(other_account_user.username, self.user_creation_data.username)
        self.assertTrue(other_account_user.check_password("p4ssword"))

    def test_create_user_or_tenant_user_refuses_preexisting_user_without_profile_by_default(self):
        superuser = User.objects.create(username=self.user_creation_data.username, is_superuser=True)

        with self.assertRaisesMessage(UsernameAlreadyExistsError, "Username already exists."):
            m.TenantUser.objects.create_user_or_tenant_user(data=self.user_creation_data)

        self.assertEqual(list(User.objects.values_list("id", flat=True)), [superuser.pk])
        self.assertEqual(m.TenantUser.objects.count(), 0)

    def test_create_user_or_tenant_user_never_links_superuser_without_profile(self):
        superuser = User.objects.create(username=self.user_creation_data.username, is_superuser=True)
        superuser.set_password("p4ssword")
        superuser.save()

        with self.assertRaisesMessage(UsernameAlreadyExistsError, "Username already exists."):
            m.TenantUser.objects.create_user_or_tenant_user(data=self.user_creation_data, allow_link=True)

        self.assertEqual(list(User.objects.values_list("id", flat=True)), [superuser.pk])
        self.assertEqual(m.TenantUser.objects.count(), 0)
        superuser.refresh_from_db()
        self.assertTrue(superuser.check_password("p4ssword"))

    def test_create_user_or_tenant_user_never_links_staff_of_another_account(self):
        other_account = m.Account.objects.create(name="France")
        staff_user = self.create_user_with_profile(
            username=self.user_creation_data.username, account=other_account, is_staff=True
        )

        with self.assertRaisesMessage(UsernameAlreadyExistsError, "Username already exists."):
            m.TenantUser.objects.create_user_or_tenant_user(data=self.user_creation_data, allow_link=True)

        self.assertEqual(list(User.objects.values_list("id", flat=True)), [staff_user.pk])
        self.assertEqual(m.TenantUser.objects.count(), 0)
        staff_user.refresh_from_db()
        self.assertEqual(staff_user.username, self.user_creation_data.username)

    def test_create_user_or_tenant_user_never_links_account_user_of_superuser(self):
        main_user = User.objects.create(username="john_doe_main", is_superuser=True)
        account_user = self.create_user_with_profile(
            username=self.user_creation_data.username, account=m.Account.objects.create(name="France")
        )
        m.TenantUser.objects.create(main_user=main_user, account_user=account_user)

        with self.assertRaisesMessage(UsernameAlreadyExistsError, "Username already exists."):
            m.TenantUser.objects.create_user_or_tenant_user(data=self.user_creation_data, allow_link=True)

        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(list(main_user.tenant_users.values_list("account_user", flat=True)), [account_user.pk])

    def test_create_user_or_tenant_user_for_preexisting_user_with_multiple_account(self):
        """
        The user already exists and has multiple accounts: add an account.
        """
        main_user = User.objects.create(username=self.user_creation_data.username, email="john@doe.com")
        main_user.set_password("p4ssword")
        main_user.save()

        account_1 = m.Account.objects.create(name="Account 1")
        account_user_1 = self.create_user_with_profile(
            username="john_doe_account_1", email="john@doe.com", account=account_1
        )
        m.TenantUser.objects.create(main_user=main_user, account_user=account_user_1)

        account_2 = m.Account.objects.create(name="Account 2")
        account_user_2 = self.create_user_with_profile(
            username="john_doe_account_2", email="john@doe.com", account=account_2
        )
        m.TenantUser.objects.create(main_user=main_user, account_user=account_user_2)

        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(m.TenantUser.objects.count(), 2)

        new_user, tenant_main_user, tenant_account_user = m.TenantUser.objects.create_user_or_tenant_user(
            data=self.user_creation_data, allow_link=True
        )
        self.assertIsNone(new_user)
        self.assertIsNotNone(tenant_main_user)
        self.assertIsNotNone(tenant_account_user)

        # Users.
        self.assertEqual(User.objects.count(), 4)
        main_user = User.objects.get(username="john_doe")
        account_user_1 = User.objects.get(
            username=get_unique_username(self.user_creation_data.username, account_1.name)
        )
        account_user_2 = User.objects.get(
            username=get_unique_username(self.user_creation_data.username, account_2.name)
        )
        account_user_3 = new_user = User.objects.get(
            username=get_unique_username(self.user_creation_data.username, self.user_creation_data.account.name)
        )

        self.assertEqual(new_user.email, self.user_creation_data.email)
        self.assertEqual(new_user.first_name, self.user_creation_data.first_name)
        self.assertEqual(new_user.last_name, self.user_creation_data.last_name)

        self.assertEqual(main_user.check_password("p4ssword"), True)
        self.assertFalse(new_user.has_usable_password())

        # Tenant Users.
        self.assertEqual(m.TenantUser.objects.count(), 3)
        self.assertCountEqual(
            main_user.tenant_users.values_list("account_user", flat=True),
            [account_user_1.pk, account_user_2.pk, account_user_3.pk],
        )

        self.assertEqual(new_user.tenant_user.main_user, main_user)

        # Iaso Profiles.
        self.assertFalse(hasattr(new_user, "iaso_profile"))

    def test_create_user_or_tenant_user_for_preexisting_user_without_multiple_account(self):
        """
        The user already a single account: we switch him into multiple accounts mode.
        """
        other_account = m.Account.objects.create(name="Other Account")
        other_account_user = self.create_user_with_profile(
            username=self.user_creation_data.username, email="john@doe.com", account=other_account
        )
        other_account_user.set_password("p4ssword")
        other_account_user.save()

        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(m.TenantUser.objects.count(), 0)

        new_user, tenant_main_user, tenant_account_user = m.TenantUser.objects.create_user_or_tenant_user(
            data=self.user_creation_data, allow_link=True
        )
        self.assertIsNone(new_user)
        self.assertIsNotNone(tenant_main_user)
        self.assertIsNotNone(tenant_account_user)

        # Users.
        self.assertEqual(User.objects.count(), 3)
        main_user = User.objects.get(username="john_doe")
        account_user_1 = User.objects.get(
            username=get_unique_username(self.user_creation_data.username, other_account.name)
        )
        account_user_2 = new_user = User.objects.get(
            username=get_unique_username(self.user_creation_data.username, self.user_creation_data.account.name)
        )

        self.assertEqual(new_user.email, self.user_creation_data.email)
        self.assertEqual(new_user.first_name, self.user_creation_data.first_name)
        self.assertEqual(new_user.last_name, self.user_creation_data.last_name)

        self.assertEqual(main_user.check_password("p4ssword"), True)
        self.assertFalse(account_user_1.has_usable_password())
        self.assertFalse(account_user_2.has_usable_password())

        # Tenant Users.
        self.assertEqual(m.TenantUser.objects.count(), 2)
        self.assertCountEqual(
            main_user.tenant_users.values_list("account_user", flat=True), [account_user_1.pk, account_user_2.pk]
        )

        # Iaso Profiles.
        self.assertFalse(hasattr(main_user, "iaso_profile"))
        self.assertTrue(hasattr(account_user_1, "iaso_profile"))

    def test_create_user_or_tenant_user_for_preexisting_user_without_profile(self):
        """
        The user already exists and doesn't have a profile.
        """
        user = User.objects.create(username=self.user_creation_data.username, email="john@doe.com")
        user.set_password("p4ssword")
        user.save()

        new_user, tenant_main_user, tenant_account_user = m.TenantUser.objects.create_user_or_tenant_user(
            data=self.user_creation_data, allow_link=True
        )
        self.assertIsNone(new_user)
        self.assertIsNotNone(tenant_main_user)
        self.assertIsNotNone(tenant_account_user)

        # Users.
        self.assertEqual(User.objects.count(), 2)
        main_user = User.objects.get(id=user.pk)
        account_user = User.objects.get(
            username=get_unique_username(self.user_creation_data.username, self.user_creation_data.account.name)
        )

        self.assertEqual(account_user.email, self.user_creation_data.email)
        self.assertEqual(account_user.first_name, self.user_creation_data.first_name)
        self.assertEqual(account_user.last_name, self.user_creation_data.last_name)

        self.assertEqual(main_user.check_password("p4ssword"), True)
        self.assertFalse(account_user.has_usable_password())

        # Tenant Users.
        self.assertEqual(m.TenantUser.objects.count(), 1)
        self.assertCountEqual(main_user.tenant_users.values_list("account_user", flat=True), [account_user.pk])

        # Iaso Profiles.
        self.assertFalse(hasattr(main_user, "iaso_profile"))
