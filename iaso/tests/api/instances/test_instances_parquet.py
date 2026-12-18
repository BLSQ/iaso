import datetime
import os
import tempfile

from unittest import mock
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

import duckdb
import pytz

from django.contrib.gis.geos import Point
from django.core.files import File
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework import status

from iaso import models as m
from iaso.models import OrgUnitReferenceInstance
from iaso.models.common import ValidationWorkflowArtefactStatus
from iaso.permissions.core_permissions import (
    CORE_FORMS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION,
    CORE_SUBMISSIONS_PERMISSION,
    CORE_SUBMISSIONS_PII_PERMISSION,
)
from iaso.tests.utils_parquet import BaseAPITransactionTestCase, compare_or_create_snapshot, write_response_to_file


MOCK_DATE = datetime.datetime(2020, 2, 2, 2, 2, 2, tzinfo=pytz.utc)


# This test doesn't use the classic base test
# so that duckdb can see the commited fixtures vs nothing with the usual base test
class InstancesAPITestCase(BaseAPITransactionTestCase):
    @mock.patch("django.utils.timezone.now", lambda: MOCK_DATE)
    def setUp(cls):
        cls.maxDiff = None
        cls.star_wars = star_wars = m.Account.objects.create(name="Star Wars")

        sw_source = m.DataSource.objects.create(name="Galactic Empire", organization=star_wars.organization)
        cls.sw_source = sw_source
        sw_version = m.SourceVersion.objects.create(data_source=sw_source, number=1)
        star_wars.default_version = sw_version
        star_wars.save()
        cls.sw_version = sw_version

        cls.yoda = cls.create_user_with_profile(
            username="yoda",
            last_name="Da",
            first_name="Yo",
            account=star_wars,
            permissions=[CORE_SUBMISSIONS_PERMISSION, CORE_ORG_UNITS_PERMISSION],
        )
        cls.guest = cls.create_user_with_profile(
            username="guest", account=star_wars, permissions=[CORE_SUBMISSIONS_PERMISSION]
        )
        cls.supervisor = cls.create_user_with_profile(
            username="supervisor", account=star_wars, permissions=[CORE_SUBMISSIONS_PERMISSION, CORE_FORMS_PERMISSION]
        )

        cls.jedi_council = m.OrgUnitType.objects.create(
            name="Jedi Council", short_name="Cnc", organization=star_wars.organization
        )

        cls.jedi_council_corruscant_uuid = str(uuid4())
        cls.jedi_council_corruscant = m.OrgUnit.objects.create(
            name="Coruscant Jedi Council",
            source_ref="jedi_council_corruscant_ref",
            version=sw_version,
            validation_status="VALID",
            uuid=cls.jedi_council_corruscant_uuid,
        )
        cls.ou_top_1 = m.OrgUnit.objects.create(
            name="ou_top_1",
            source_ref="jedi_council_corruscant_ref",
            version=sw_version,
        )
        cls.ou_top_2 = m.OrgUnit.objects.create(
            name="ou_top_2",
            source_ref="jedi_council_corruscant_ref",
            parent=cls.ou_top_1,
            version=sw_version,
        )
        cls.ou_top_3 = m.OrgUnit.objects.create(
            name="ou_top_3",
            source_ref="jedi_council_corruscant_ref",
            parent=cls.ou_top_2,
            version=sw_version,
        )
        cls.jedi_council_endor = m.OrgUnit.objects.create(
            name="Endor Jedi Council",
            source_ref="jedi_council_endor_ref",
            version=sw_version,
        )
        cls.jedi_council_endor_region = m.OrgUnit.objects.create(
            name="Endor Region Jedi Council",
            parent=cls.jedi_council_endor,
            source_ref="jedi_council_endor_region_ref",
            version=sw_version,
        )

        cls.project = m.Project.objects.create(
            name="Hydroponic gardens", app_id="stars.empire.agriculture.hydroponics", account=star_wars
        )

        cls.project_2 = m.Project.objects.create(name="Project number 2", app_id="project.two", account=star_wars)

        sw_source.projects.add(cls.project)

        cls.form_1 = m.Form.objects.create(name="Hydroponics study", period_type=m.MONTH, single_per_period=True)
        cls.form_5 = m.Form.objects.create(name="Form five", period_type=m.MONTH, single_per_period=True)
        date1 = datetime.datetime(2020, 2, 1, 0, 0, 5, tzinfo=pytz.UTC)
        date2 = datetime.datetime(2020, 2, 3, 0, 0, 5, tzinfo=pytz.UTC)
        date3 = datetime.datetime(2020, 2, 5, 0, 0, 5, tzinfo=pytz.UTC)

        with patch("django.utils.timezone.now", lambda: date1):
            cls.instance_1 = cls.create_form_instance(
                form=cls.form_1,
                period="202001",
                org_unit=cls.jedi_council_corruscant,
                project=cls.project,
                created_by=cls.yoda,
                last_modified_by=cls.guest,
                export_id="Vzhn0nceud1",
                source_created_at=date1,
                uuid="uuid1",
                accuracy=21.00,
                location=Point(1.51, 7.31, 13),
                json={"_version": "2032156231-test_version"},
            )

        with patch("django.utils.timezone.now", lambda: date1):
            cls.instance_2 = cls.create_form_instance(
                form=cls.form_1,
                period="202002",
                org_unit=cls.jedi_council_corruscant,
                project=cls.project,
                created_by=cls.guest,
                last_modified_by=cls.guest,
                export_id="oBWh7t0saJ2",
                source_created_at=date1,
                uuid="uuid2",
                accuracy=22.00,
                location=Point(1.52, 7.32, 13),
                json={"_version": "2032156231-test_version"},
            )
        with patch("django.utils.timezone.now", lambda: date2):
            cls.instance_3 = cls.create_form_instance(
                form=cls.form_1,
                period="202002",
                org_unit=cls.jedi_council_corruscant,
                project=cls.project,
                created_by=cls.supervisor,
                last_modified_by=cls.guest,
                export_id="ZYpZroOLbz3",
                source_created_at=date2,
                uuid="uuid3",
                accuracy=23.00,
                location=Point(1.53, 7.33, 13),
                json={"_version": "2032156231-test_version"},
            )
        with patch("django.utils.timezone.now", lambda: date3):
            cls.instance_4 = cls.create_form_instance(
                form=cls.form_1,
                period="202003",
                org_unit=cls.jedi_council_corruscant,
                project=cls.project,
                created_by=cls.yoda,
                export_id="oBWh7t0saJ4",
                last_modified_by=cls.guest,
                source_created_at=date3,
                uuid="uuid4",
                accuracy=24.00,
                location=Point(1.54, 7.34, 13),
                json={"_version": "2032156231-test_version"},
            )

        cls.form_2 = m.Form.objects.create(
            name="Hydroponic public survey",
            form_id="sample2",
            device_field="deviceid",
            location_field="geoloc",
            period_type="QUARTER",
            single_per_period=True,
        )

        # Form without period
        cls.form_3 = m.Form.objects.create(
            name="Hydroponic public survey III",
            form_id="sample34",
            device_field="deviceid",
            location_field="geoloc",
            # period_type="QUARTER",
            # single_per_period=True,
        )

        cls.form_4 = m.Form.objects.create(
            name="Hydroponic public survey IV",
            form_id="sample26",
            device_field="deviceid",
            location_field="geoloc",
            period_type="QUARTER",
            single_per_period=True,
        )

        form_2_file_mock = mock.MagicMock(spec=File)
        form_2_file_mock.name = "test.xml"
        cls.form_2.form_versions.create(file=form_2_file_mock, version_id="2020022401")
        cls.form_2.org_unit_types.add(cls.jedi_council)
        cls.instance_5 = cls.create_form_instance(
            form=cls.form_2,
            period="202001",
            org_unit=cls.jedi_council_corruscant,
            project=cls.project,
            created_by=cls.yoda,
            uuid="uuid5",
        )
        cls.form_2.save()

        # Instance saved without period
        cls.form_3.form_versions.create(file=form_2_file_mock, version_id="2020022401")
        cls.form_3.org_unit_types.add(cls.jedi_council)
        cls.instance_6 = cls.create_form_instance(
            form=cls.form_3,
            org_unit=cls.jedi_council_corruscant,
            project=cls.project,
            created_by=cls.supervisor,
            uuid="uuid6",
        )
        cls.form_3.save()

        # A deleted Instance
        cls.form_4.form_versions.create(file=form_2_file_mock, version_id="2020022402")
        cls.form_4.org_unit_types.add(cls.jedi_council)
        cls.instance_7 = cls.create_form_instance(
            form=cls.form_4,
            period="2020Q1",
            org_unit=cls.jedi_council_corruscant,
            project=cls.project,
            deleted=True,
            created_by=cls.yoda,
            uuid="uuid7",
        )
        cls.form_4.save()

        with patch("django.utils.timezone.now", lambda: date3):
            cls.instance_8 = cls.create_form_instance(
                form=cls.form_5,
                period="202003",
                org_unit=cls.jedi_council_corruscant,
                project=cls.project_2,
                created_by=cls.yoda,
                source_created_at=date3,
            )
        with patch("django.utils.timezone.now", lambda: datetime.datetime(2020, 2, 10, 0, 0, 5, tzinfo=pytz.UTC)):
            cls.instance_5.save()
            cls.instance_6.save()

        cls.project.unit_types.add(cls.jedi_council)
        cls.project.forms.add(cls.form_1)
        cls.project.forms.add(cls.form_2)
        cls.project.forms.add(cls.form_3)
        cls.project.forms.add(cls.form_4)
        sw_source.projects.add(cls.project)
        cls.project.save()

    def test_can_retrieve_instances_in_parquet_format(self):
        self.yoda.iaso_profile.projects.add(self.instance_1.project)
        self.client.force_authenticate(self.yoda)

        # Mark instance_1 as a reference instance.
        OrgUnitReferenceInstance.objects.create(
            org_unit=self.jedi_council_corruscant, instance=self.instance_1, form=self.form_1
        )
        # the form's validation workflow and the submissions' validation status are exported too
        # (an unrelated workflow first, so the workflow id can't be equal to the form id by chance)
        self.create_validation_workflow(account=self.star_wars, name="Unrelated workflow")
        workflow = self.create_validation_workflow(account=self.star_wars, forms=[self.form_1])
        self.instance_1.general_validation_status = ValidationWorkflowArtefactStatus.APPROVED
        self.instance_1.save()
        instances = [self.instance_1, self.instance_2, self.instance_3, self.instance_4]

        # 9, not 8: with_status() now spends one extra query checking whether the filtered-in form(s) are
        # single_per_period, to be able to skip the (expensive on large datasets) duplicates computation otherwise.
        with self.assertNumQueries(9):
            response = self.client.get(
                f"/api/instances/?form_ids={self.instance_1.form.id}&parquet=true&order=id",
                headers={"Content-Type": "text/csv"},
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)

            self.assert_parquet_content_type(response)

            with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
                write_response_to_file(response, f)

                compare_or_create_snapshot(
                    parquet_path=f.name,
                    snapshot_path="./iaso/tests/fixtures/snapshots/test_can_retrieve_instances_in_parquet_format.csv",
                    context={
                        "instances": instances,
                        "form_id": self.instance_1.form.id,
                        "org_unit_id": self.instance_1.org_unit_id,
                        "workflow_id": workflow.id,
                    },
                )

    def test_parquet_export_django_side_queries_are_constant(self):
        """The parquet export builds one big query (`build_submissions_queryset` uses
        `.values()`/`.annotate()`, never instantiating Instance objects) that DuckDB scans
        via its own direct Postgres connection -- so Django's query log only ever sees the
        small, fixed setup queries (permission checks, Form lookup, `SELECT 1`), regardless
        of how many instances actually match. This is what keeps parquet export immune to
        per-row work (like the csv/xlsx export, see test_django_side_queries_are_constant in
        test_instances_duckdb_export.py)."""
        self.yoda.iaso_profile.projects.add(self.instance_1.project)
        self.client.force_authenticate(self.yoda)

        # Warm up the permission caches (auth_permission, project-permission queries) attached
        # to `self.yoda`/the request user first: those are memoized after the first request and
        # would otherwise make the two measurements below differ for reasons unrelated to row count.
        self.client.get(f"/api/instances/?form_ids={self.instance_1.form.id}&parquet=true&order=id")

        def num_django_queries_for(n_extra_instances):
            created = [
                self.create_form_instance(
                    form=self.form_1,
                    period="202001",
                    org_unit=self.jedi_council_corruscant,
                    project=self.instance_1.project,
                    created_by=self.yoda,
                )
                for _ in range(n_extra_instances)
            ]
            with CaptureQueriesContext(connection) as ctx:
                response = self.client.get(
                    f"/api/instances/?form_ids={self.instance_1.form.id}&parquet=true&order=id",
                    headers={"Content-Type": "text/csv"},
                )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assert_parquet_content_type(response)
            for instance in created:
                instance.delete()
            return len(ctx.captured_queries)

        queries_for_0_extra = num_django_queries_for(0)
        queries_for_6_extra = num_django_queries_for(6)

        self.assertEqual(queries_for_0_extra, queries_for_6_extra)

    def test_parquet_supports_the_export_filters(self):
        """the submissions page sends the same filters for the csv/xlsx/parquet exports

        One test with subtests rather than one test per filter family: as a TransactionTestCase,
        each test method pays a flush of every table (~1.5s).
        """
        self.yoda.iaso_profile.projects.add(self.instance_1.project)
        self.client.force_authenticate(self.yoda)
        workflow = self.create_validation_workflow(account=self.star_wars, forms=[self.form_1])
        other_workflow = self.create_validation_workflow(account=self.star_wars, name="Other workflow")
        self.instance_1.general_validation_status = ValidationWorkflowArtefactStatus.APPROVED
        self.instance_1.save()

        def parquet_ids(filters):
            response = self.client.get(f"/api/instances/?form_ids={self.form_1.id}&parquet=true&{filters}")
            self.assertEqual(response.status_code, status.HTTP_200_OK, response)
            with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
                write_response_to_file(response, f)
                # used by the UI for the download progress
                self.assertEqual(int(response["X-File-Size"]), os.path.getsize(f.name))
                with duckdb.connect() as con:
                    return sorted(row[0] for row in con.execute(f"SELECT iaso_subm_id FROM '{f.name}'").fetchall())

        all_ids = sorted(i.id for i in (self.instance_1, self.instance_2, self.instance_3, self.instance_4))
        cases = [
            # all the form_1 submissions are in the "VALID" Coruscant Jedi Council
            ("org_unit_status=VALID", all_ids),
            ("org_unit_status=NEW", []),
            ("search=Coruscant", all_ids),
            (f"search=ids:{self.instance_1.id}", [self.instance_1.id]),
            ("deviceId=99999", []),
            # closes a $$ ... $$ quoted string: the search must not be able to end the sql given to duckdb
            ("search=" + quote("a$$) ; SELECT 42; --"), []),
            (f"workflow_ids={workflow.id}", all_ids),
            (f"workflow_ids={other_workflow.id}", []),
            ("validation_status=APPROVED", [self.instance_1.id]),
            ("validation_status=REJECTED", []),
        ]
        for filters, expected_ids in cases:
            with self.subTest(filters=filters):
                self.assertEqual(parquet_ids(filters), expected_ids)

    def test_parquet_export_hides_pii_questions(self):
        """only the questions whitelisted in `non_pii_fields`, unless the user has the PII permission"""
        self.form_1.non_pii_fields = ["muac"]
        self.form_1.possible_fields = [
            {"name": "first_name", "label": "First name", "type": "text"},
            {"name": "muac", "label": "MUAC", "type": "decimal"},
        ]
        self.form_1.save()
        self.instance_1.json = {"first_name": "Amina", "muac": "12.5", "_version": "1"}
        self.instance_1.save()
        self.yoda.iaso_profile.projects.add(self.instance_1.project)
        pii_user = self.create_user_with_profile(
            username="pii_user",
            account=self.star_wars,
            permissions=[CORE_SUBMISSIONS_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION],
        )

        def exported_answers(user):
            self.client.force_authenticate(user)
            response = self.client.get(f"/api/instances/?form_ids={self.form_1.id}&parquet=true&order=id")
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
                write_response_to_file(response, f)
                with duckdb.connect() as con:
                    cursor = con.execute(f"SELECT * FROM '{f.name}' WHERE iaso_subm_id = {self.instance_1.id}")
                    columns = [c[0] for c in cursor.description]
                    row = cursor.fetchone()
            # the answers, without the submission metadata (iaso_subm_ prefixed columns)
            return {column: value for column, value in zip(columns, row) if not column.startswith("iaso_subm_")}

        self.assertEqual(exported_answers(self.yoda), {"muac": "12.5"}, "first_name is not in non_pii_fields")
        self.assertEqual(exported_answers(pii_user), {"first_name": "Amina", "muac": "12.5"})

    def test_parquet_export_only_and_exclude_question_names(self):
        """One test with subtests: as a TransactionTestCase, each test method pays a flush of every table"""
        self.form_1.non_pii_fields = ["muac", "instanceID"]
        self.form_1.possible_fields = [
            {"name": "first_name", "label": "First name", "type": "text"},
            {"name": "muac", "label": "MUAC", "type": "decimal"},
            {"name": "instanceID", "label": "instanceID", "type": "calculate"},
        ]
        self.form_1.save()
        self.yoda.iaso_profile.projects.add(self.instance_1.project)
        self.client.force_authenticate(self.yoda)

        def exported_questions(params):
            response = self.client.get(f"/api/instances/?form_ids={self.form_1.id}&parquet=true&{params}")
            self.assertEqual(response.status_code, status.HTTP_200_OK, response)
            with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
                write_response_to_file(response, f)
                with duckdb.connect() as con:
                    columns = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{f.name}'").fetchall()]
            self.assertIn("iaso_subm_id", columns, "the submission metadata is always exported")
            return [column for column in columns if not column.startswith("iaso_subm_")]

        cases = [
            ("", ["muac", "instanceID"]),
            ("only_question_names=MUAC", ["muac"]),
            ("exclude_question_names=instanceID", ["muac"]),
            # spaces around the names and empty names are ignored
            ("only_question_names=muac,%20instanceID,", ["muac", "instanceID"]),
            # first_name is hidden by the PII configuration: asking for it doesn't export it
            ("only_question_names=first_name,instanceID", ["instanceID"]),
        ]
        for params, expected_questions in cases:
            with self.subTest(params=params):
                self.assertEqual(exported_questions(params), expected_questions)

        errors = [
            ("only_question_names=muac&exclude_question_names=instanceID", "can't be used together"),
            ("only_question_names=age", "Unknown question names: age"),
        ]
        for params, error in errors:
            with self.subTest(params=params):
                response = self.client.get(f"/api/instances/?form_ids={self.form_1.id}&parquet=true&{params}")
                self.assertIn(error, self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)["error"])

    def test_bad_request_parquet_validates_unknown_query_param(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            f"/api/instances/?form_ids={self.instance_1.form.id}&parquet=true&unknown_unsupported_filter=bad_param"
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            response.json(),
            {
                "error": "Unsupported query parameters for parquet exports: unknown_unsupported_filter. Allowed parameters dateFrom, dateTo, deviceId, deviceOwnershipId, endPeriod, exclude_question_names, form_ids, jsonContent, missionIds, modificationDateFrom, modificationDateTo, only_question_names, order, orgUnitParentId, orgUnitTypeId, org_unit_status, parquet, planningIds, project_ids, referenceInstances, search, sentDateFrom, sentDateTo, showDeleted, startPeriod, status, userIds, validation_status, withLocation, workflow_ids"
            },
        )
