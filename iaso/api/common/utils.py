import logging

from collections.abc import Iterable
from functools import wraps
from traceback import format_exc
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.utils import translation
from django.utils.translation import get_supported_language_variant
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from hat.api_import.models import APIImport
from iaso.api.common import REQUEST_HEADER_INFO_KEYS


logger = logging.getLogger(__name__)


def safe_api_import(key: str, fallback_status=200):
    """This decorator allows to mark api views as "safe imports". This has two effects:

    1. The view will always return a 200 OK status, even if there was an exception while executing it
    2. The posted data will be saved in a APIImport record
    """

    def decorator(f):
        @wraps(f)
        def inner(self, request, *args, **kwargs):
            # First, store the data in a APIImport record
            api_import = APIImport()
            if not request.user.is_anonymous:
                api_import.user = request.user
            api_import.import_type = key
            api_import.app_id = request.GET.get("app_id", default="")
            api_import.app_version = request.GET.get("app_version", default="")
            api_import.headers = {
                request_key: request.META.get(request_key) for request_key in REQUEST_HEADER_INFO_KEYS
            }
            api_import.json_body = request.data
            api_import.save()

            # Run the view in a try/except
            try:
                with transaction.atomic():
                    response = f(self, api_import, request, *args, **kwargs)
            except Exception as e:
                logger.exception("Exception" + str(e))  # For logs
                api_import.has_problem = True
                api_import.exception = format_exc()
                api_import.save()
                response = Response({"res": "a problem happened, but your data was saved"}, status=fallback_status)

            return response

        return inner

    return decorator


def get_export_language(language_code: Optional[str]) -> Optional[str]:
    """Language of an export asked with `?lang=`: None when not asked, the default language when not supported"""
    if not language_code:
        return None
    try:
        return get_supported_language_variant(language_code)
    except LookupError:
        return settings.LANGUAGE_CODE


def translate_export_columns(columns: Iterable[dict], language_code: Optional[str]) -> list[dict]:
    """
    Copies of the csv/xlsx export columns, with their (lazy) "translated_title" as title when `?lang=` is given.

    Without it the titles must never change: API clients (OpenHEXA pipelines, scripts...) read the columns by title.
    The columns without "translated_title" (named after user data: questions, groups...) keep their title.
    """
    language = get_export_language(language_code)
    if not language:
        return [dict(column) for column in columns]
    with translation.override(language):
        return [{**column, "title": str(column.get("translated_title", column["title"]))} for column in columns]


def parse_comma_separated_numeric_values(value: str, field_name: str) -> list:
    """
    Parses a comma-separated string of numeric values and returns a list of integers.
    Raises a ValidationError if the input is not valid.
    """
    ids = [val for val in value.split(",") if val.isnumeric()]
    if not ids:
        raise ValidationError({field_name: ["Invalid value."]})
    return [int(val) for val in ids]


def comma_separated_names(value: Optional[str]) -> list[str]:
    """Splits a comma-separated string of names, without the spaces around them and the empty names."""
    return [name.strip() for name in (value or "").split(",") if name.strip()]


def is_field_referenced(field_name, requested_fields, order):
    """
    Checks if a field is needed for the response, either because it was
    explicitly requested or because it's being used for sorting.
    if no fields specified... do as if all fields are requested
    """
    if not requested_fields:
        return True

    fields_list = requested_fields.split(",")
    return ":all" in fields_list or field_name in fields_list or field_name in order or f"-{field_name}" in order
