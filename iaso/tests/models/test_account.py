from django.db import IntegrityError
from django.test import override_settings

from iaso.models import Account, AccountConfig, get_account_config
from iaso.test import TestCase


class AccountModelTestCase(TestCase):
    def test_name_unique(self):
        """No duplicates are allowed in account names"""
        Account.objects.create(name="a")
        with self.assertRaises(IntegrityError):
            Account.objects.create(name="a")

    def test_short_sanitized_name(self):
        short_name = Account.objects.create(name="abc")
        self.assertEqual(short_name.short_sanitized_name, "abc")

        long_name = Account.objects.create(name="abcdefghijklmnopqrstuvwxyz0123456789")
        self.assertEqual(long_name.short_sanitized_name, "abcdefghijklmnopqrstuvwxyz0123")  # only 30 chars

        name_with_special_chars = Account.objects.create(name="a!@#$%^&*()_+")
        self.assertEqual(name_with_special_chars.short_sanitized_name, "a")

        name_with_spaces = Account.objects.create(name="a  b  c  d e f g  h i j k l m   n o p q r s   t u v w   x y z")
        # trailing _ is removed (30th char), and spaces are replaced with underscores
        self.assertEqual(name_with_spaces.short_sanitized_name, "a_b_c_d_e_f_g_h_i_j_k_l_m_n_o")

        invalid_name = Account.objects.create(name="$$$%%^^&&**")
        self.assertEqual(invalid_name.short_sanitized_name, "invalid_name")


@override_settings(USER_MANUAL_PATH="https://default.manual", FORUM_PATH="https://default.forum")
class GetAccountConfigTestCase(TestCase):
    def test_get_account_config_returns_the_account_values(self):
        account = Account.objects.create(
            name="account",
            anthropic_api_key="sk-test-key",
            enforce_password_validation=False,
            user_manual_path="https://account.manual",
            forum_path="https://account.forum",
        )

        self.assertEqual(
            get_account_config(account),
            AccountConfig(
                anthropic_api_key="sk-test-key",
                enforce_password_validation=False,
                user_manual_path="https://account.manual",
                forum_path="https://account.forum",
            ),
        )

    def test_get_account_config_falls_back_to_defaults_when_the_account_has_no_values(self):
        account = Account.objects.create(name="account", anthropic_api_key="", user_manual_path="", forum_path=None)

        self.assertEqual(
            get_account_config(account),
            AccountConfig(
                anthropic_api_key=None,
                enforce_password_validation=True,
                user_manual_path="https://default.manual",
                forum_path="https://default.forum",
            ),
        )
