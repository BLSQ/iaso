from __future__ import annotations

import copy
import csv
import importlib
import io
import statistics
import time
import typing

from cgi import parse_header
from collections.abc import Iterator
from contextlib import contextmanager
from unittest import mock

import jsonschema
import jwt
import numpy as np
import pandas as pd

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.sql import emit_post_migrate_signal
from django.db import connection, connections, models, transaction
from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from django.test import TestCase as BaseTestCase, TransactionTestCase as BaseTransactionTestCase
from django.urls import clear_url_caches, reverse
from django.utils import timezone
from django_test_migrations.contrib.unittest_case import MigratorTestCase
from django_test_migrations.migrator import Migrator
from jinja2 import Environment, FileSystemLoader
from jsonschema import RefResolver
from openapi_schema_validator import validate
from rest_framework.test import APIClient, APITestCase as BaseAPITestCase

from hat.api_import.models import APIImport
from iaso import models as m
from iaso.permissions.base import PERMISSION_CLASSES, IasoPermission
from iaso.utils.models.soft_deletable import SoftDeletableModel


T = typing.TypeVar("T")

User = get_user_model()


class IasoTestCaseMixin:
    @staticmethod
    def create_user_with_profile(
        *,
        username: str,
        account: m.Account,
        permissions: list[IasoPermission] | None = None,
        org_units: typing.Sequence[m.OrgUnit] | None = None,
        language: str | None = None,
        projects: typing.Sequence[m.Project] | None = None,
        user_roles: typing.Sequence[m.UserRole] | None = None,
        **kwargs,
    ):
        user = User.objects.create(username=username, **kwargs)
        m.Profile.objects.create(user=user, account=account)

        if permissions:
            content_types = []
            for ct in PERMISSION_CLASSES:
                content_types.append(ContentType.objects.get_for_model(ct))
            codenames = [perm.codename for perm in permissions]
            user.user_permissions.set(Permission.objects.filter(codename__in=codenames, content_type__in=content_types))

        if org_units is not None:
            user.iaso_profile.org_units.set(org_units)

        if language is not None:
            user.iaso_profile.language = language
            user.iaso_profile.save()

        if projects is not None:
            user.iaso_profile.projects.set(projects)

        if user_roles is not None:
            user.iaso_profile.user_roles.set(user_roles)

        return user

    @staticmethod
    def create_form_instance(
        *,
        project: m.Project,
        form: m.Form | None = None,
        period: str | None = None,
        org_unit: m.OrgUnit | None = None,
        **kwargs,
    ):
        instance_file_mock = mock.MagicMock(spec=File)
        instance_file_mock.name = "test.xml"

        # Sane defaults, if the source timestamps are not given, set them to the
        # db timestamps.
        if "source_created_at" not in kwargs:
            kwargs["source_created_at"] = timezone.now()
        if "source_updated_at" not in kwargs:
            kwargs["source_updated_at"] = kwargs["source_created_at"] or timezone.now()

        return m.Instance.objects.create(
            form=form,
            period=period,
            org_unit=org_unit,
            file=instance_file_mock,
            project=project,
            **kwargs,
        )

    @staticmethod
    def create_validation_workflow(
        *, account: m.Account, forms: typing.Iterable[m.Form] = (), name: str = "Validation workflow"
    ) -> m.ValidationWorkflow:
        """Create a validation workflow and attach it to the given forms."""
        workflow = m.ValidationWorkflow.objects.create(name=name, account=account)
        for form in forms:
            form.validation_workflow = workflow
            form.save()
        return workflow

    @staticmethod
    def create_file_mock(**kwargs):
        file_mock = mock.MagicMock(spec=File)

        for key, value in kwargs.items():
            setattr(file_mock, key, value)

        return file_mock

    @staticmethod
    def reload_urls(urlconfs: list) -> None:
        """
        Clear the URL cache, because Django caches URLs as soon as they are first loaded.
        This is useful when testing dynamic URLs (e.g. URLs depending on a setting flag).

        Usage:

            with self.settings(settings.FOO=True):
                self.reload_urls(urlconfs)
                // tests

            // Reload URLs without `settings.FOO=True`.
            self.reload_urls(urlconfs)

        """
        for urlconf in urlconfs:
            importlib.reload(importlib.import_module(urlconf))
        clear_url_caches()

    @staticmethod
    def create_base_users(account, permissions: list[IasoPermission], user_name="user"):
        # anonymous user and user without needed permissions
        anon = AnonymousUser()
        user_no_perms = IasoTestCaseMixin.create_user_with_profile(
            username=f"{user_name}_no_perm", account=account, permissions=[]
        )

        user = IasoTestCaseMixin.create_user_with_profile(username=user_name, account=account, permissions=permissions)
        return [user, anon, user_no_perms]

    @staticmethod
    def create_account_datasource_version_project(
        source_name, account_name, project_name, app_id=None
    ) -> tuple[m.Account, m.DataSource, m.SourceVersion, m.Project]:
        """Create a project and all related data: account, data source, source version"""
        organization = m.Organization.objects.create_with_unique_name(account_name)
        data_source = m.DataSource.objects.create(name=source_name, organization=organization)
        source_version = m.SourceVersion.objects.create(data_source=data_source, number=1)
        account = m.Account.objects.create(name=account_name, default_version=source_version, organization=organization)
        app_id = app_id or f"{project_name}.app"
        project = m.Project.objects.create(name=project_name, app_id=app_id, account=account)
        data_source.projects.set([project])

        return account, data_source, source_version, project

    @staticmethod
    def create_org_unit_type(name, projects, category=None):
        type_category = category if category else name
        org_unit_type = m.OrgUnitType.objects.create(
            name=name, category=type_category, organization=projects[0].account.organization
        )
        org_unit_type.projects.set(projects)
        org_unit_type.save()
        return org_unit_type

    @staticmethod
    def create_valid_org_unit(name, type, version):
        org_unit = m.OrgUnit.objects.create(
            org_unit_type=type,
            version=version,
            name=name,
        )
        return org_unit

    def load_fixture_with_jinja_template(
        self, path_to_fixtures: str, fixture_name: str, context: dict | None = None
    ) -> str:
        if context is None:
            context = {}
        # Loads a fixture with Jinja2 templating support - context contains all variables
        env = Environment(loader=FileSystemLoader(path_to_fixtures))
        template = env.get_template(fixture_name)
        return template.render(context)

    def assertExists(self, *instances: models.Model) -> None:
        """Each instance's row is still there and not soft-deleted."""
        for instance in instances:
            row = self._database_row(instance)
            self.assertIsNotNone(row, f"{self._label(instance)} was deleted, it should have been kept")
            self.assertFalse(
                self._is_soft_deleted(row), f"{self._label(instance)} was soft-deleted, it should have been kept"
            )

    def assertSoftDeleted(self, *instances: models.Model) -> None:
        """Each instance's row is still there but soft-deleted. Refreshes the instances from the database."""
        for instance in instances:
            self.assertTrue(
                self._can_be_soft_deleted(instance), f"{type(instance).__name__} rows can't be soft-deleted"
            )
            row = self._database_row(instance)
            self.assertIsNotNone(row, f"{self._label(instance)} was deleted, it should have been soft-deleted")
            self.assertTrue(
                self._is_soft_deleted(row), f"{self._label(instance)} was kept, it should have been soft-deleted"
            )
            instance.refresh_from_db()

    def assertDeleted(self, *instances: models.Model) -> None:
        """Each instance's row is gone: soft-deleting it is not enough."""
        for instance in instances:
            row = self._database_row(instance)
            if row is not None and self._is_soft_deleted(row):
                self.fail(f"{self._label(instance)} was soft-deleted, it should have been deleted")
            self.assertIsNone(row, f"{self._label(instance)} was kept, it should have been deleted")

    @staticmethod
    def _database_row(instance: models.Model) -> models.Model | None:
        # The base manager ignores the soft deletion of the default managers.
        return type(instance)._base_manager.filter(pk=instance.pk).first()

    @staticmethod
    def _can_be_soft_deleted(instance: models.Model) -> bool:
        # SoftDeletableModel sets `deleted_at`, older models like Instance set `deleted`.
        return isinstance(instance, (SoftDeletableModel, m.Instance))

    @staticmethod
    def _is_soft_deleted(row: models.Model) -> bool:
        if isinstance(row, SoftDeletableModel):
            return row.deleted_at is not None
        if isinstance(row, m.Instance):
            return row.deleted
        return False

    @staticmethod
    def _label(instance: models.Model) -> str:
        # Not str(instance): __str__ can follow foreign keys to rows already deleted.
        return f"{type(instance).__name__}[{instance.pk}]"


