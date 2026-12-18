import datetime
import json
import tempfile

from rest_framework import status

from iaso import models as m
from iaso.permissions.core_permissions import CORE_ORG_UNITS_PERMISSION
from iaso.test import APITestCase
from iaso.tests.utils_parquet import BaseAPITransactionTestCase, read_parquet, write_response_to_file


IN_RANGE = {"dateFrom": "2026-01-01", "dateTo": "2026-12-31"}


class SubmissionsFilterData:
    """Brussels: 2 submissions in 2026 and 1 in 2025, Antwerp: 1 in 2025, Liège: 1 in 2026.

    Ghent only has 2026 submissions that don't count: deleted, without file, from a test device, from another account.
    Groups: "Hospitals" has Brussels and Antwerp, "Universities" has Brussels and Liège.
    """

    def create_data(self):
        belgium = m.Account.objects.create(name="Belgium")
        project = m.Project.objects.create(name="Health", app_id="be.health", account=belgium)
        source = m.DataSource.objects.create(name="Belgium pyramid", organization=belgium.organization)
        source.projects.add(project)
        version = m.SourceVersion.objects.create(data_source=source, number=1)
        belgium.default_version = version
        belgium.save()
        form = m.Form.objects.create(name="Household visit")
        form.projects.add(project)
        city = m.OrgUnitType.objects.create(name="City", organization=belgium.organization)
        city.projects.add(project)

        def org_unit(name):
            return m.OrgUnit.objects.create(
                name=name, version=version, org_unit_type=city, validation_status=m.OrgUnit.VALIDATION_VALID
            )

        def submission(org_unit, year, day, **fields):
            fields = {"project": project, "file": "visit.xml", **fields}
            instance = m.Instance.objects.create(form=form, org_unit=org_unit, **fields)
            created_at = datetime.datetime(year, 6, day, tzinfo=datetime.timezone.utc)
            m.Instance.objects.filter(pk=instance.pk).update(created_at=created_at)

        brussels, antwerp, liege = org_unit("Brussels"), org_unit("Antwerp"), org_unit("Liège")
        ghent = org_unit("Ghent")
        submission(brussels, 2026, 1)
        submission(brussels, 2026, 2)
        submission(brussels, 2025, 1)
        submission(antwerp, 2025, 1)
        submission(liege, 2026, 3)

        france = m.Account.objects.create(name="France")
        france_project = m.Project.objects.create(name="Santé", app_id="fr.sante", account=france)
        test_device = m.Device.objects.create(installation_id="test-phone", test_device=True)
        submission(ghent, 2026, 4, deleted=True)
        submission(ghent, 2026, 4, file="")
        submission(ghent, 2026, 4, device=test_device)
        submission(ghent, 2026, 4, project=france_project)

        self.hospitals = m.Group.objects.create(name="Hospitals", source_version=version)
        self.hospitals.org_units.add(brussels, antwerp)
        self.universities = m.Group.objects.create(name="Universities", source_version=version)
        self.universities.org_units.add(brussels, liege)

        return self.create_user_with_profile(
            username="brussels", account=belgium, permissions=[CORE_ORG_UNITS_PERMISSION]
        )


class OrgUnitsSubmissionsFilterAPITestCase(SubmissionsFilterData, APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = cls.create_data(cls)

    def search(self, fields="id,name", **search):
        """Same request as the org units page, which by default doesn't ask for instances_count."""
        self.client.force_authenticate(self.user)
        params = {"order": "name", "limit": 50, "page": 1, "searches": json.dumps([search]), "fields": fields}
        return self.assertJSONResponse(self.client.get("/api/orgunits/", params), status.HTTP_200_OK)

    def assertSearchNames(self, expected_names, **search):
        res = self.search(**search)
        self.assertEqual([org_unit["name"] for org_unit in res["orgunits"]], expected_names, search)
        self.assertEqual(res["count"], len(expected_names), search)

    def test_submissions_dates(self):
        self.assertSearchNames(["Brussels", "Liège"], **IN_RANGE)
        self.assertSearchNames(["Brussels", "Liège"], dateFrom="2026-01-01")
        self.assertSearchNames(["Antwerp", "Brussels"], dateTo="2025-12-31")

    def test_submissions_dates_with_has_instances(self):
        self.assertSearchNames(["Brussels", "Liège"], hasInstances="true", **IN_RANGE)
        self.assertSearchNames(["Antwerp", "Brussels"], hasInstances="true", dateTo="2025-12-31")

    def test_submissions_dates_with_groups(self):
        both_groups = f"{self.hospitals.id},{self.universities.id}"
        self.assertSearchNames(["Brussels"], group=str(self.hospitals.id), **IN_RANGE)
        self.assertSearchNames(["Brussels", "Liège"], group=both_groups, **IN_RANGE)
        self.assertSearchNames(["Antwerp", "Brussels", "Liège"], group=both_groups)

    def test_instances_count_is_not_multiplied_by_the_dates(self):
        res = self.search(fields="id,name,instances_count", dateFrom="2026-01-01")

        self.assertEqual(
            [(ou["name"], ou["instances_count"]) for ou in res["orgunits"]], [("Brussels", 3), ("Liège", 1)]
        )


class OrgUnitsSubmissionsFilterParquetTestCase(SubmissionsFilterData, BaseAPITransactionTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.create_data()

    def assertParquetNames(self, expected_names, **search):
        self.client.force_authenticate(self.user)
        response = self.client.get("/api/orgunits/", {"parquet": "true", "searches": json.dumps([search])})
        self.assertEqual(response.status_code, status.HTTP_200_OK, search)
        with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
            write_response_to_file(response, f)
            names = sorted(row["org_unit_name"] for row in read_parquet(f))
        self.assertEqual(names, expected_names, search)

    def test_parquet_with_submissions_dates(self):
        self.assertParquetNames(["Brussels", "Liège"], **IN_RANGE)
        self.assertParquetNames(["Brussels", "Liège"], dateFrom="2026-01-01")
        self.assertParquetNames(["Antwerp", "Brussels"], dateTo="2025-12-31")
        self.assertParquetNames(["Brussels", "Liège"], hasInstances="true", **IN_RANGE)

    def test_parquet_with_groups(self):
        both_groups = f"{self.hospitals.id},{self.universities.id}"
        self.assertParquetNames(["Antwerp", "Brussels"], group=str(self.hospitals.id))
        self.assertParquetNames(["Antwerp", "Brussels", "Liège"], group=both_groups)
        self.assertParquetNames(["Brussels"], group=str(self.hospitals.id), **IN_RANGE)
        self.assertParquetNames(["Brussels", "Liège"], group=both_groups, **IN_RANGE)
