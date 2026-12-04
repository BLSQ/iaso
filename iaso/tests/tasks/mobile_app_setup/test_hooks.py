from unittest import mock

from django.test import SimpleTestCase

from iaso.tasks.mobile_app_setup.hooks import get_response_editors, register_export_hook


class ExportHooksTest(SimpleTestCase):
    def setUp(self):
        self.export_hooks = []
        patcher = mock.patch("iaso.tasks.mobile_app_setup.hooks.export_hooks", self.export_hooks)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_register_export_hook_once(self):
        def export_hook(project, options):
            return None

        register_export_hook(export_hook)
        register_export_hook(export_hook)

        self.assertEqual(self.export_hooks, [export_hook])

    def test_export_hooks_are_called_with_the_project_and_options(self):
        project = mock.sentinel.project
        calls = []

        def edit_response(filename, payload):
            pass

        def export_hook(project, options):
            calls.append((project, options))
            return edit_response

        register_export_hook(export_hook)

        self.assertEqual(get_response_editors(project, {"a": 1}), [edit_response])
        self.assertEqual(calls, [(project, {"a": 1})])

    def test_export_hooks_returning_none_are_skipped(self):
        def edit_response(filename, payload):
            pass

        register_export_hook(lambda project, options: None)
        register_export_hook(lambda project, options: edit_response)

        self.assertEqual(get_response_editors(mock.sentinel.project, {}), [edit_response])