class SwaggerTestCaseMixin(BaseAPITestCase):
    """
    This mixin purpose is to be able to validate any response against the generated swagger schema
    """

    # The OpenAPI schema is identical for the whole test run (it only depends on the URL conf and
    # serializers, not on the request). Generating it via drf-spectacular is expensive (~1s for the
    # whole API), so we cache it once for the whole process instead of regenerating it on every
    # `validate_openapi_response` call. See IA-5186.
    _openapi_schema_cache = None

    def get_openapi_schema(self):
        if SwaggerTestCaseMixin._openapi_schema_cache is None:
            res = self.client.get(reverse("swagger-schema"), data={"format": "json"})
            self.assertEqual(res.status_code, 200)
            SwaggerTestCaseMixin._openapi_schema_cache = res.json()
        return SwaggerTestCaseMixin._openapi_schema_cache

    # def resolve_refs(self, schema):
    #     return jsonref.replace_refs(schema)

    def normalize_schema(self, schema):
        if isinstance(schema, dict):
            if schema.get("nullable") is True:
                t = schema.get("type")
                if isinstance(t, str):
                    schema["type"] = [t, "null"]
                elif isinstance(t, list) and "null" not in t:
                    schema["type"] = [*t, "null"]
                elif "allOf" in schema:
                    schema["anyOf"] = [
                        {"type": "null"},
                        {"allOf": schema["allOf"]},
                    ]
                    schema.pop("allOf", None)

                schema.pop("nullable", None)

            # OpenAPI 3.0 exclusive bounds are flags on `minimum` / `maximum` (e.g. generated for DecimalFields),
            # JSON Schema 2020-12 expects the bound itself (a validator would read `True` as `1`)
            for exclusive_key, bound_key in (("exclusiveMinimum", "minimum"), ("exclusiveMaximum", "maximum")):
                if schema.get(exclusive_key) is True and bound_key in schema:
                    schema[exclusive_key] = schema.pop(bound_key)
                elif schema.get(exclusive_key) is False:
                    schema.pop(exclusive_key)

            for v in schema.get("properties", {}).values():
                self.normalize_schema(v)

            if "items" in schema:
                self.normalize_schema(schema["items"])

            for key in ("allOf", "oneOf", "anyOf"):
                if key in schema:
                    for sub in schema[key]:
                        self.normalize_schema(sub)

        return schema

    def get_component_schema(self, openapi_schema, name: str, as_array: bool = False):
        if as_array:
            return {"type": "array", "items": openapi_schema["components"]["schemas"][name]}
        return openapi_schema["components"]["schemas"][name]

    def validate_openapi_response(self, data, schema_name: str, as_array: bool = False):
        # Deep-copy the cached schema: `normalize_schema` mutates the schema in place, so we must not
        # touch the shared cache (it is reused across every test of the run).
        openapi = copy.deepcopy(self.get_openapi_schema())

        for component_schema in openapi["components"]["schemas"].values():
            self.normalize_schema(component_schema)

        # extract schema AFTER resolution
        schema = self.get_component_schema(openapi, schema_name)

        # normalize OpenAPI quirks
        schema = self.normalize_schema(schema)

        # validate
        if as_array:
            schema = {
                "type": "array",
                "items": schema,
            }

        # Resolve local references against the original OpenAPI document.
        resolver = RefResolver.from_schema(openapi)
        validate(data, schema, resolver=resolver)

    def assertResponseCompliantToSwagger(self, data, schema, as_array=False):
        try:
            self.validate_openapi_response(data, schema, as_array=as_array)
        except jsonschema.ValidationError as ex:
            self.fail(msg=str(ex))


