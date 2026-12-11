from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from iaso.plugins import extra_org_unit_permissions, plugin_log_access, set_up_account


class PluginRegistryTest(SimpleTestCase):
    @override_settings(PLUGINS=[])
    def test_empty_plugin_list(self):
        self.assertEqual(extra_org_unit_permissions(object()), [])
        self.assertIsNone(plugin_log_access(object(), object()))

    @override_settings(PLUGINS=["not_a_real_plugin"])
    def test_plugin_without_settings_is_skipped(self):
        self.assertEqual(extra_org_unit_permissions(object()), [])
        self.assertIsNone(plugin_log_access(object(), object()))

    @override_settings(PLUGINS=["not_a_real_plugin"])
    def test_set_up_account_skips_plugins_without_settings(self):
        set_up_account(object(), object())

    def test_set_up_account_calls_every_plugin_that_defines_it(self):
        first, second = mock.Mock(), mock.Mock()
        modules = [SimpleNamespace(set_up_account=first), SimpleNamespace(), SimpleNamespace(set_up_account=second)]
        account, template_account = object(), object()

        with mock.patch("iaso.plugins._plugin_settings_modules", return_value=iter(modules)):
            set_up_account(account, template_account)

        first.assert_called_once_with(account, template_account)
        second.assert_called_once_with(account, template_account)
