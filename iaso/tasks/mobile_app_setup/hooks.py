"""Hooks for plugins to edit the API responses saved in the mobile app setup export.

Plugins register an export hook with `register_export_hook()`, in their `AppConfig.ready()`.

The hook, `export_hook(project, options)`, is called once at the start of each export. It returns a response editor,
or None to leave the export unchanged. The response editor, `edit_response(filename, payload)`, is called on every
response and edits `payload` in place, before it's written to `filename` in the zip.
"""

from collections.abc import Callable
from typing import Any, Protocol

from iaso.models import Project


class ResponseEditor(Protocol):
    def __call__(self, filename: str, payload: Any) -> None:
        """Edits `payload` in place, before it's written to `filename` in the zip."""


ExportHook = Callable[[Project, dict], ResponseEditor | None]

export_hooks: list[ExportHook] = []


def register_export_hook(export_hook: ExportHook):
    if export_hook not in export_hooks:
        export_hooks.append(export_hook)


def get_response_editors(project: Project, options: dict) -> list[ResponseEditor]:
    """Calls the registered export hooks for this export, and returns the response editors they returned."""
    response_editors = []
    for export_hook in export_hooks:
        edit_response = export_hook(project, options)
        if edit_response is not None:
            response_editors.append(edit_response)
    return response_editors