class TestCase(BaseTestCase, IasoTestCaseMixin):
    pass


class FastFlushTransactionTestCase(BaseTransactionTestCase, IasoTestCaseMixin):
    """
    Empties the tables after each test with DELETE instead of Django's TRUNCATE of every table:
    on the ~200 mostly empty tables of the test database, TRUNCATE takes ~1.4s (new files for every
    table and index), DELETE ~0.05s.
    Doesn't support `available_apps` / `serialized_rollback` (not used in iaso).
    """

    def _fixture_teardown(self):
        for db_name in self._databases_names(include_mirrors=False):
            connection = connections[db_name]
            tables = connection.introspection.django_table_names(only_existing=True, include_views=False)
            # the foreign keys created by Django are deferrable: the tables can be emptied in any order
            sql = "SET CONSTRAINTS ALL DEFERRED;" + "".join(
                f"DELETE FROM {connection.ops.quote_name(table)};" for table in tables
            )
            with transaction.atomic(using=db_name), connection.cursor() as cursor:
                cursor.execute(sql)
            # like the flush command: recreate the content types and permissions
            emit_post_migrate_signal(verbosity=0, interactive=False, db=db_name)


def try_json(response):
    try:
        return response.json()
    except Exception:
        return response.content


class APIAssertionsMixin:
    """
    Shared by APITestCase and the API tests that can't inherit from it (TransactionTestCase).
    """

    def assertJSONResponse(self, response: typing.Any, expected_status_code: int):
        self.assertIsInstance(response, HttpResponse)
        self.assertEqual(expected_status_code, response.status_code, try_json(response))

        if expected_status_code != 204:
            self.assertEqual("application/json", response["Content-Type"], try_json(response))

        if response.content:
            return response.json()

        return None


class PerfTestCaseMixin(BaseTestCase):
    @staticmethod
    def analyze_touched_tables() -> list[str]:
        """
        ANALYZE every table modified in the current transaction (e.g. by test fixtures).
        Cause when you insert a lot of data in the test case, postgres won't have time to do it itself.
        """
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT schemaname, relname
                FROM pg_stat_xact_user_tables
                WHERE n_tup_ins + n_tup_upd + n_tup_del > 0
                """
            )
            tables = cursor.fetchall()
            for schema, table in tables:
                cursor.execute(f'ANALYZE "{schema}"."{table}"')
        return [table for _, table in tables]

    @contextmanager
    def assertDurationTakesLessEqual(self, max_duration: float, verbose: bool = False) -> Iterator[None]:
        start = time.perf_counter()

        yield

        duration = time.perf_counter() - start

        if verbose:
            print(f"Execution took {duration:.3f}s")

        self.assertLessEqual(
            duration,
            max_duration,
            f"Execution took {duration:.3f}s (max: {max_duration:.3f}s)",
        )

    def assertDurationTakesLessEqualForNIterations(
        self,
        func: typing.Callable[[], T],
        max_duration: float,
        assert_func: typing.Callable[[T], T] | None = None,
        iterations: int = 5,
        verbose: bool = False,
    ) -> T:
        if iterations < 1:
            raise ValueError("iterations must be greater than 0")

        durations = []

        rtn = None
        for _ in range(iterations):
            cache.clear()

            start = time.perf_counter()
            rtn = func()
            durations.append(time.perf_counter() - start)

            if assert_func:
                assert_func(rtn)

        average = statistics.mean(durations)

        if verbose:
            print(f"Average: {average:.3f}s (min: {min(durations):.3f}s, max: {max(durations):.3f}s)")

        self.assertLessEqual(
            average,
            max_duration,
            f"Average execution took {average:.3f}s (max: {max_duration:.3f}s, iterations: {iterations})",
        )
        return rtn


class APITestCase(IasoTestCaseMixin, APIAssertionsMixin, PerfTestCaseMixin, BaseAPITestCase):
    client: APIClient

    def setUp(self):
        """Make sure we have a fresh client at the beginning of each test"""

        self.client = APIClient()

    def assertFileResponse(
        self,
        response: typing.Any,
        expected_status_code: int,
        expected_content_type: str,
        *,
        expected_attachment_filename: str | None = None,
        streaming: bool = False,
    ):
        self.assertEqual(expected_status_code, response.status_code)
        self.assertEqual(expected_content_type, response["Content-Type"])

        if expected_attachment_filename is not None:
            value, params = parse_header(response.get("Content-Disposition"))
            self.assertEqual(value, "attachment")
            self.assertEqual(params.get("filename"), expected_attachment_filename)

        content = response.getvalue()

        if streaming:
            self.assertIsInstance(response, StreamingHttpResponse)
            # we need to force the reading of the whole content stream - some errors might be hidden in the generator
            self.assertIsInstance(list(content), list)
        else:
            self.assertIsInstance(response, (HttpResponse, FileResponse))
        return content

    def assertCsvFileResponse(
        self,
        response: typing.Any,
        expected_name: str | None = None,
        streaming: bool = False,
        return_as_lists: bool = False,
        return_as_str: bool = False,
    ):
        content = self.assertFileResponse(
            response,
            expected_status_code=200,
            expected_content_type="text/csv",
            expected_attachment_filename=expected_name,
            streaming=streaming,
        )
        # "utf-8-sig": strips the UTF-8 BOM some CSV exports start with (for Excel), if any
        decoded_response = content.decode("utf-8-sig")

        if return_as_lists:
            response_string = "".join(s for s in decoded_response)
            reader = csv.reader(io.StringIO(response_string), delimiter=",")
            return list(reader)
        if return_as_str:
            return decoded_response.replace("\r\n", "\n").strip()
        return None

    def assertXlsxFileResponse(
        self,
        response: typing.Any,
        expected_name: str | None = None,
        streaming: bool = False,
    ) -> tuple[list, dict]:
        content = self.assertFileResponse(
            response,
            expected_status_code=200,
            expected_content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            expected_attachment_filename=expected_name,
            streaming=streaming,
        )
        excel_data = pd.read_excel(content, engine="openpyxl")

        excel_columns = list(excel_data.columns.ravel())
        data_dict = excel_data.replace({np.nan: None}).to_dict()

        return excel_columns, data_dict

    def assertValidListData(
        self,
        *,
        list_data: typing.Mapping,
        results_key: str | None,
        expected_length: int,
        paginated: bool = False,
    ):
        if results_key is not None:  # typical list case: we have a specific result key
            self.assertIn(results_key, list_data)
            self.assertIsInstance(list_data[results_key], list)
            self.assertEqual(expected_length, len(list_data[results_key]))
        else:  # if straightforward list responses without result keys, for custom list methods or bulk create
            self.assertIsInstance(list_data, list)
            self.assertEqual(expected_length, len(list_data))

        if paginated:
            self.assertHasField(list_data, "has_next", bool)
            self.assertHasField(list_data, "has_previous", bool)
            self.assertHasField(list_data, "page", int)
            self.assertHasField(list_data, "pages", int)
            self.assertHasField(list_data, "limit", int)

    def assertHasField(self, data: typing.Mapping, field_name: str, cls: type, *, optional: bool = False):
        if not optional:
            self.assertIn(field_name, data)

        if field_name in data and (not optional or data[field_name] is not None):
            self.assertIsInstance(data[field_name], cls)

    def assertHasError(self, data: typing.Mapping, field_name: str, error_message: str | None = None):
        self.assertIn(field_name, data)
        if error_message is not None:
            self.assertIn(error_message, data[field_name])

    def assertAPIImport(
        self,
        import_type: str,
        *,
        request_body: typing.Any,
        has_problems: bool,
        exception_contains_string: str | None = None,
        exception_contains_code: str | None = None,
    ):
        """Make sure that a APIImport has been correctly generated"""

        last_api_import = APIImport.objects.order_by("-created_at").first()
        self.assertIsNotNone(last_api_import)
        self.assertIsInstance(last_api_import.headers, dict)
        self.assertEqual(last_api_import.json_body, request_body)
        self.assertEqual(last_api_import.import_type, import_type)
        self.assertEqual(has_problems, last_api_import.has_problem, f"{last_api_import} - {last_api_import.exception}")

        self.assertIsInstance(last_api_import.headers, dict)

        if has_problems is False:
            self.assertEqual(last_api_import.exception, "")
        if exception_contains_string is not None:
            self.assertTrue(
                exception_contains_string in last_api_import.exception,
                f"{exception_contains_string} not found in {last_api_import.exception}",
            )
        if exception_contains_code is not None:
            self.assertTrue(exception_contains_code in last_api_import.exception)

    def assertValidProjectData(self, project_data: typing.Mapping):
        self.assertHasField(project_data, "id", int)
        self.assertHasField(project_data, "name", str)
        self.assertHasField(project_data, "feature_flags", list)
        self.assertHasField(project_data, "created_at", float)
        self.assertHasField(project_data, "updated_at", float)
        self.assertHasField(project_data, "needs_authentication", bool)

    def assertValidTaskAndInDB(self, jr, status="QUEUED", name=None):
        task_dict = jr["task"]
        self.assertEqual(task_dict["status"], status, task_dict)

        task = m.Task.objects.get(id=task_dict["id"])
        self.assertTrue(task)
        if name:
            self.assertEqual(task.name, name)

        return task

    def assertValidSimpleSchema(self, data: typing.Mapping, schema: typing.Mapping):
        for field, expected_type in schema.items():
            self.assertIn(field, data)
            if isinstance(expected_type, list):
                self.assertTrue(any(isinstance(data[field], t) for t in expected_type))
            else:
                self.assertIsInstance(data[field], expected_type)

    def assertPartial(self, expected, actual, path=""):
        if isinstance(expected, dict):
            self.assertTrue(isinstance(actual, dict), f"{path} should be a dict")
            for k, v in expected.items():
                self.assertTrue(k in actual, f"Missing key at {path}{k}")
                self.assertPartial(v, actual[k], f"{path}{k}.")
        elif isinstance(expected, list):
            self.assertTrue(isinstance(actual, list), f"{path} should be a list")
            self.assertTrue(len(expected) <= len(actual), f"{path} list too short")
            for i, v in enumerate(expected):
                self.assertPartial(v, actual[i], f"{path}[{i}].")
        else:
            self.assertEqual(expected, actual, f"{path} expected {expected}, got {actual}")


class FileUploadToTestCase(TestCase, IasoTestCaseMixin):
    """
    Common setup for testing file upload_to functions that rely on account and user information.
    On every test, the default_storage is cleared to avoid name conflicts.
    """

    def setUp(self):
        # Preparing test data
        account_1_name = "test account 1"
        self.account_1, self.data_source_1, self.version_1, self.project_1 = (
            self.create_account_datasource_version_project("source 1", account_1_name, "project 1")
        )
        account_2_name = "***///"
        self.account_2, self.data_source_2, self.version_2, self.project_2 = (
            self.create_account_datasource_version_project("source 2", account_2_name, "project 2")
        )

        self.user_1 = self.create_user_with_profile(account=self.account_1, username="user 1")
        self.user_2 = self.create_user_with_profile(account=self.account_2, username="user 2")
        self.user_no_profile = User.objects.create(username="user no profile", first_name="User", last_name="NoProfile")

        # Removing all InMemoryFileNodes inside the storage to avoid name conflicts - some can be kept by previous test classes
        default_storage._root._children.clear()  # see InMemoryFileStorage in django/core/files/storage/memory.py
        super().setUp()


class MockClamavScanResults:
    def __init__(self, state, details, passed):
        self.state = state
        self.details = details
        self.passed = passed


class PasswordValidationTestMixin:
    ERROR_PASSWORD_TOO_SHORT = "This password is too short. It must contain at least 8 characters."
    ERROR_PASSWORD_TOO_COMMON = "This password is too common."
    ERROR_PASSWORD_TOO_SIMILAR_USERNAME = "The password is too similar to the username."
    ERROR_PASSWORD_TOO_SIMILAR_EMAIL = "The password is too similar to the email address."
    ERROR_PASSWORD_TOO_SIMILAR_FIRST_NAME = "The password is too similar to the first name."
    ERROR_PASSWORD_TOO_SIMILAR_LAST_NAME = "The password is too similar to the last name."
    ERROR_PASSWORD_NUMERIC = "This password is entirely numeric."


class IasoMigratorTestCase(MigratorTestCase):
    num_queries = None

    def setUp(self) -> None:
        super(BaseTransactionTestCase, self).setUp()
        self._migrator = Migrator(self.database_name)
        self.old_state = self._migrator.apply_initial_migration(
            self.migrate_from,
        )
        self.prepare()
        if self.num_queries:
            with self.assertNumQueries(self.num_queries):
                self.new_state = self._migrator.apply_tested_migration(self.migrate_to)
        else:
            self.new_state = self._migrator.apply_tested_migration(self.migrate_to)


class AuthTokenTestCaseMixin:
    """Sign and decode JWTs with any key, e.g. to build tokens signed with an old `SECRET_KEY`."""

    def sign(self, token, key: str) -> str:
        raw = jwt.encode(token.payload, key, algorithm="HS256")
        return raw.decode() if isinstance(raw, bytes) else raw  # PyJWT < 2 returns bytes

    def decode_with(self, raw_token: str, key: str) -> dict:
        return jwt.decode(raw_token, key, algorithms=["HS256"])
