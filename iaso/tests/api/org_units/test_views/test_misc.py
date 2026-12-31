# TODO: split and reorganize this, along with test_parquet.

import csv
import datetime
import io
import json
import os
import tempfile
import typing

from collections import Counter
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Point, Polygon
from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from rest_framework import status

from hat.audit.models import Modification
from iaso import models as m
from iaso.api.org_units.views import OrgUnitViewSet
from iaso.models import OrgUnit
from iaso.permissions.core_permissions import CORE_ORG_UNITS_PERMISSION, CORE_ORG_UNITS_READ_PERMISSION
from iaso.test import APITestCase
from iaso.utils.gis import simplify_geom


COUNT_INSTANCES = 'COUNT(DISTINCT "iaso_instance"."id")'.lower()
# retrieve()'s `instances_count` (org_unit.descendants().aggregate(Count("instance"))) uses a plain,
# non-distinct COUNT and an ltree descendants filter, so it needs its own marker (COUNT_INSTANCES
# above matches list()'s annotation, which is a different query).
DESCENDANTS_COUNT_QUERY_MARKER = '"iaso_orgunit"."path" <@'.lower()


class OrgUnitAPIUtilsTestCase(SimpleTestCase):
    def test_get_date(self):
        """
        Test OrgUnitViewSet.get_date()
        """
        self.assertEqual(OrgUnitViewSet().get_date(None), None)
        self.assertEqual(OrgUnitViewSet().get_date(""), None)
        self.assertEqual(OrgUnitViewSet().get_date("03-04-2025"), datetime.date(2025, 4, 3))
        self.assertEqual(OrgUnitViewSet().get_date("03/04/2025"), datetime.date(2025, 4, 3))
        self.assertEqual(OrgUnitViewSet().get_date("2025-04-03"), datetime.date(2025, 4, 3))
        self.assertEqual(OrgUnitViewSet().get_date("2025/04/03"), datetime.date(2025, 4, 3))


class OrgUnitAPITestCase(APITestCase):
    ORG_UNIT_CREATE_URL = "/api/orgunits/create_org_unit/"

    @classmethod
    def setUpTestData(cls):
        cls.star_wars = star_wars = m.Account.objects.create(name="Star Wars")
        marvel = m.Account.objects.create(name="MCU")
        cls.project = project = m.Project.objects.create(
            name="Hydroponic gardens",
            app_id="stars.empire.agriculture.hydroponics",
            account=star_wars,
        )
        sw_source = m.DataSource.objects.create(name="Evil Empire")
        sw_source.projects.add(project)
        cls.sw_source = sw_source
        cls.sw_version_1 = sw_version_1 = m.SourceVersion.objects.create(data_source=sw_source, number=1)
        cls.sw_version_2 = sw_version_2 = m.SourceVersion.objects.create(data_source=sw_source, number=2)
        star_wars.default_version = sw_version_1
        star_wars.save()

        cls.jedi_squad = jedi_squad = m.OrgUnitType.objects.create(name="Jedi Squad", short_name="Jds")
        jedi_squad.projects.add(project)
        jedi_squad.save()
        cls.reference_form = reference_form = m.Form.objects.create(
            name="Reference form", period_type=m.MONTH, single_per_period=True
        )
        cls.not_a_reference_form = not_a_reference_form = m.Form.objects.create(
            name="Not a reference form", period_type=m.MONTH, single_per_period=True
        )
        cls.jedi_council = jedi_council = m.OrgUnitType.objects.create(
            name="Jedi Council",
            short_name="Cnc",
        )
        jedi_council.sub_unit_types.add(jedi_squad)
        cls.jedi_council.reference_forms.add(cls.reference_form)
        cls.jedi_council.save()

        cls.mock_multipolygon = mock_multipolygon = MultiPolygon(
            Polygon([[-1.3, 2.5], [-1.7, 2.8], [-1.1, 4.1], [-1.3, 2.5]])
        )
        cls.mock_point = mock_point = Point(x=4, y=50, z=100)
        cls.mock_multipolygon_empty = mock_multipolygon_empty = GEOSGeometry("MULTIPOLYGON EMPTY", srid=4326)

        cls.elite_group = elite_group = m.Group.objects.create(name="Elite councils", source_version=sw_version_1)
        cls.unofficial_group = m.Group.objects.create(name="Unofficial Jedi councils")
        cls.another_group = m.Group.objects.create(name="Another group")

        cls.jedi_council_corruscant = jedi_council_corruscant = m.OrgUnit.objects.create(
            org_unit_type=jedi_council,
            version=sw_version_1,
            name="Corruscant Jedi Council",
            geom=mock_multipolygon,
            catchment=mock_multipolygon,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            source_ref="PvtAI4RUMkr",
            code="code1",
        )

        cls.instance_related_to_reference_form = cls.create_form_instance(
            form=reference_form,
            period="202003",
            org_unit=jedi_council_corruscant,
            project=project,
        )

        cls.instance_not_related_to_reference_form = cls.create_form_instance(
            form=not_a_reference_form,
            period="202003",
            org_unit=jedi_council_corruscant,
            project=project,
        )

        jedi_council_corruscant.groups.set([elite_group])

        cls.jedi_council_endor = jedi_council_endor = m.OrgUnit.objects.create(
            org_unit_type=jedi_council,
            version=sw_version_1,
            name="Endor Jedi Council",
            geom=mock_multipolygon_empty,
            simplified_geom=mock_multipolygon_empty,
            catchment=mock_multipolygon_empty,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code="code2",
        )

        # I am really sorry to have to rely on this ugly hack to set the location field to an empty point, but
        # unfortunately GEOS doesn't seem to support empty 3D geometries yet:
        # see: https://trac.osgeo.org/geos/ticket/1129, https://trac.osgeo.org/geos/ticket/1005 and
        # https://code.djangoproject.com/ticket/33787 for example
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE iaso_orgunit SET location=ST_GeomFromText('POINT Z EMPTY') WHERE id = %s",
                [jedi_council_endor.pk],
            )

        cls.jedi_squad_endor = m.OrgUnit.objects.create(
            parent=jedi_council_endor,
            org_unit_type=jedi_squad,
            version=sw_version_1,
            name="Endor Jedi Squad 1",
            geom=mock_multipolygon,
            catchment=mock_multipolygon,
            location=mock_point,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            source_ref="F9w3VW1cQmb",
            code="code3",
        )
        cls.jedi_squad_endor_2 = m.OrgUnit.objects.create(
            parent=jedi_council_endor,
            org_unit_type=jedi_squad,
            version=sw_version_1,
            name="Endor Jedi Squad 2",
            geom=mock_multipolygon,
            simplified_geom=mock_multipolygon,
            catchment=mock_multipolygon,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code="code4",
        )

        cls.jedi_council_brussels = m.OrgUnit.objects.create(
            org_unit_type=jedi_council,
            version=sw_version_2,
            name="Brussels Jedi Council",
            geom=mock_multipolygon,
            simplified_geom=mock_multipolygon,
            catchment=mock_multipolygon,
            location=mock_point,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code="code5",
        )

        cls.yoda = cls.create_user_with_profile(
            username="yoda", account=star_wars, permissions=[CORE_ORG_UNITS_PERMISSION]
        )
        cls.user_read_permission = cls.create_user_with_profile(
            username="user_read_permission",
            account=star_wars,
            permissions=[CORE_ORG_UNITS_READ_PERMISSION],
        )
        cls.luke = cls.create_user_with_profile(
            username="luke",
            account=star_wars,
            permissions=[CORE_ORG_UNITS_PERMISSION],
            org_units=[jedi_council_endor],
        )
        cls.raccoon = cls.create_user_with_profile(
            username="raccoon", account=marvel, permissions=[CORE_ORG_UNITS_PERMISSION]
        )

        cls.form_1 = form_1 = m.Form.objects.create(
            name="Hydroponics study", period_type=m.MONTH, single_per_period=True
        )

        cls.create_form_instance(
            form=form_1,
            period="202001",
            org_unit=jedi_council_corruscant,
            project=project,
        )

        cls.create_form_instance(
            form=form_1,
            period="202001",
            org_unit=jedi_council_corruscant,
            project=project,
        )

        cls.create_form_instance(
            form=form_1,
            period="202003",
            org_unit=jedi_council_corruscant,
            project=project,
        )

    def setUp(self):
        self.old_counts = self.counts()

    def counts(self) -> dict:
        return {
            m.OrgUnit: m.OrgUnit.objects.count(),
            m.OrgUnitType: m.OrgUnitType.objects.count(),
            Modification: Modification.objects.count(),
        }

    def assertValidOrgUnitListData(self, *, list_data: typing.Mapping, expected_length: int):
        self.assertValidListData(list_data=list_data, results_key="orgUnits", expected_length=expected_length)
        for org_unit_data in list_data["orgUnits"]:
            self.assertValidOrgUnitData(org_unit_data)

    def assertValidOrgUnitData(self, org_unit_data: typing.Mapping):
        self.assertHasField(org_unit_data, "id", int)
        self.assertHasField(org_unit_data, "name", str)

    def assertNoCreation(self):
        self.assertEqual(self.old_counts, self.counts())

    def assertCreated(self, createds: dict):
        new_counts = self.counts()
        diff = {}

        for model in new_counts:
            diff[model] = new_counts[model] - self.old_counts[model]

        self.assertTrue(set(createds.items()).issubset(set(diff.items())))

    def test_org_unit_search_with_ids(self):
        """GET /orgunits/ with a search based on refs"""

        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","search":"refs%3AF9w3VW1cQmb%2CPvtAI4RUMkr","orgUnitParentId":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 2)

    def test_org_unit_search_with_project(self):
        """GET /orgunits/ with a search based on project"""

        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"project":'
            + str(self.project.id)
            + "}]&limit=50"
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 2)

    def test_org_unit_list_depth(self):
        """GET /orgunits/ with a search based on refs"""

        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","depth":"2"}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 2)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","depth":"1"}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 3)
        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","depth":"0"}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 0)
        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","depth":"3"}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 0)

    def test_org_unit_search_with_ref(self):
        """GET /orgunits/ with a search based on ids"""

        self.client.force_authenticate(self.yoda)
        endor_id = self.jedi_council_endor.id
        corr_id = self.jedi_council_corruscant.id

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","search":"ids%3A'
            + str(endor_id)
            + "%2C"
            + str(corr_id)
            + '","orgUnitParentId":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 2)

    def test_org_unit_search_with_external_refs(self):
        """GET /orgunits/ with a search based on refs - real external & fake external (internal)"""
        # First, let's set a source ref on this orgunit, because there is none in the setup
        jedi_counsil_endor_source_ref = "sOuRcErEf"
        self.jedi_council_endor.source_ref = jedi_counsil_endor_source_ref
        self.jedi_council_endor.save()
        self.jedi_council_endor.refresh_from_db()

        invalid_external_ref = "iTsAMeMario"
        invalid_iaso_id = 12345678987654321

        # Let's add a mix of existing and non-existing refs, both external and fake external
        search_criteria = {
            "validation_status": "all",
            "version": self.sw_version_1.id,
            "search": f"refs: {self.jedi_council_corruscant.source_ref} iaso:{invalid_iaso_id} {self.jedi_council_endor.source_ref} iaso:{self.jedi_squad_endor.id} {invalid_external_ref}",
        }
        search_criteria_str = json.dumps(search_criteria)

        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            f"/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{search_criteria_str}]&limit=50"
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_json = response.json()
        self.assertEqual(response_json["count"], 3)
        org_units = response_json["orgunits"]
        self.assertEqual(org_units[0]["id"], self.jedi_council_corruscant.id)
        self.assertEqual(org_units[0]["source_ref"], self.jedi_council_corruscant.source_ref)
        self.assertEqual(org_units[1]["id"], self.jedi_council_endor.id)
        self.assertEqual(org_units[1]["source_ref"], jedi_counsil_endor_source_ref)
        self.assertEqual(org_units[2]["id"], self.jedi_squad_endor.id)

    def test_org_unit_search_with_code(self):
        """GET /orgunits/ with a search based on codes"""
        search_criteria = {
            "validation_status": "all",
            "version": self.sw_version_1.id,
            "search": f"codes: {self.jedi_council_endor.code} {self.jedi_council_corruscant.code} unknown_code",
        }
        search_criteria_str = json.dumps(search_criteria)

        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            f"/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{search_criteria_str}]&limit=50"
        )
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(response_json["count"], 2)
        org_units = response_json["orgunits"]
        self.assertEqual(org_units[0]["id"], self.jedi_council_corruscant.id)
        self.assertEqual(org_units[0]["code"], self.jedi_council_corruscant.code)
        self.assertEqual(org_units[1]["id"], self.jedi_council_endor.id)
        self.assertEqual(org_units[1]["code"], self.jedi_council_endor.code)

    def test_org_unit_search(self):
        """GET /orgunits/ with a search based on name"""

        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","search":"corr","orgUnitParentId":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        ou_id = response.json()["orgunits"][0]["id"]
        self.assertEqual(ou_id, self.jedi_council_corruscant.id)

    def test_org_unit_search_geography_any(self):
        """GET /orgunits/ filtered so only OUs with geolocation are returned.

        This is what happens when a dashboard user choose "Données géographiques - avec point ou territoire"

        With geolocation meaning:
            - the OU has a point location in the location field
            - OR the OU has a shape in the simplified_geom field
            - OR both

        Empty geometries (POINT EMPTY, ...) and NULL values are both considered as "no geolocation" (see IA-1141)
        """
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","geography":"any","dateFrom":null,"dateTo":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()

        # Without filters there would be 5 OU, but 2 are filtered because they lack geolocation: Corruscant jedi council
        # (null values) and Endor Jedi council: empty geometries
        self.assertEqual(json_response["count"], 3)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertNotIn(self.jedi_council_corruscant.id, returned_ou_ids)
        self.assertNotIn(self.jedi_council_endor.id, returned_ou_ids)

    def test_org_unit_search_geography_none(self):
        """GET /orgunits/ filtered so only OUs without geolocation are returned.

        This is what happens when a dashboard user choose "Données géographiques - Sans données géographiques".
        This tests the opposite than test_org_unit_search_geography_any()
        """
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","geography":"none","dateFrom":null,"dateTo":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()

        # Without filters there would be 5 OU, but 3 are filtered because they have geolocation: only Corruscant jedi
        # council and Endor Jedi council are kept
        self.assertEqual(json_response["count"], 2)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertEqual(
            returned_ou_ids,
            {self.jedi_council_corruscant.id, self.jedi_council_endor.id},
        )

    def test_org_unit_search_geography_location(self):
        """GET /orgunits/ filtered so only OUs with a point location are returned"""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","geography":"location","dateFrom":null,"dateTo":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()

        # Only Endor Jedi Squad 1 have non-empty points inthe location field
        self.assertEqual(json_response["count"], 2)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertEqual(returned_ou_ids, {self.jedi_squad_endor.id, self.jedi_council_brussels.id})

    def test_org_unit_search_geography_shape(self):
        """GET /orgunits/ filtered so only OUs with a shape location are returned"""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","geography":"shape","dateFrom":null,"dateTo":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()

        # Only Endor Jedi Squad 1 have non-empty points in the simplified_geom field
        self.assertEqual(json_response["count"], 2)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertEqual(returned_ou_ids, {self.jedi_squad_endor_2.id, self.jedi_council_brussels.id})

    def test_org_unit_search_geography_with_shape_true(self):
        """GET /orgunits/ filtered so only OUs with a shape location are returned"""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","withShape":"true","dateFrom":null,"dateTo":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()

        # Only Endor Jedi Squad 1 have non-empty points in the simplified_geom field
        self.assertEqual(json_response["count"], 2)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertEqual(returned_ou_ids, {self.jedi_squad_endor_2.id, self.jedi_council_brussels.id})

    def test_org_unit_search_geography_with_shape_false(self):
        """GET /orgunits/ filtered so only OUs without a shape location are returned"""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","withShape":"false","dateFrom":null,"dateTo":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()
        self.assertEqual(json_response["count"], 3)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertEqual(
            returned_ou_ids,
            {
                self.jedi_squad_endor.id,
                self.jedi_council_corruscant.id,
                self.jedi_council_endor.id,
            },
        )

    def test_org_unit_search_geography_with_location_true(self):
        """GET /orgunits/ filtered so only OUs with a point location are returned"""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","withLocation":"true","dateFrom":null,"dateTo":null}]&limit=50'
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()
        self.assertEqual(json_response["count"], 2)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertEqual(returned_ou_ids, {self.jedi_squad_endor.id, self.jedi_council_brussels.id})

    def test_org_unit_search_geography_with_location_false(self):
        """GET /orgunits/ filtered so only OUs without a point location are returned"""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"f4511e","withLocation":"false","dateFrom":null,"dateTo":null}]&limit=50'
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        json_response = response.json()
        self.assertEqual(json_response["count"], 3)
        returned_ou_ids = {ou["id"] for ou in json_response["orgunits"]}
        self.assertEqual(
            returned_ou_ids,
            {
                self.jedi_council_corruscant.id,
                self.jedi_council_endor.id,
                self.jedi_squad_endor_2.id,
            },
        )

    def test_org_unit_search_with_open_date(self):
        """GET /orgunits/ with a search based on open date"""

        self.client.force_authenticate(self.yoda)

        self.jedi_council_corruscant.opening_date = None
        self.jedi_council_corruscant.closed_date = None
        self.jedi_council_corruscant.save()
        self.jedi_council_endor.opening_date = datetime.date(2020, 1, 1)
        self.jedi_council_endor.closed_date = None
        self.jedi_council_endor.save()
        self.jedi_squad_endor.opening_date = datetime.date(2020, 1, 1)
        self.jedi_squad_endor.closed_date = datetime.date(2020, 2, 1)
        self.jedi_squad_endor.save()
        self.jedi_squad_endor_2.opening_date = datetime.date(2020, 2, 1)
        self.jedi_squad_endor_2.closed_date = datetime.date(2020, 3, 1)
        self.jedi_squad_endor_2.save()
        self.jedi_council_brussels.opening_date = None
        self.jedi_council_brussels.closed_date = datetime.date(2020, 12, 1)
        self.jedi_council_brussels.save()

        def get_at_date(date: str):
            return self.client.get(
                '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1", "open_date": "'
                + date
                + '"}]&limit=50'
            )

        def check_answer(date: str, org_units: list[OrgUnit]):
            response = get_at_date(date)
            self.assertJSONResponse(response, status.HTTP_200_OK)
            self.assertEqual(response.json()["count"], len(org_units))
            for i, org_unit in enumerate(org_units):
                self.assertEqual(
                    response.json()["orgunits"][i]["id"],
                    org_unit.id,
                    msg=f"{org_unit.name} not found at position {i} for date {date}",
                )

        check_answer(
            "9-10-2025",
            [self.jedi_council_corruscant, self.jedi_council_endor],
        )
        check_answer(
            "1-1-2020",
            [
                self.jedi_council_corruscant,
                self.jedi_council_endor,
                self.jedi_squad_endor,
                self.jedi_council_brussels,
            ],
        )
        check_answer(
            "1-2-2020",  # Date jedi_squad_endor is closed but jedi_squad_endor_2 opens
            [
                self.jedi_council_corruscant,
                self.jedi_council_endor,
                self.jedi_squad_endor_2,
                self.jedi_council_brussels,
            ],
        )

    def test_org_units_tree_super_user(self):
        """Search orgunits tree when the user is a super user"""
        org_unit_country = m.OrgUnit.objects.create(
            name="Country",
            org_unit_type=self.jedi_squad,
            version=self.star_wars.default_version,
        )

        super_user = self.create_user_with_profile(
            username="superUser",
            is_superuser=True,
            account=self.star_wars,
            permissions=[CORE_ORG_UNITS_PERMISSION],
        )
        super_user.iaso_profile.org_units.set([org_unit_country])
        super_user.save()
        super_user.refresh_from_db()
        self.client.force_authenticate(super_user)

        response = self.client.get(
            "/api/orgunits/treesearch/?&rootsForUser=true&defaultVersion=true&validation_status=all&ignoreEmptyNames=true"
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(jr["orgunits"]), 3)

    def test_org_units_tree_user_manager(self):
        """Search orgunits tree when the user is a user manager"""
        org_unit_country = m.OrgUnit.objects.create(
            name="Country",
            org_unit_type=self.jedi_squad,
            version=self.star_wars.default_version,
        )

        user_manager = self.create_user_with_profile(
            username="userManager",
            account=self.star_wars,
            permissions=[CORE_ORG_UNITS_PERMISSION],
        )
        user_manager.iaso_profile.org_units.set([org_unit_country])
        user_manager.save()
        user_manager.refresh_from_db()
        self.client.force_authenticate(user_manager)

        response = self.client.get(
            "/api/orgunits/treesearch/?&rootsForUser=true&defaultVersion=true&validation_status=all&ignoreEmptyNames=true"
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(jr["orgunits"]), 1)

    def test_org_unit_instance_duplicate_search(self):
        """GET /orgunits/ with a search based on duplicates"""

        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","hasInstances":"duplicates","orgUnitParentId":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        ou_id = response.json()["orgunits"][0]["id"]
        self.assertEqual(ou_id, self.jedi_council_corruscant.id)

    def search_org_units(self, **search):
        search = {"validation_status": "all", "orgUnitParentId": None, **search}
        response = self.client.get("/api/orgunits/", {"order": "id", "limit": 50, "searches": json.dumps([search])})
        return self.assertJSONResponse(response, status.HTTP_200_OK)["orgunits"]

    def create_org_unit_with_other_account_instance(self):
        other_project = m.Project.objects.create(
            name="Avengers project", app_id="avengers", account=m.Account.objects.get(name="MCU")
        )
        org_unit = m.OrgUnit.objects.create(
            name="Shared council", org_unit_type=self.jedi_council, version=self.sw_version_1
        )
        self.create_form_instance(form=self.reference_form, period="202003", org_unit=org_unit, project=other_project)
        return org_unit

    def test_org_unit_has_instances_search_ignores_other_accounts_instances(self):
        org_unit = self.create_org_unit_with_other_account_instance()
        self.client.force_authenticate(self.yoda)

        with_instances = {ou["id"] for ou in self.search_org_units(hasInstances="true")}
        without_instances = {ou["id"] for ou in self.search_org_units(hasInstances="false")}

        self.assertNotIn(org_unit.id, with_instances)
        self.assertIn(org_unit.id, without_instances)

    def test_org_unit_instances_count_ignores_other_accounts_instances(self):
        org_unit = self.create_org_unit_with_other_account_instance()
        self.client.force_authenticate(self.yoda)

        [found] = self.search_org_units(search=f"ids:{org_unit.id}")

        self.assertEqual(found["instances_count"], 0)

    def test_org_unit_instance_dates_search(self):
        """GET /orgunits/ with a search based on dates"""

        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            '/api/orgunits/?&order=id&page=1&searchTabIndex=0&searches=[{"validation_status":"all","color":"4dd0e1","dateFrom":"2021-02-10 00:00:00","dateTo":"2050-06-26 23:00:00","orgUnitParentId":null}]&limit=50'
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        instances_count = response.json()["orgunits"][0]["instances_count"]
        self.assertEqual(instances_count, m.Instance.objects.count())

    def test_org_unit_list_without_auth_or_app_id(self):
        """GET /api/orgunits/ with no auth or app id -> 200 with 0 org unit"""

        response = self.client.get("/api/orgunits/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_data = response.json()
        self.assertValidOrgUnitListData(list_data=response_data, expected_length=0)

    def test_org_unit_list_ok(self):
        """GET /api/orgunits/ happy path"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/orgunits/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_data = response.json()
        self.assertValidOrgUnitListData(list_data=response_data, expected_length=5)

    def test_org_unit_list_ok_user_has_org_unit_restrictions(self):
        """GET /api/orgunits/ happy path"""

        self.client.force_authenticate(self.luke)
        response = self.client.get("/api/orgunits/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_data = response.json()
        self.assertValidOrgUnitListData(list_data=response_data, expected_length=3)

    def test_org_unit_list_roots_ok_user_has_org_unit_restrictions(self):
        """GET /api/orgunits/?rootsForUser=true"""

        self.client.force_authenticate(self.luke)
        response = self.client.get("/api/orgunits/?rootsForUser=true")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_data = response.json()
        self.assertValidOrgUnitListData(list_data=response_data, expected_length=1)
        self.assertEqual(self.jedi_council_endor.pk, response_data["orgUnits"][0]["id"])

    def test_org_unit_list_roots_ok_user_no_org_unit_restrictions(self):
        """GET /api/orgunits/?rootsForUser=true"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/orgunits/?rootsForUser=true")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        response_data = response.json()
        self.assertValidOrgUnitListData(list_data=response_data, expected_length=3)
        for orgunit in response_data["orgUnits"]:
            self.assertEqual(orgunit["parent_id"], None)

    def test_org_unit_list_with_as_location_with_group(self):
        """
        Test that `build_org_units_queryset()` which sets `.distinct()` clauses
        when the `group` param is used doesn't cause `Paginator` to fail.
        """
        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/orgunits/?asLocation=true&limit=1&group=1")
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_org_unit_list_without_as_location_with_group(self):
        """
        Test that `build_org_units_queryset()` which sets `.distinct()` clauses
        when the `group` param is used doesn't cause `Paginator` to fail.
        """
        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/orgunits/?limit=1&group=1")
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_org_unit_retrieve_without_auth_or_app_id(self):
        """GET /orgunits/<org_unit_id>/ without auth or app id should result in a 200 empty response"""

        response = self.client.get(f"/api/orgunits/{self.jedi_council_corruscant.id}/")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_org_unit_retrieve_wrong_user(self):
        """GET /orgunits/<org_unit_id>/ with user that does not have access to the org unit -> 404"""

        self.client.force_authenticate(self.luke)
        response = self.client.get(f"/api/orgunits/{self.jedi_council_corruscant.id}/")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_org_unit_retrieve_ok_1(self):
        """GET /orgunits/<org_unit_id>/ happy path (user has no restriction)"""

        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/orgunits/{self.jedi_squad_endor.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(response.json())
        self.assertEqual(response.data["reference_instances"], [])

    def test_org_unit_retrieve_ok_2(self):
        """GET /orgunits/<org_unit_id>/ happy path (user is restricted to a few org units)"""

        self.client.force_authenticate(self.luke)
        response = self.client.get(f"/api/orgunits/{self.jedi_squad_endor.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(response.json())
        self.assertEqual(response.data["reference_instances"], [])

    def test_org_unit_retrieve_with_deep_hierarchy(self):
        """
        GET /orgunits/<org_unit_id>/ shouldn't have N+1 queries with deep hierarchy.
        """
        self.client.force_authenticate(self.yoda)

        parent = self.jedi_council_corruscant
        for i in range(6):
            child = m.OrgUnit.objects.create(
                name=f"Deep Level {i + 1}", version=parent.version, validation_status="VALID", parent=parent
            )
            parent = child

        with self.assertNumQueries(13):
            response = self.client.get(f"/api/orgunits/{parent.id}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_org_unit_retrieve_geo_json(self):
        org_unit = self.jedi_squad_endor

        user = self.luke
        self.client.force_authenticate(user)

        # `geo_json` should be `None` when there is no shape.
        response = self.client.get(f"/api/orgunits/{org_unit.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(response.json())
        self.assertEqual(response.data["geo_json"], None)

        org_unit.geom = MultiPolygon(Polygon([[-1.3, 2.5], [-1.7, 2.8], [-1.1, 4.1], [-1.3, 2.5]]))
        org_unit.simplified_geom = MultiPolygon(Polygon([(0, 0), (0, 1), (1, 1), (0, 0)]))
        org_unit.save()

        # `geo_json` should be the "simplified shape" in most cases.
        response = self.client.get(f"/api/orgunits/{org_unit.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(response.json())
        geo_json_coordinates = response.data["geo_json"]["features"][0]["geometry"]["coordinates"]
        expected_coordinates = [[[[0, 0], [0, 1], [1, 1], [0, 0]]]]
        self.assertEqual(geo_json_coordinates, expected_coordinates)

        allow_shape_edition_flag = m.AccountFeatureFlag.objects.get(code="ALLOW_SHAPE_EDITION")
        user.iaso_profile.account.feature_flags.add(allow_shape_edition_flag)

        # `geo_json` should be the "full shape" when `ALLOW_SHAPE_EDITION` is enabled.
        response = self.client.get(f"/api/orgunits/{org_unit.id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(response.json())
        geo_json_coordinates = response.data["geo_json"]["features"][0]["geometry"]["coordinates"]
        expected_coordinates = [[[[-1.3, 2.5], [-1.7, 2.8], [-1.1, 4.1], [-1.3, 2.5]]]]
        self.assertEqual(geo_json_coordinates, expected_coordinates)

    def test_org_unit_retrieve_with_instances_count(self):
        self.client.force_authenticate(self.yoda)

        parent_org_unit = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            name="Parent",
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        descendant_org_unit = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            name="Descendant",
            parent=parent_org_unit,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=descendant_org_unit,
            project=self.project,
            json={"name": "a", "age": 18, "gender": "M"},
        )

        self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=parent_org_unit,
            project=self.project,
            json={"name": "b", "age": 19, "gender": "F"},
        )
        # Test the descendant instances count
        response_descendant = self.client.get(f"/api/orgunits/{descendant_org_unit.id}/")
        self.assertJSONResponse(response_descendant, status.HTTP_200_OK)
        descendant_instances_count = response_descendant.json()["instances_count"]
        self.assertEqual(descendant_instances_count, 1)

        # Test the parent instances count
        response_parent = self.client.get(f"/api/orgunits/{parent_org_unit.id}/")
        self.assertJSONResponse(response_parent, status.HTTP_200_OK)
        parent_instances_count = response_parent.json()["instances_count"]
        self.assertEqual(parent_instances_count, 2)

    def test_org_unit_retrieve_performance_optimization_no_instance_count(self):
        """Test that instances_count is NOT computed on retrieve() when 'fields' doesn't ask for it"""
        self.client.force_authenticate(self.yoda)

        org_unit = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            name="Coruscant Jedi Temple",
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )
        self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=org_unit,
            project=self.project,
            json={"name": "a", "age": 18, "gender": "M"},
        )

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(f"/api/orgunits/{org_unit.id}/?fields=id,name")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"id": org_unit.id, "name": org_unit.name})
        self.assertNotIn("instances_count", response.json())

        for q in ctx.captured_queries:
            self.assertNotIn(DESCENDANTS_COUNT_QUERY_MARKER, q["sql"].lower(), f"Found unexpected query: {q['sql']}")

    def test_org_unit_retrieve_requested_instances_count_success(self):
        """Verify instances_count IS computed and returned on retrieve() when explicitly requested via 'fields'"""
        self.client.force_authenticate(self.yoda)

        org_unit = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            name="Coruscant Jedi Temple",
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )
        self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=org_unit,
            project=self.project,
            json={"name": "a", "age": 18, "gender": "M"},
        )

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(f"/api/orgunits/{org_unit.id}/?fields=id,name,instances_count")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"id": org_unit.id, "name": org_unit.name, "instances_count": 1})

        self.assertTrue(
            any(DESCENDANTS_COUNT_QUERY_MARKER in q["sql"].lower() for q in ctx.captured_queries),
            "Expected a query computing instances_count",
        )

    def test_org_unit_retrieve_catchment_default(self):
        """Default behavior (no 'fields') is unchanged: catchment is still serialized"""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_council_corruscant  # has a non-empty `catchment` geometry

        response = self.client.get(f"/api/orgunits/{org_unit.id}/")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertIsNotNone(response.json()["catchment"])

    def test_org_unit_retrieve_performance_optimization_no_catchment(self):
        """Test that catchment geometry is NOT serialized (nor even present) on retrieve() when
        'fields' doesn't ask for it -- `fields=` also trims the response to just the requested keys."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_council_corruscant  # has a non-empty `catchment` geometry

        response = self.client.get(f"/api/orgunits/{org_unit.id}/?fields=id,name")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"id": org_unit.id, "name": org_unit.name})
        self.assertNotIn("catchment", response.json())

    def test_org_unit_retrieve_requested_catchment_success(self):
        """Verify catchment geometry IS returned on retrieve() when explicitly requested via 'fields'"""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_council_corruscant  # has a non-empty `catchment` geometry

        response = self.client.get(f"/api/orgunits/{org_unit.id}/?fields=id,name,catchment")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(set(response.json().keys()), {"id", "name", "catchment"})
        self.assertIsNotNone(response.json()["catchment"])

    def test_org_unit_retrieve_requested_catchment_empty_geometry(self):
        """A non-null but empty MultiPolygon `catchment` (falsy in Python, since MultiPolygon is a
        GeometryCollection and defines __len__) must still be serialized when explicitly requested
        via 'fields' -- it shouldn't be treated the same as no catchment at all."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_council_endor  # catchment is `MULTIPOLYGON EMPTY`, not null

        response = self.client.get(f"/api/orgunits/{org_unit.id}/?fields=id,name,catchment")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(set(response.json().keys()), {"id", "name", "catchment"})
        self.assertIsNotNone(response.json()["catchment"])
        self.assertEqual(response.json()["catchment"]["features"][0]["id"], org_unit.id)

    def test_org_unit_retrieve_reference_instances_shape(self):
        """`fields=reference_instances` should return each reference instance's full shape, i.e. the
        submission's answers (`file_content`) and its form's question definitions (`form_descriptor`,
        resolved from the submission's `_version`) -- not just presence/count."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_council_corruscant

        version_id = "2022090601"
        # Reused below for both setting up the FormVersion/Instance and asserting the response, so
        # the test can't pass by accident with an assertion that has quietly drifted from the input.
        form_descriptor = {"name": "data", "type": "survey", "children": [{"name": "age", "type": "integer"}]}
        file_content = {"_version": version_id, "age": 42}

        form_version = m.FormVersion.objects.create(
            form=self.reference_form,
            version_id=version_id,
            form_descriptor=form_descriptor,
        )
        instance = self.create_form_instance(
            form=self.reference_form,
            period="202003",
            org_unit=org_unit,
            project=self.project,
            json=file_content,
            # `Instance.save()` no longer resolves `form_version` from `json["_version"]` on its own.
            form_version=form_version,
        )
        m.OrgUnitReferenceInstance.objects.create(org_unit=org_unit, instance=instance, form=self.reference_form)

        with self.assertNumQueries(28):
            response = self.client.get(f"/api/orgunits/{org_unit.id}/?fields=reference_instances")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(set(data.keys()), {"reference_instances"})
        self.assertEqual(len(data["reference_instances"]), 1)

        [reference_instance] = data["reference_instances"]
        self.assertEqual(reference_instance["id"], instance.id)
        self.assertEqual(reference_instance["form_id"], self.reference_form.id)
        self.assertEqual(reference_instance["form_version_id"], form_version.id)
        self.assertEqual(reference_instance["file_content"], file_content)
        self.assertEqual(reference_instance["form_descriptor"], form_descriptor)

    def test_org_unit_performance_optimization_no_instance_count(self):
        """Test if instances_count is NOT queried when not in 'fields'"""
        self.client.force_authenticate(self.yoda)

        # Request without 'instances_count'
        requested_fields = ["id", "name", "org_unit_type_name"]
        url = f"/api/orgunits/?{urlencode({'fields': ','.join(requested_fields), 'limit': 10}, True)}"

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)

            self.assertJSONResponse(response, status.HTTP_200_OK)
            data = response.json()["orgunits"]

            self.assertNotIn("instances_count", data[0])

        # Ensure none of the executed SQL queries contain the heavy computations
        for q in ctx.captured_queries:
            sql = q["sql"].lower()
            self.assertNotIn(COUNT_INSTANCES, sql, f"Found unexpected query: {sql}")
            self.assertNotIn("instances_count", sql, f"Found unexpected query: {sql}")

    def test_org_unit_requested_instances_count_success(self):
        """Verify that instances_count is correctly returned when requested"""
        self.client.force_authenticate(self.yoda)

        # Explicitly request instances_count
        requested_fields = ",".join(["id", "name", "instances_count"])
        url = f"/api/orgunits/?{urlencode({'fields': requested_fields, 'limit': 10, 'order': 'id'}, True)}"

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)
        self.assertJSONResponse(response, status.HTTP_200_OK)

        # Ensure none of the executed SQL queries contain the heavy computations
        at_least_one_instances_count_query = False
        for q in ctx.captured_queries:
            sql = q["sql"].lower()
            if COUNT_INSTANCES in sql:
                at_least_one_instances_count_query = True

        self.assertTrue(
            at_least_one_instances_count_query,
            "Expected at least one query with instances_count computation : " + COUNT_INSTANCES,
        )

        corruscant = next(ou for ou in response.json()["orgunits"] if ou["id"] == self.jedi_council_corruscant.id)

        # Corruscant has: 1 reference + 1 non-reference + 3 study instances = 5 total
        self.assertIn("instances_count", corruscant)
        self.assertEqual(corruscant["instances_count"], 5)

    def test_can_retrieve_org_units_in_csv_format(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.get(
            f"/api/orgunits/{self.jedi_squad_endor.id}/?format=csv",
            headers={"Content-Type": "text/csv"},
        )
        self.assertFileResponse(response, 200, "text/csv; charset=utf-8")

    def test_can_retrieve_org_units_list_in_csv_format(self):
        """It tests the csv org unit export data"""

        self.yoda.username = "yoda"
        self.yoda.last_name = "Da"
        self.yoda.first_name = "Yo"
        self.yoda.save()

        self.jedi_council_brussels.creator = self.yoda
        self.jedi_council_brussels.save()

        self.client.force_authenticate(self.yoda)

        response = self.client.get("/api/orgunits/?order=id&csv=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "text/csv")

        response_csv = response.getvalue().decode("utf-8")

        response_string = "".join(s for s in response_csv)
        reader = csv.reader(io.StringIO(response_string), delimiter=",")
        data = list(reader)

        headers = data[0]
        self.assertEqual(
            headers,
            [
                "ID",
                "Nom",
                "Type",
                "Latitude",
                "Longitude",
                "Code",
                "Date d'ouverture",
                "Date de fermeture",
                "Date de création",
                "Date de modification",
                "Créé par",
                "Source",
                "Validé",
                "Référence externe",
                "parent 1",
                "parent 2",
                "parent 3",
                "parent 4",
                "Ref Ext parent 1",
                "Ref Ext parent 2",
                "Ref Ext parent 3",
                "Ref Ext parent 4",
                "Total de soumissions",
                self.elite_group.name,
            ],
        )

        first_row = data[1]
        first_row_name = first_row[1]
        self.assertEqual(first_row_name, self.jedi_council_corruscant.name)

        first_row_code = first_row[5]
        self.assertEqual(first_row_code, self.jedi_council_corruscant.code)

    def get_export_titles(self, file_format, lang=None):
        self.client.force_authenticate(self.yoda)
        params = {"order": "id", file_format: "true", **({"lang": lang} if lang else {})}
        response = self.client.get("/api/orgunits/", params)
        if file_format == "xlsx":
            return self.assertXlsxFileResponse(response)[0]
        return self.assertCsvFileResponse(response, streaming=True, return_as_lists=True)[0]

    def create_form(self, name):
        """the export has a submissions count column per form"""
        form = m.Form.objects.create(name=name)
        form.projects.add(self.project)

    def test_export_translated_titles(self):
        # braces: the form name must not be read as a placeholder
        self.create_form("Household {Namur}")
        expected = [
            "ID",
            "Name",
            "Type",
            "Latitude",
            "Longitude",
            "Code",
            "Opening date",
            "Closing date",
            "Creation date",
            "Modification date",
            "Created by",
            "Source",
            "Validation status",
            "External reference",
            "Parent 1",
            "Parent 2",
            "Parent 3",
            "Parent 4",
            "Parent 1 external reference",
            "Parent 2 external reference",
            "Parent 3 external reference",
            "Parent 4 external reference",
            "Total submissions Household {Namur}",
            "Total submissions",
            self.elite_group.name,
        ]
        for file_format in ("csv", "xlsx"):
            with self.subTest(file_format=file_format):
                self.assertEqual(self.get_export_titles(file_format, "en"), expected)

        with self.subTest(lang="fr"):
            titles = self.get_export_titles("csv", "fr")
            self.assertEqual(titles[1], "Nom")
            self.assertEqual(
                titles[-3:], ["Total de soumissions Household {Namur}", "Total de soumissions", self.elite_group.name]
            )

    def test_export_default_titles_ignore_the_browser_language(self):
        """API clients (OpenHEXA pipelines...) read the columns by title: only ?lang= can change them"""
        self.create_form("Household")
        for language in ("en", "fr"):
            with self.subTest(accept_language=language):
                self.client.defaults["HTTP_ACCEPT_LANGUAGE"] = language
                titles = self.get_export_titles("csv")
                self.assertEqual(titles[1], "Nom")
                self.assertEqual(titles[-3:-1], ["Total de soumissions Household", "Total de soumissions"])

    def test_export_titles_are_unique_in_each_language(self):
        for lang in (None, *(code for code, _name in settings.LANGUAGES)):
            with self.subTest(lang=lang):
                counts = Counter(title.lower() for title in self.get_export_titles("csv", lang))
                self.assertEqual([title for title, count in counts.items() if count > 1], [], "duplicate titles")

    def test_can_retrieve_org_units_list_in_xlsx_format(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/orgunits/?&order=id&xlsx=true")
        columns, excel_data = self.assertXlsxFileResponse(response)

        self.assertEqual(
            columns,
            [
                "ID",
                "Nom",
                "Type",
                "Latitude",
                "Longitude",
                "Code",
                "Date d'ouverture",
                "Date de fermeture",
                "Date de création",
                "Date de modification",
                "Créé par",
                "Source",
                "Validé",
                "Référence externe",
                "parent 1",
                "parent 2",
                "parent 3",
                "parent 4",
                "Ref Ext parent 1",
                "Ref Ext parent 2",
                "Ref Ext parent 3",
                "Ref Ext parent 4",
                "Total de soumissions",
                self.elite_group.name,
            ],
        )

        ids = excel_data["ID"]
        self.assertEqual(
            ids,
            {
                0: self.jedi_council_corruscant.id,
                1: self.jedi_council_endor.id,
                2: self.jedi_squad_endor.id,
                3: self.jedi_squad_endor_2.id,
                4: self.jedi_council_brussels.id,
            },
        )

        codes = excel_data["Code"]
        self.assertEqual(
            codes,
            {
                0: self.jedi_council_corruscant.code,
                1: self.jedi_council_endor.code,
                2: self.jedi_squad_endor.code,
                3: self.jedi_squad_endor_2.code,
                4: self.jedi_council_brussels.code,
            },
        )

    def test_export_group_columns(self):
        """one column per group: 1 for its org units, 0 for the other ones"""
        health_centers = m.Group.objects.create(name="Health centers", source_version=self.elite_group.source_version)
        health_centers.org_units.set([self.jedi_council_endor, self.jedi_squad_endor])
        expected = {
            self.jedi_council_corruscant.id: (1, 0),
            self.jedi_council_endor.id: (0, 1),
            self.jedi_squad_endor.id: (0, 1),
            self.jedi_squad_endor_2.id: (0, 0),
            self.jedi_council_brussels.id: (0, 0),
        }
        self.client.force_authenticate(self.yoda)

        with self.subTest(file_format="csv"):
            response = self.client.get("/api/orgunits/?order=id&csv=true")
            header, *rows = self.assertCsvFileResponse(response, streaming=True, return_as_lists=True)
            elite, centers = header.index(self.elite_group.name), header.index(health_centers.name)
            self.assertEqual({int(row[0]): (int(row[elite]), int(row[centers])) for row in rows}, expected)

        with self.subTest(file_format="xlsx"):
            _columns, data = self.assertXlsxFileResponse(self.client.get("/api/orgunits/?order=id&xlsx=true"))
            values = zip(data["ID"].values(), data[self.elite_group.name].values(), data[health_centers.name].values())
            self.assertEqual({pk: (elite, centers) for pk, elite, centers in values}, expected)

    def set_up_org_unit_creation(self):
        return self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "id": None,
                "name": "Test ou ",  # extra white space to test name trimming
                "org_unit_type_id": self.jedi_council.pk,
                "groups": [],
                "sub_source": "",
                "status": False,
                "aliases": ["my alias"],
                "validation_status": "NEW",
                "parent_id": "",
                "source_ref": "",
                "creation_source": "dashboard",
                "opening_date": "01-01-2024",
                "code": "very-nice",
            },
        )

    def test_create_org_unit_with_read_permission(self):
        """Check that we cannot create org unit with org units read only permission"""
        self.client.force_authenticate(self.user_read_permission)
        response = self.set_up_org_unit_creation()
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_create_org_unit_should_fail_with_restricted_editable_org_unit_types(self):
        """
        Check that we cannot create an org unit if writing rights are limited
        by a set of org unit types that we are allowed to modify.
        """
        self.yoda.iaso_profile.editable_org_unit_types.set(
            # Only org units of this type are now writable.
            [self.jedi_squad]
        )
        self.client.force_authenticate(self.yoda)
        response = self.set_up_org_unit_creation()
        json_response = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(json_response[0]["errorKey"], "org_unit_type_id")
        self.assertEqual(
            json_response[0]["errorMessage"],
            "You cannot create or edit an Org unit of this type",
        )
        self.yoda.iaso_profile.editable_org_unit_types.clear()

    def test_create_org_unit(self):
        """Check that we can create org unit with only org units management permission"""
        self.client.force_authenticate(self.yoda)
        response = self.set_up_org_unit_creation()
        self.assertJSONResponse(response, status.HTTP_200_OK)
        json = response.json()
        self.assertValidOrgUnitData(json)
        self.assertEqual(json.get("name"), "Test ou")
        self.assertCreated(
            {
                m.OrgUnit: 1,
            }
        )

    def test_create_org_unit_opening_date_not_anterior_to_closed_date(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "id": None,
                "name": "Test ou",
                "org_unit_type_id": self.jedi_council.pk,
                "groups": [],
                "sub_source": "",
                "status": False,
                "aliases": ["my alias"],
                "validation_status": "NEW",
                "parent_id": "",
                "source_ref": "",
                "creation_source": "dashboard",
                "opening_date": "01-01-2024",
                "closed_date": "01-12-2023",
            },
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

    def test_create_org_unit_minimal(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "Test ou",
                "org_unit_type_id": self.jedi_council.pk,
                "opening_date": "01-01-2024",
            },
        )

        jr = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertValidOrgUnitData(jr)
        self.assertCreated(
            {
                m.OrgUnit: 1,
            }
        )
        ou = m.OrgUnit.objects.get(id=jr["id"])
        # Should have same version as the default version for the account
        self.assertEqual(ou.version, self.star_wars.default_version)

    def test_create_org_unit_with_polygon_geom(self):
        """A Polygon `geom` is stored as a MultiPolygon, with its simplified geom."""
        self.client.force_authenticate(self.yoda)
        data = {"name": "Belgium", "org_unit_type_id": self.jedi_council.pk, "geom": "POLYGON ((0 0, 0 1, 1 1, 0 0))"}

        response = self.client.post(self.ORG_UNIT_CREATE_URL, format="json", data=data)

        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        ou = m.OrgUnit.objects.get(id=jr["id"])
        self.assertEqual(ou.geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")
        self.assertEqual(ou.simplified_geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_create_org_unit_rejects_empty_json_or_point_geom(self):
        """An empty JSON value or a Point `geom` is a 400, not silently ignored or a 500."""
        self.client.force_authenticate(self.yoda)

        for geom in [{}, "POINT (1 2)"]:
            with self.subTest(geom=geom):
                data = {"name": "Belgium", "org_unit_type_id": self.jedi_council.pk, "geom": geom}

                response = self.client.post(self.ORG_UNIT_CREATE_URL, format="json", data=data)

                errors = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual([error["errorKey"] for error in errors], ["geom"])
                self.assertFalse(m.OrgUnit.objects.filter(name="Belgium").exists())

    def test_create_org_unit_with_another_organization_type_is_refused(self):
        other_organization_type = m.OrgUnitType.objects.create(
            name="Avengers", short_name="Av", organization=m.Account.objects.get(name="MCU").organization
        )
        self.client.force_authenticate(self.yoda)

        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={"name": "Test ou", "org_unit_type_id": other_organization_type.pk, "opening_date": "01-01-2024"},
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(m.OrgUnit.objects.filter(name="Test ou").exists())

    def test_create_org_unit_fail_on_parent_not_found(self):
        # returning a 404 is strange, but it was the current behaviour
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "Test ou",
                "org_unit_type_id": self.jedi_council.pk,
                "parent_id": 3446456767657675756,
            },
        )
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
        # we didn't create any new orgunit
        self.assertNoCreation()

    def test_create_org_unit_fail_on_group_not_found(self):
        # returning a 404 is strange, but it was the current behaviour
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "Test ou",
                "org_unit_type_id": self.jedi_council.pk,
                "groups": [3446456767657675756],
            },
        )
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
        # we didn't create any new orgunit
        self.assertNoCreation()

    def test_create_org_unit_group_not_in_same_version(self):
        group = m.Group.objects.create(name="bla")
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "Test ou",
                "org_unit_type_id": self.jedi_council.pk,
                "groups": [group.pk],
                "opening_date": "01-01-2024",
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(jr[0]["errorKey"], "groups")
        self.assertEqual(len(jr), 1)
        # we didn't create any new orgunit
        self.assertNoCreation()

    def test_create_org_unit_group_not_in_same_version_2(self):
        group = m.Group.objects.create(name="bla")
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "Test ou",
                "org_unit_type_id": self.jedi_council.pk,
                "groups": [group.pk],
                "opening_date": "01-01-2024",
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(jr[0]["errorKey"], "groups")
        self.assertEqual(len(jr), 1)
        # we didn't create any new orgunit
        self.assertNoCreation()

    def test_create_org_unit_group_ok_same_version(self):
        group_1 = m.Group.objects.create(name="bla", source_version=self.star_wars.default_version)
        group_2 = m.Group.objects.create(name="bla2", source_version=self.star_wars.default_version)
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "Test ou",
                "org_unit_type_id": self.jedi_council.pk,
                "groups": [group_1.pk, group_2.pk],
                "opening_date": "01-01-2024",
            },
        )

        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        self.assertCreated(
            {
                m.OrgUnit: 1,
            }
        )
        ou = m.OrgUnit.objects.get(id=jr["id"])
        ou_groups = ou.groups.all().order_by("name")
        self.assertEqual(len(ou_groups), 2)
        self.assertEqual(ou_groups[0].name, group_1.name)
        self.assertEqual(ou_groups[1].name, group_2.name)

    def test_create_org_unit_with_reference_instance(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "id": None,
                "name": "Test ou with the reference instance",
                "org_unit_type_id": self.jedi_council.pk,
                "reference_instance_id": self.instance_related_to_reference_form.id,
                "groups": [],
                "sub_source": "",
                "status": False,
                "aliases": ["my alias"],
                "validation_status": "NEW",
                "parent_id": "",
                "source_ref": "",
                "creation_source": "dashboard",
                "opening_date": "01-01-2024",
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        ou = m.OrgUnit.objects.get(id=jr["id"])
        self.assertEqual(ou.reference_instances.count(), 1)

    def test_create_org_unit_with_not_linked_reference_instance(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "id": None,
                "name": "Test ou with no reference instance",
                "org_unit_type_id": self.jedi_council.pk,
                "reference_instances_ids": [self.instance_not_related_to_reference_form.id],
                "groups": [],
                "sub_source": "",
                "status": False,
                "aliases": ["my alias"],
                "validation_status": "NEW",
                "parent_id": "",
                "source_ref": "",
                "creation_source": "dashboard",
                "opening_date": "01-01-2024",
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        ou = m.OrgUnit.objects.get(id=jr["id"])
        self.assertEqual(ou.reference_instances.count(), 0)

    def test_create_org_unit_with_blank_code_valid_status(self):
        blank_code = ""
        existing_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=blank_code,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "New org unit",
                "org_unit_type_id": self.jedi_council.pk,
                "validation_status": m.OrgUnit.VALIDATION_VALID,
                "parent_id": "",
                "source_ref": "",
                "opening_date": "01-01-2024",
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        new_org_unit = m.OrgUnit.objects.get(id=jr["id"])

        self.assertEqual(new_org_unit.validation_status, existing_org_unit.validation_status)
        self.assertEqual(new_org_unit.code, existing_org_unit.code)
        self.assertEqual(new_org_unit.code, blank_code)
        self.assertEqual(m.OrgUnit.objects.count(), 7)  # 5 in setup + 1 existing + 1 new

    def test_create_org_unit_with_blank_code_other_status(self):
        blank_code = ""
        existing_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=blank_code,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "New org unit",
                "org_unit_type_id": self.jedi_council.pk,
                "validation_status": m.OrgUnit.VALIDATION_NEW,  # Change here - status does not create any conflict
                "parent_id": "",
                "source_ref": "",
                "opening_date": "01-01-2024",
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        new_org_unit = m.OrgUnit.objects.get(id=jr["id"])

        self.assertNotEqual(new_org_unit.validation_status, existing_org_unit.validation_status)
        self.assertEqual(new_org_unit.code, existing_org_unit.code)
        self.assertEqual(new_org_unit.code, blank_code)
        self.assertEqual(m.OrgUnit.objects.count(), 7)  # 5 in setup + 1 existing + 1 new

    def test_create_org_unit_with_new_code_valid_status(self):
        code = "code"
        new_code = "new code"

        existing_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=code,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "New org unit",
                "org_unit_type_id": self.jedi_council.pk,
                "validation_status": m.OrgUnit.VALIDATION_VALID,
                "parent_id": "",
                "source_ref": "",
                "opening_date": "01-01-2024",
                "code": new_code,  # Change here - code does not create any conflict
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        new_org_unit = m.OrgUnit.objects.get(id=jr["id"])

        self.assertEqual(new_org_unit.validation_status, existing_org_unit.validation_status)
        self.assertNotEqual(new_org_unit.code, existing_org_unit.code)
        self.assertEqual(new_org_unit.code, new_code)
        self.assertEqual(m.OrgUnit.objects.count(), 7)  # 5 in setup + 1 existing + 1 new

    def test_create_org_unit_with_new_code_other_status(self):
        old_code = "old code"
        new_code = "new code"

        existing_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=old_code,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "New org unit",
                "org_unit_type_id": self.jedi_council.pk,
                "validation_status": m.OrgUnit.VALIDATION_NEW,  # Change here - status does not create any conflict
                "parent_id": "",
                "source_ref": "",
                "opening_date": "01-01-2024",
                "code": new_code,  # Change here - code does not create any conflict
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        new_org_unit = m.OrgUnit.objects.get(id=jr["id"])

        self.assertNotEqual(new_org_unit.validation_status, existing_org_unit.validation_status)
        self.assertNotEqual(new_org_unit.code, existing_org_unit.code)
        self.assertEqual(new_org_unit.code, new_code)
        self.assertEqual(m.OrgUnit.objects.count(), 7)  # 5 in setup + 1 existing + 1 new

    def test_create_org_unit_with_existing_code_valid_status(self):
        existing_code = "*Gandalf vibing while listening to epic sax guy*"
        m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=existing_code,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "New org unit",
                "org_unit_type_id": self.jedi_council.pk,
                "validation_status": m.OrgUnit.VALIDATION_VALID,
                "parent_id": "",
                "source_ref": "",
                "opening_date": "01-01-2024",
                "code": existing_code,  # Change here - this will create a conflict
            },
        )
        json = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)[0]
        self.assertEqual(json["errorKey"], "code")
        self.assertEqual(
            json["errorMessage"],
            f"Another valid OrgUnit already exists with the code '{existing_code}' in this version",
        )
        self.assertEqual(m.OrgUnit.objects.count(), 6)  # 5 in setup + 1 existing (no new org unit created)

    def test_create_org_unit_with_existing_code_other_status(self):
        existing_code = "*Gandalf vibing while listening to epic sax guy*"
        existing_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=existing_code,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "New org unit",
                "org_unit_type_id": self.jedi_council.pk,
                "validation_status": m.OrgUnit.VALIDATION_NEW,  # Change here - status does not create any conflict
                "parent_id": "",
                "source_ref": "",
                "opening_date": "01-01-2024",
                "code": existing_code,
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        new_org_unit = m.OrgUnit.objects.get(id=jr["id"])

        self.assertNotEqual(new_org_unit.validation_status, existing_org_unit.validation_status)
        self.assertEqual(new_org_unit.code, existing_org_unit.code)
        self.assertEqual(new_org_unit.code, existing_code)
        self.assertEqual(m.OrgUnit.objects.count(), 7)  # 5 in setup + 1 existing + 1 new

    def test_create_org_unit_with_existing_code_from_another_version_valid_status(self):
        existing_code = "*Gandalf vibing while listening to epic sax guy*"
        other_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_2,  # version 2
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=existing_code,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.post(  # this will create in version 1 (default version)
            self.ORG_UNIT_CREATE_URL,
            format="json",
            data={
                "name": "New org unit",
                "org_unit_type_id": self.jedi_council.pk,
                "validation_status": m.OrgUnit.VALIDATION_VALID,
                "parent_id": "",
                "source_ref": "",
                "opening_date": "01-01-2024",
                "code": existing_code,  # Change here - this will create a conflict
            },
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        new_org_unit = m.OrgUnit.objects.get(id=jr["id"])

        self.assertEqual(new_org_unit.validation_status, other_org_unit.validation_status)
        self.assertEqual(new_org_unit.code, other_org_unit.code)
        self.assertEqual(new_org_unit.code, existing_code)
        self.assertNotEqual(new_org_unit.version_id, other_org_unit.version_id)
        self.assertEqual(m.OrgUnit.objects.count(), 7)  # 5 in setup + 1 other + 1 new

    def test_edit_org_unit_retrieve_put(self):
        """Retrieve an orgunit data and then resend back mostly unmodified and ensure that nothing burn

        Note that a lot of the field we send will end up being unused"""
        old_ou = self.jedi_council_corruscant
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/orgunits/{old_ou.id}/")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        group_ids = [g["id"] for g in data["groups"]]
        data["groups"] = group_ids
        response = self.client.patch(
            f"/api/orgunits/{old_ou.id}/",
            format="json",
            data=data,
        )

        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        self.assertEqual(response.data["reference_instances"], [])
        self.assertCreated({Modification: 1})
        ou = m.OrgUnit.objects.get(id=jr["id"])
        ou_groups = ou.groups.all().order_by("name")
        self.assertEqual(ou_groups.count(), 1)
        self.assertEqual(ou_groups.first().name, self.elite_group.name)
        self.assertEqual(ou_groups.first().source_version, self.sw_version_1)
        self.assertEqual(ou.id, old_ou.id)
        self.assertEqual(ou.name, old_ou.name)
        self.assertEqual(ou.parent, old_ou.parent)
        self.assertEqual(ou.created_at, old_ou.created_at)
        self.assertNotEqual(ou.updated_at, old_ou.updated_at)

    def set_up_edit_org_flag_reference_instance(self, user):
        org_unit = self.jedi_council_corruscant
        form = self.reference_form
        instance = self.instance_related_to_reference_form

        # Create a reference instance.
        m.OrgUnitReferenceInstance.objects.create(org_unit=org_unit, instance=instance, form=form)
        self.assertIn(instance, org_unit.reference_instances.all())

        # GET /api/orgunits/id.
        self.client.force_authenticate(user)
        response = self.client.get(f"/api/orgunits/{org_unit.id}/")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        # PATCH /api/orgunits/id.
        data.update(
            {
                "groups": [g["id"] for g in response.data["groups"]],
                "reference_instance_id": instance.id,
                "reference_instance_action": m.Instance.REFERENCE_UNFLAG_CODE,
            }
        )

        return org_unit, instance, data

    def test_edit_org_unit_unflag_reference_instance(self):
        org_unit, instance, data = self.set_up_edit_org_flag_reference_instance(self.yoda)
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertNotIn(instance, org_unit.reference_instances.all())
        self.assertEqual(response.data["reference_instances"], [])

    def test_edit_org_unit_reference_instance_read_permission(self):
        org_unit, _, data = self.set_up_edit_org_flag_reference_instance(self.user_read_permission)
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_edit_org_unit_flag_reference_instance(self):
        """Retrieve an orgunit data and modify the reference_instance_id"""
        old_ou = self.jedi_council_corruscant
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/orgunits/{old_ou.id}/")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        group_ids = [g["id"] for g in data["groups"]]
        data["groups"] = group_ids
        data["reference_instance_id"] = self.instance_related_to_reference_form.id
        data["reference_instance_action"] = m.Instance.REFERENCE_FLAG_CODE
        response = self.client.patch(
            f"/api/orgunits/{old_ou.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        self.assertCreated({Modification: 1})
        ou = m.OrgUnit.objects.get(id=jr["id"])
        self.assertEqual(ou.id, old_ou.id)
        self.assertIn(self.instance_related_to_reference_form, ou.reference_instances.all())
        self.assertEqual(len(response.data["reference_instances"]), 1)

    def test_edit_org_unit_flag_wrong_reference_instance(self):
        """Retrieve an orgunit data and modify the reference_instance_id with a no reference form"""
        old_ou = self.jedi_council_corruscant
        old_modification_date = old_ou.updated_at
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/orgunits/{old_ou.id}/")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        group_ids = [g["id"] for g in data["groups"]]
        data["groups"] = group_ids
        data["reference_instance_id"] = self.instance_not_related_to_reference_form.id
        data["reference_instance_action"] = m.Instance.REFERENCE_FLAG_CODE
        response = self.client.patch(
            f"/api/orgunits/{old_ou.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertTrue("reference_instances" in (error["errorKey"] for error in jr))
        old_ou.refresh_from_db()
        # check the orgunit has not beee modified
        self.assertEqual(old_modification_date, old_ou.updated_at)
        self.assertNotIn(
            self.instance_not_related_to_reference_form,
            old_ou.reference_instances.all(),
        )

    def test_org_unit_patch_requested_fields(self):
        """Test that partial update correctly modify only the requested fields"""
        self.client.force_authenticate(self.yoda)
        ou = self.jedi_council_corruscant

        old_code = ou.code
        old_source_ref = ou.source_ref
        old_version = ou.version
        old_org_unit_type = ou.org_unit_type
        old_created_at = ou.created_at
        previous_updated_at = ou.updated_at

        requested_fields = [
            "id",
            "name",
            "validation_status",
            "aliases",
            "latitude",
            "longitude",
            "org_unit_type_id",
            "updated_at",
        ]

        url = f"/api/orgunits/{ou.id}/?{urlencode({'fields': ','.join(requested_fields)}, True)}"

        payload = {
            "name": "Updated Jedi HQ",
            "validation_status": "VALID",
            "aliases": ["Old Temple", "New Base"],
            "latitude": 12.34,
            "longitude": 56.78,
            "altitude": 90.0,
        }

        response = self.client.patch(url, data=payload, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        data = response.json()
        ou.refresh_from_db()

        self.assertEqual(set(data.keys()), set(requested_fields))
        self.assertEqual(ou.name, "Updated Jedi HQ")
        self.assertEqual(ou.validation_status, "VALID")

        self.assertEqual(ou.code, old_code)
        self.assertEqual(ou.source_ref, old_source_ref)
        self.assertEqual(ou.version, old_version)
        self.assertEqual(ou.org_unit_type, old_org_unit_type)
        self.assertEqual(ou.created_at, old_created_at)

        self.assertGreater(ou.updated_at, previous_updated_at)

    def set_up_org_unit_partial_update(self):
        ou = m.OrgUnit(version=self.sw_version_1)
        ou.name = "test ou"
        ou.source_ref = "b"
        group_a = m.Group.objects.create(name="test group a")
        group_b = m.Group.objects.create(name="test group b")
        ou.geom = MultiPolygon(Polygon([(0, 0), (0, 1), (1, 1), (0, 0)]))
        ou.save()
        ou.groups.set([group_a, group_b])
        ou.save()
        old_modification_date = ou.updated_at
        data = {"source_ref": "new source ref", "opening_date": "01-01-2024"}

        return ou, group_a, group_b, old_modification_date, data

    def test_edit_org_unit_partial_update(self):
        """Test that partial updates correctly modify only the specified fields while preserving others"""

        # Setup initial org unit with some data
        org_unit, group_a, group_b, old_modification_date, initial_data = self.set_up_org_unit_partial_update()

        # Create a new group for testing group assignment
        new_group = m.Group.objects.create(name="New test group", source_version=self.sw_version_1)

        # Create test location data
        test_location = {"latitude": 4.4, "longitude": 5.5, "altitude": 100}

        # Create test geojson data
        geom = str(MultiPolygon(Polygon([(0, 0), (0, 1), (1, 1), (0, 0)])))

        # Prepare update data
        update_data = {
            "name": "Updated Name ",  # extra white space to test name trimming
            "source_ref": "NEW_REF_123",
            "validation_status": "VALID",
            "latitude": test_location["latitude"],
            "longitude": test_location["longitude"],
            "altitude": test_location["altitude"],
            "geom": geom,
            "aliases": ["alias1", "alias2"],
            "groups": [new_group.id],
            "opening_date": "01-01-2023",
            "closed_date": "31-12-2023",
        }

        self.client.force_authenticate(self.yoda)

        # Perform partial update
        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data=update_data, format="json")

        # Verify response
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Refresh org unit from database
        org_unit.refresh_from_db()

        # Verify basic field updates
        self.assertEqual(org_unit.name, "Updated Name")
        self.assertEqual(org_unit.source_ref, "NEW_REF_123")
        self.assertEqual(org_unit.validation_status, "VALID")

        # Verify location update
        self.assertIsNotNone(org_unit.location)
        self.assertEqual(org_unit.location.y, test_location["latitude"])
        self.assertEqual(org_unit.location.x, test_location["longitude"])
        self.assertEqual(org_unit.location.z, test_location["altitude"])

        # Verify geometry update.
        # `geom` and `simplified_geom` should have the same value here, because geom is too small to be simplified.
        expected_geom = "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))"
        self.assertEqual(org_unit.geom, expected_geom)
        self.assertEqual(org_unit.simplified_geom, expected_geom)

        # Verify aliases update
        self.assertEqual(set(org_unit.aliases), {"alias1", "alias2"})

        # Verify groups update
        self.assertEqual(list(org_unit.groups.all()), [new_group])

        # Verify dates update
        self.assertEqual(org_unit.opening_date.strftime("%d-%m-%Y"), "01-01-2023")
        self.assertEqual(org_unit.closed_date.strftime("%d-%m-%Y"), "31-12-2023")

        # Verify modification date was updated
        self.assertGreater(org_unit.updated_at, old_modification_date)

        # Test partial update with minimal data
        minimal_update = {"name": "Minimal Update"}

        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data=minimal_update, format="json")

        # Verify minimal update
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.name, "Minimal Update")
        # Verify other fields remain unchanged from previous update
        self.assertEqual(org_unit.source_ref, "NEW_REF_123")
        self.assertEqual(org_unit.validation_status, "VALID")

    def test_edit_org_unit_partial_update_with_another_organization_type_is_refused(self):
        other_organization_type = m.OrgUnitType.objects.create(
            name="Avengers", short_name="Av", organization=m.Account.objects.get(name="MCU").organization
        )
        self.client.force_authenticate(self.yoda)

        response = self.client.patch(
            f"/api/orgunits/{self.jedi_council_corruscant.id}/",
            data={"org_unit_type_id": other_organization_type.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.jedi_council_corruscant.refresh_from_db()
        self.assertEqual(self.jedi_council_corruscant.org_unit_type, self.jedi_council)

    def test_edit_org_unit_partial_update_with_own_organization_type(self):
        own_organization_type = m.OrgUnitType.objects.create(
            name="Sith", short_name="Si", organization=self.star_wars.organization
        )
        self.client.force_authenticate(self.yoda)

        response = self.client.patch(
            f"/api/orgunits/{self.jedi_council_corruscant.id}/",
            data={"org_unit_type_id": own_organization_type.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.jedi_council_corruscant.refresh_from_db()
        self.assertEqual(self.jedi_council_corruscant.org_unit_type, own_organization_type)

    def test_edit_org_unit_partial_update_simplified_geom(self):
        """A valid `simplified_geom` string is parsed and stored."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor

        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            data={"simplified_geom": "MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))"},
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.simplified_geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_edit_org_unit_partial_update_simplified_geom_rejects_non_geometry(self):
        """Ensure a non-geometry `simplified_geom` is rejected with a 400 and left unprocessed."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor
        org_unit.simplified_geom = GEOSGeometry("MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))", srid=4326)
        org_unit.save()

        # A JSON value that is not a geometry: the field must reject it rather than act on it.
        # `name` would be used as a file path if the value were processed, so the test also
        # checks that no such file is created.
        target = os.path.join(tempfile.gettempdir(), "test_simplified_geom_probe.tif")
        self.addCleanup(lambda: os.path.exists(target) and os.remove(target))
        payload = json.dumps(
            {"driver": "GTiff", "name": target, "width": 1, "height": 1, "srid": 4326, "bands": [{"data": [1]}]}
        )

        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            data={"simplified_geom": payload},
            format="json",
        )

        errors = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([error["errorKey"] for error in errors], ["simplified_geom"])
        self.assertFalse(os.path.exists(target))
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.simplified_geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_edit_org_unit_partial_update_simplified_geom_stores_polygon_as_multipolygon(self):
        """A Polygon is stored as the MultiPolygon the column takes."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor

        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/", data={"simplified_geom": "POLYGON ((0 0, 0 1, 1 1, 0 0))"}, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.simplified_geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_edit_org_unit_partial_update_simplified_geom_rejects_non_polygon_3d_other_srid_and_empty_json(self):
        """A non-polygon, 3D or other-SRID geometry, or an empty JSON value, is a 400 and leaves the stored shape alone."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor
        org_unit.simplified_geom = GEOSGeometry("MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))", srid=4326)
        org_unit.save()

        values = [
            "POINT (1 2)",
            {"type": "LineString", "coordinates": [[0, 0], [1, 1]]},
            "MULTIPOLYGON Z (((0 0 5, 0 1 5, 1 1 5, 0 0 5)))",
            "SRID=3857;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))",
            {},
            [],
            0,
        ]
        for value in values:
            with self.subTest(value=value):
                response = self.client.patch(
                    f"/api/orgunits/{org_unit.id}/", data={"simplified_geom": value}, format="json"
                )

                errors = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual([error["errorKey"] for error in errors], ["simplified_geom"])
                org_unit.refresh_from_db()
                self.assertEqual(org_unit.simplified_geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_edit_org_unit_partial_update_geom_rejects_point(self):
        """A Point `geom` is a 400 rather than a 500 when saving into the MultiPolygon column."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor
        geom_before = org_unit.geom

        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data={"geom": "POINT (1 2)"}, format="json")

        errors = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([error["errorKey"] for error in errors], ["geom"])
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.geom, geom_before)

    def test_edit_org_unit_partial_update_geom_accepts_polygon(self):
        """A Polygon `geom` is stored as a MultiPolygon, with its simplified geom."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor

        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/", data={"geom": "POLYGON ((0 0, 0 1, 1 1, 0 0))"}, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")
        self.assertEqual(org_unit.simplified_geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_edit_org_unit_partial_update_geo_json(self):
        user = self.yoda
        self.client.force_authenticate(user)

        org_unit = self.jedi_squad_endor
        org_unit.geom = None
        org_unit.simplified_geom = None
        org_unit.save()

        self.assertEqual(org_unit.geom, None)
        self.assertEqual(org_unit.simplified_geom, None)

        geo_json = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    # Note: those coordinates are too small to be simplified,
                    # so they will be used for both `geom` and `simplified_geom`.
                    "geometry": {"type": "MultiPolygon", "coordinates": [[[[1, 1], [1, 2], [2, 2], [2, 1], [1, 1]]]]},
                }
            ],
        }
        expected_geom = "SRID=4326;MULTIPOLYGON (((1 1, 1 2, 2 2, 2 1, 1 1)))"

        # You shouldn't be able to edit `geo_json` without `ALLOW_SHAPE_EDITION`.
        data = {"geo_json": geo_json}
        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data=data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.geom, None)
        self.assertEqual(org_unit.simplified_geom, None)

        allow_shape_edition_flag = m.AccountFeatureFlag.objects.get(code="ALLOW_SHAPE_EDITION")
        user.iaso_profile.account.feature_flags.add(allow_shape_edition_flag)

        # You should be able to edit `geo_json` with `ALLOW_SHAPE_EDITION`.
        data = {"geo_json": geo_json}
        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data=data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.geom, expected_geom)
        self.assertEqual(org_unit.simplified_geom, expected_geom)

        # Passing `geo_json = None` shouldn't delete the current shapes.
        data = {"geo_json": None}
        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data=data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.geom, expected_geom)
        self.assertEqual(org_unit.simplified_geom, expected_geom)

        # Passing invalid `geo_json` should return an error.
        data = {"geo_json": "Invalid"}
        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data=data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["errorKey"], "geo_json")
        self.assertEqual(response.data[0]["errorMessage"], "Can't parse geo_json")

    def test_edit_org_unit_partial_update_catchment(self):
        """A valid `catchment` feature collection is stored as a MultiPolygon."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor
        catchment = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "MultiPolygon", "coordinates": [[[[1, 1], [1, 2], [2, 2], [2, 1], [1, 1]]]]},
                }
            ],
        }

        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data={"catchment": catchment}, format="json")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        org_unit.refresh_from_db()
        self.assertEqual(org_unit.catchment, "SRID=4326;MULTIPOLYGON (((1 1, 1 2, 2 2, 2 1, 1 1)))")

    def test_edit_org_unit_partial_update_catchment_invalid(self):
        """A malformed `catchment` returns a 400 instead of raising a 500."""
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor

        # A ring that is not closed and has too few points cannot build a polygon.
        catchment = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": [[[[0, 0], [1, 1]]]]}}
            ],
        }

        response = self.client.patch(f"/api/orgunits/{org_unit.id}/", data={"catchment": catchment}, format="json")

        errors = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([error["errorKey"] for error in errors], ["catchment"])

    def test_edit_org_unit_partial_update_for_opening_and_closed_dates(self):
        """
        Test the various date formats used by API clients.
        """
        self.client.force_authenticate(self.yoda)

        ou = m.OrgUnit(version=self.sw_version_1)
        ou.name = "test ou"
        ou.source_ref = "b"
        ou.opening_date = None
        ou.closed_date = None
        ou.save()

        data = {"opening_date": "01-01-2024", "closed_date": "01-01-2025"}
        response = self.client.patch(f"/api/orgunits/{ou.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        ou.refresh_from_db()
        self.assertEqual(ou.opening_date, datetime.date(2024, 1, 1))
        self.assertEqual(ou.closed_date, datetime.date(2025, 1, 1))

        data = {"opening_date": "10/02/2024", "closed_date": "12/12/2025"}
        response = self.client.patch(f"/api/orgunits/{ou.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        ou.refresh_from_db()
        self.assertEqual(ou.opening_date, datetime.date(2024, 2, 10))
        self.assertEqual(ou.closed_date, datetime.date(2025, 12, 12))

        data = {"opening_date": "2024-06-22", "closed_date": "2025-10-30"}
        response = self.client.patch(f"/api/orgunits/{ou.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        ou.refresh_from_db()
        self.assertEqual(ou.opening_date, datetime.date(2024, 6, 22))
        self.assertEqual(ou.closed_date, datetime.date(2025, 10, 30))

        data = {"name": "yabadabadoo"}
        response = self.client.patch(f"/api/orgunits/{ou.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        ou.refresh_from_db()
        # expect dates not to be overwritten if not in the request body
        self.assertEqual(ou.opening_date, datetime.date(2024, 6, 22))
        self.assertEqual(ou.closed_date, datetime.date(2025, 10, 30))

        data = {"opening_date": None, "closed_date": ""}
        response = self.client.patch(f"/api/orgunits/{ou.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        ou.refresh_from_db()
        self.assertEqual(ou.opening_date, None)
        self.assertEqual(ou.closed_date, None)

    def test_edit_org_unit_partial_update_remove_geojson_geom_simplified_geom_should_be_consistent(
        self,
    ):
        """
        Check that if we remove the `geom`, both `simplified_geom` and `geom` are empty.
        """
        polygon = Polygon([(0, 0), (0, 1), (1, 1), (0, 0)])

        ou = m.OrgUnit(version=self.sw_version_1)
        ou.name = "test ou"
        ou.source_ref = "b"
        ou.geom = MultiPolygon(polygon)
        ou.simplified_geom = simplify_geom(MultiPolygon(polygon))
        ou.save()

        old_modification_date = ou.updated_at

        self.client.force_authenticate(self.yoda)

        data = {"geom": None}
        response = self.client.patch(
            f"/api/orgunits/{ou.id}/",
            format="json",
            data=data,
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        ou.refresh_from_db()
        self.assertGreater(ou.updated_at, old_modification_date)
        self.assertEqual(ou.name, "test ou")
        self.assertIsNone(ou.geom)
        self.assertIsNone(ou.simplified_geom)

    def test_edit_org_unit_partial_update_read_permission(self):
        """Check that we can only modify a part of the file with org units read only permission"""
        ou, _, _, _, data = self.set_up_org_unit_partial_update()
        self.client.force_authenticate(self.user_read_permission)
        response = self.client.patch(
            f"/api/orgunits/{ou.id}/",
            format="json",
            data=data,
        )
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_edit_org_unit_should_fail_with_restricted_editable_org_unit_types(self):
        """
        Check that we cannot edit an org unit if writing rights are limited
        by a set of org unit types that we are allowed to modify.
        """
        org_unit = m.OrgUnit.objects.create(
            name="Foo",
            org_unit_type=self.jedi_council,
            version=self.star_wars.default_version,
        )
        self.yoda.iaso_profile.editable_org_unit_types.set(
            # Only org units of this type are now writable.
            [self.jedi_squad]
        )
        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data={"name": "New name"},
        )
        json_response = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(json_response[0]["errorKey"], "org_unit_type_id")
        self.assertEqual(
            json_response[0]["errorMessage"],
            "You cannot create or edit an Org unit of this type",
        )
        self.yoda.iaso_profile.editable_org_unit_types.clear()

    def test_edit_org_unit_edit_bad_group_fail(self):
        """Check for a previous bug if an org unit is already member of a bad group
        it couldn't be  edited anymore from the interface
        """

        old_ou = m.OrgUnit.objects.create(
            name="hey",
            org_unit_type=self.jedi_squad,
            version=self.star_wars.default_version,
        )
        good_group = m.Group.objects.create(source_version=old_ou.version)
        # group on wrong version
        bad_group = m.Group.objects.create(name="bad")
        old_ou.groups.set([bad_group, good_group])
        old_modification_date = old_ou.updated_at

        self.old_counts = self.counts()

        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/orgunits/{old_ou.id}/")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        group_ids = [g["id"] for g in data["groups"]]
        data["groups"] = group_ids
        data["name"] = "new name"
        response = self.client.patch(
            f"/api/orgunits/{old_ou.id}/",
            format="json",
            data=data,
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertCreated({Modification: 1})
        ou = m.OrgUnit.objects.get(id=old_ou.id)

        # Verify group was not modified but the rest was modified
        ou_groups = ou.groups.all().order_by("name")
        self.assertEqual(ou_groups.count(), 2)
        self.assertEqual(ou_groups[0].name, "")
        self.assertEqual(ou_groups[0].source_version.data_source.name, "Evil Empire")
        self.assertEqual(ou_groups[0].source_version.number, 1)
        self.assertEqual(ou_groups[1].name, "bad")
        self.assertEqual(ou_groups[1].source_version, None)

        self.assertEqual(ou.id, old_ou.id)
        self.assertEqual(ou.name, "new name")
        self.assertEqual(ou.parent, old_ou.parent)
        self.assertEqual(ou.created_at, old_ou.created_at)

        self.assertNotEqual(ou.updated_at, old_modification_date)

    def create_belgium_pyramid(self) -> dict[str, m.OrgUnit]:
        """Belgium > Brussels > Ixelles > Flagey, Belgium > Flanders"""
        belgium = m.OrgUnit.objects.create(name="Belgium", org_unit_type=self.jedi_council, version=self.sw_version_1)
        pyramid = {"Belgium": belgium}
        for name, parent_name in [
            ("Brussels", "Belgium"),
            ("Flanders", "Belgium"),
            ("Ixelles", "Brussels"),
            ("Flagey", "Ixelles"),
        ]:
            pyramid[name] = m.OrgUnit.objects.create(
                name=name, org_unit_type=self.jedi_squad, version=self.sw_version_1, parent=pyramid[parent_name]
            )
        return pyramid

    def assertPaths(self, pyramid: dict[str, m.OrgUnit], expected_paths: dict[str, list[str]]):
        """Compare the paths of the pyramid's org units, as names, with `expected_paths`"""
        names = {str(org_unit.pk): name for name, org_unit in pyramid.items()}
        paths = m.OrgUnit.objects.filter(pk__in=[ou.pk for ou in pyramid.values()]).values_list("name", "path")
        self.assertEqual({name: [names[pk] for pk in path] for name, path in paths}, expected_paths)

    BELGIUM_PATHS = {
        "Belgium": ["Belgium"],
        "Brussels": ["Belgium", "Brussels"],
        "Flanders": ["Belgium", "Flanders"],
        "Ixelles": ["Belgium", "Brussels", "Ixelles"],
        "Flagey": ["Belgium", "Brussels", "Ixelles", "Flagey"],
    }

    def test_edit_org_unit_partial_update_parent_in_own_subtree_fail(self):
        """Moving an org unit under itself or one of its descendants is refused (it was a RecursionError, 500)"""
        pyramid = self.create_belgium_pyramid()
        brussels = pyramid["Brussels"]
        self.client.force_authenticate(self.yoda)

        for new_parent in ["Brussels", "Ixelles", "Flagey"]:
            with self.subTest(new_parent=new_parent):
                response = self.client.patch(
                    f"/api/orgunits/{brussels.id}/", format="json", data={"parent_id": pyramid[new_parent].id}
                )

                errors = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(
                    errors,
                    [
                        {
                            "errorKey": "parent_id",
                            "errorMessage": "An org unit cannot be moved under itself or one of its descendants",
                        }
                    ],
                )
                brussels.refresh_from_db()
                self.assertEqual(brussels.parent, pyramid["Belgium"])
                self.assertPaths(pyramid, self.BELGIUM_PATHS)
                self.assertFalse(Modification.objects.filter(object_id=brussels.id).exists())

    def test_edit_org_unit_partial_update_parent(self):
        """Moving an org unit under another branch updates its parent and the paths of its subtree"""
        pyramid = self.create_belgium_pyramid()
        ixelles = pyramid["Ixelles"]
        self.client.force_authenticate(self.yoda)

        response = self.client.patch(
            f"/api/orgunits/{ixelles.id}/", format="json", data={"parent_id": pyramid["Flanders"].id}
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        ixelles.refresh_from_db()
        self.assertEqual(ixelles.parent, pyramid["Flanders"])
        self.assertPaths(
            pyramid,
            {
                **self.BELGIUM_PATHS,
                "Ixelles": ["Belgium", "Flanders", "Ixelles"],
                "Flagey": ["Belgium", "Flanders", "Ixelles", "Flagey"],
            },
        )

    def test_edit_org_unit_partial_update_parent_not_accessible(self):
        """The new parent must be an org unit the user can access: of their account and in their restriction"""
        pyramid = self.create_belgium_pyramid()
        france_account = m.Account.objects.create(name="France")
        france_version = m.SourceVersion.objects.create(
            data_source=m.DataSource.objects.create(name="France pyramid"), number=1
        )
        france_account.default_version = france_version
        france_account.save()
        france = m.OrgUnit.objects.create(name="France", org_unit_type=self.jedi_council, version=france_version)
        brussels_user = self.create_user_with_profile(
            username="brussels_user",
            account=self.star_wars,
            permissions=[CORE_ORG_UNITS_PERMISSION],
            org_units=[pyramid["Brussels"]],
        )
        ixelles = pyramid["Ixelles"]

        for user, new_parent in [(self.yoda, france), (brussels_user, pyramid["Flanders"])]:
            with self.subTest(user=user.username, new_parent=new_parent.name):
                self.client.force_authenticate(user)

                response = self.client.patch(
                    f"/api/orgunits/{ixelles.id}/", format="json", data={"parent_id": new_parent.id}
                )

                self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
                ixelles.refresh_from_db()
                self.assertEqual(ixelles.parent, pyramid["Brussels"])
                self.assertPaths(pyramid, self.BELGIUM_PATHS)

    def test_edit_org_unit_partial_update_remove_parent(self):
        """Without a parent, the org unit becomes a root of the pyramid"""
        pyramid = self.create_belgium_pyramid()
        brussels = pyramid["Brussels"]
        self.client.force_authenticate(self.yoda)

        response = self.client.patch(f"/api/orgunits/{brussels.id}/", format="json", data={"parent_id": None})

        self.assertJSONResponse(response, status.HTTP_200_OK)
        brussels.refresh_from_db()
        self.assertIsNone(brussels.parent)
        self.assertPaths(
            pyramid,
            {
                **self.BELGIUM_PATHS,
                "Brussels": ["Brussels"],
                "Ixelles": ["Brussels", "Ixelles"],
                "Flagey": ["Brussels", "Ixelles", "Flagey"],
            },
        )

    def test_edit_org_unit_partial_update_restricted_user_remove_parent_fail(self):
        """A user restricted to a part of the pyramid cannot turn an org unit into a root"""
        pyramid = self.create_belgium_pyramid()
        ixelles = pyramid["Ixelles"]
        brussels_user = self.create_user_with_profile(
            username="brussels_user",
            account=self.star_wars,
            permissions=[CORE_ORG_UNITS_PERMISSION],
            org_units=[pyramid["Brussels"]],
        )
        self.client.force_authenticate(brussels_user)

        response = self.client.patch(f"/api/orgunits/{ixelles.id}/", format="json", data={"parent_id": None})

        errors = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            errors, [{"errorKey": "parent_id", "errorMessage": "You cannot create an Org Unit without a parent"}]
        )
        ixelles.refresh_from_db()
        self.assertEqual(ixelles.parent, pyramid["Brussels"])
        self.assertPaths(pyramid, self.BELGIUM_PATHS)

    def test_edit_org_unit_partial_update_restricted_user_root_unchanged_parent(self):
        """A restricted user can edit their root org unit: its parent, out of their reach, is sent back unchanged"""
        pyramid = self.create_belgium_pyramid()
        brussels = pyramid["Brussels"]
        brussels_user = self.create_user_with_profile(
            username="brussels_user",
            account=self.star_wars,
            permissions=[CORE_ORG_UNITS_PERMISSION],
            org_units=[brussels],
        )
        self.client.force_authenticate(brussels_user)

        response = self.client.patch(
            f"/api/orgunits/{brussels.id}/",
            format="json",
            data={"name": "Bruxelles", "parent_id": pyramid["Belgium"].id},
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        brussels.refresh_from_db()
        self.assertEqual(brussels.name, "Bruxelles")
        self.assertEqual(brussels.parent, pyramid["Belgium"])

    def test_edit_with_apply_directly_instance_gps_into_org_unit(self):
        """Retrieve an orgunit data and push instance_gps_to_org_unit"""
        org_unit = self.jedi_council_corruscant
        org_unit.latitude = 8.32842671
        org_unit.longitude = -11.681191
        org_unit.altitude = 3
        org_unit.save()
        org_unit.refresh_from_db()
        self.client.force_authenticate(self.yoda)
        form_latitude = 8.21958686
        form_longitude = -11.50405884
        form_altitude = 1
        data = {}
        data["altitude"] = form_altitude
        data["latitude"] = form_latitude
        data["longitude"] = form_longitude
        data["opening_date"] = "01-01-2024"

        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        ou = m.OrgUnit.objects.get(id=jr["id"])
        self.assertEqual(ou.as_dict()["latitude"], form_latitude)
        self.assertEqual(ou.as_dict()["longitude"], form_longitude)
        self.assertEqual(ou.as_dict()["altitude"], form_altitude)

    def test_partial_update_org_unit_with_blank_code_valid_status(self):
        blank_code = ""
        existing_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=blank_code,
        )

        org_unit = self.jedi_squad_endor
        org_unit.code = "old code"
        org_unit.save()

        new_name = "new name"
        data = {
            "code": blank_code,
            "name": new_name,
        }

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)

        org_unit.refresh_from_db()
        self.assertEqual(org_unit.code, blank_code)
        self.assertEqual(org_unit.name, new_name)
        self.assertEqual(existing_org_unit.code, org_unit.code)
        self.assertEqual(existing_org_unit.version_id, org_unit.version_id)

    def test_partial_update_org_unit_with_blank_code_other_status(self):
        blank_code = ""
        existing_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=blank_code,
        )

        org_unit = self.jedi_squad_endor
        org_unit.code = "old code"
        org_unit.save()

        new_name = "new name"
        data = {
            "code": blank_code,
            "name": new_name,
            "validation_status": m.OrgUnit.VALIDATION_NEW,
        }

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)

        org_unit.refresh_from_db()
        self.assertEqual(org_unit.code, blank_code)
        self.assertEqual(org_unit.name, new_name)
        self.assertEqual(org_unit.validation_status, m.OrgUnit.VALIDATION_NEW)
        self.assertEqual(existing_org_unit.code, org_unit.code)
        self.assertNotEqual(existing_org_unit.validation_status, org_unit.validation_status)
        self.assertEqual(existing_org_unit.version_id, org_unit.version_id)

    def test_partial_update_org_unit_with_new_code_valid_status(self):
        old_code = "old code"
        org_unit = self.jedi_squad_endor
        org_unit.code = old_code
        org_unit.save()

        new_name = "new name"
        new_code = "new code"
        data = {
            "code": new_code,
            "name": new_name,
            "validation_status": m.OrgUnit.VALIDATION_VALID,
        }

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)

        org_unit.refresh_from_db()
        self.assertEqual(org_unit.code, new_code)
        self.assertEqual(org_unit.name, new_name)
        self.assertEqual(org_unit.validation_status, m.OrgUnit.VALIDATION_VALID)

    def test_partial_update_org_unit_with_new_code_other_status(self):
        old_code = "old code"
        org_unit = self.jedi_squad_endor
        org_unit.code = old_code
        org_unit.save()

        new_name = "new name"
        new_code = "new code"
        data = {
            "code": new_code,
            "name": new_name,
            "validation_status": m.OrgUnit.VALIDATION_NEW,
        }

        self.jedi_council_corruscant.code = new_code
        self.jedi_council_corruscant.save()
        self.jedi_council_corruscant.refresh_from_db()

        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)

        org_unit.refresh_from_db()
        self.assertEqual(org_unit.code, new_code)
        self.assertEqual(org_unit.name, new_name)
        self.assertEqual(org_unit.validation_status, m.OrgUnit.VALIDATION_NEW)
        self.assertEqual(self.jedi_council_corruscant.code, org_unit.code)
        self.assertNotEqual(self.jedi_council_corruscant.validation_status, org_unit.validation_status)
        self.assertEqual(self.jedi_council_corruscant.version_id, org_unit.version_id)

    def test_partial_update_org_unit_with_existing_code_valid_status(self):
        new_name = "new name"
        new_code = "new code"
        data = {
            "code": new_code,
            "name": new_name,
        }

        self.jedi_council_corruscant.code = new_code
        self.jedi_council_corruscant.save()
        self.jedi_council_corruscant.refresh_from_db()

        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )

        json = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)[0]
        self.assertEqual(json["errorKey"], "code")
        self.assertEqual(
            json["errorMessage"], f"Another valid OrgUnit already exists with the code '{new_code}' in this version"
        )
        self.assertNotEqual(org_unit.name, new_name)
        self.assertNotEqual(org_unit.code, new_code)
        self.assertEqual(org_unit.validation_status, m.OrgUnit.VALIDATION_VALID)
        self.assertEqual(org_unit.validation_status, self.jedi_council_corruscant.validation_status)
        self.assertEqual(org_unit.version_id, self.jedi_council_corruscant.version_id)
        self.assertNotEqual(org_unit.code, self.jedi_council_corruscant.code)

    def test_partial_update_org_unit_with_existing_code_other_status(self):
        new_name = "new name"
        new_code = "new code"
        data = {
            "code": new_code,
            "name": new_name,
            "validation_status": m.OrgUnit.VALIDATION_NEW,
        }

        self.jedi_council_corruscant.code = new_code
        self.jedi_council_corruscant.save()
        self.jedi_council_corruscant.refresh_from_db()

        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )

        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)

        org_unit.refresh_from_db()
        self.assertEqual(org_unit.name, new_name)
        self.assertEqual(org_unit.code, new_code)
        self.assertEqual(org_unit.validation_status, m.OrgUnit.VALIDATION_NEW)
        self.assertNotEqual(org_unit.validation_status, self.jedi_council_corruscant.validation_status)
        self.assertEqual(org_unit.code, self.jedi_council_corruscant.code)
        self.assertEqual(org_unit.version_id, self.jedi_council_corruscant.version_id)

    def test_partial_update_org_unit_with_existing_code_from_other_version_valid_status(self):
        existing_code = "*Gandalf vibing while listening to epic sax guy*"
        other_org_unit = m.OrgUnit.objects.create(
            name="Existing org unit",
            org_unit_type=self.jedi_council,
            version=self.sw_version_2,  # version 2
            validation_status=m.OrgUnit.VALIDATION_VALID,
            code=existing_code,
        )

        new_name = "new name"
        data = {
            "code": existing_code,
            "name": new_name,
            "validation_status": m.OrgUnit.VALIDATION_VALID,
        }
        self.client.force_authenticate(self.yoda)
        org_unit = self.jedi_squad_endor
        response = self.client.patch(
            f"/api/orgunits/{org_unit.id}/",
            format="json",
            data=data,
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)

        org_unit.refresh_from_db()
        self.assertEqual(org_unit.name, new_name)
        self.assertEqual(org_unit.code, existing_code)
        self.assertEqual(org_unit.validation_status, m.OrgUnit.VALIDATION_VALID)
        self.assertEqual(org_unit.validation_status, other_org_unit.validation_status)
        self.assertEqual(org_unit.code, other_org_unit.code)
        self.assertNotEqual(org_unit.version_id, other_org_unit.version_id)

    def test_org_unit_search_only_direct_children_false(self):
        self.client.force_authenticate(self.yoda)

        jedi_squad_endor_2_children = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            parent=self.jedi_squad_endor_2,
            version=self.sw_version_2,
            name="Endor Jedi Squad 2 Children",
            geom=self.mock_multipolygon,
            simplified_geom=self.mock_multipolygon,
            catchment=self.mock_multipolygon,
            location=self.mock_point,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        jedi_squad_endor_2_children.save()

        response = self.client.get(
            f"/api/orgunits/?&orgUnitParentId={self.jedi_council_endor.pk}&limit=10&page=1&order=name&validation_status=all&onlyDirectChildren=false"
        )

        org_units = response.json()["orgunits"]

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 3)

        ids_in_response = [ou["id"] for ou in org_units]

        # list of all the indirect children of the jedi_council_endor OU
        ou_ids_list = [
            self.jedi_squad_endor.pk,
            self.jedi_squad_endor_2.pk,
            jedi_squad_endor_2_children.pk,
        ]

        self.assertEqual(sorted(ids_in_response), sorted(ou_ids_list))

    def test_org_unit_search_only_direct_children_true(self):
        self.client.force_authenticate(self.yoda)

        # this ou in the children of the children of the parent so it must not appear in the response.

        jedi_squad_endor_2_children = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            parent=self.jedi_squad_endor_2,
            version=self.sw_version_2,
            name="Endor Jedi Squad 2 Children",
            geom=self.mock_multipolygon,
            simplified_geom=self.mock_multipolygon,
            catchment=self.mock_multipolygon,
            location=self.mock_point,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        jedi_squad_endor_2_children.save()

        with self.assertNumQueries(5):
            response = self.client.get(
                f"/api/orgunits/?&parent_id={self.jedi_council_endor.pk}&limit=10&page=1&order=name&validation_status=all&onlyDirectChildren=true"
            )

        org_units = response.json()["orgunits"]

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 2)

        ids_in_response = [ou["id"] for ou in org_units]

        # list of all direct children of the jedi_council_endor OU
        ou_ids_list = [self.jedi_squad_endor.pk, self.jedi_squad_endor_2.pk]
        self.assertEqual(sorted(ids_in_response), sorted(ou_ids_list))

    def test_edit_org_unit_add_default_image(self):
        old_ou = self.jedi_council_corruscant
        self.client.force_authenticate(self.yoda)
        image = m.InstanceFile.objects.create(file="path/to/image.jpg")
        response = self.client.patch(
            f"/api/orgunits/{old_ou.id}/",
            format="json",
            data={"default_image_id": image.id},
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        ou = m.OrgUnit.objects.get(id=jr["id"])
        self.assertEqual(ou.default_image.id, image.id)

    def test_edit_org_unit_remove_default_image(self):
        old_ou = self.jedi_council_corruscant
        image = m.InstanceFile.objects.create(file="path/to/image.jpg")
        old_ou.default_image = image
        old_ou.save()
        self.client.force_authenticate(self.yoda)
        response = self.client.patch(
            f"/api/orgunits/{old_ou.id}/",
            format="json",
            data={"default_image_id": None},
        )
        jr = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertValidOrgUnitData(jr)
        ou = m.OrgUnit.objects.get(id=jr["id"])
        self.assertIsNone(ou.default_image)

    def test_update_org_unit_with_default_image(self):
        """
        Test that OrgUnits with a default image can be updated without 500 error - IA-4111
        """
        default_image = m.InstanceFile.objects.create(file="path/to/image.jpg", name="default_image")
        ou = m.OrgUnit(version=self.sw_version_1)
        ou.name = "test ou"
        ou.source_ref = "b"
        ou.opening_date = None
        ou.closed_date = None
        ou.default_image = default_image
        ou.save()

        data = {
            "opening_date": "01-01-2024",
            "closed_date": "01-01-2025",
            "default_image_id": default_image.id,
        }
        self.client.force_authenticate(self.yoda)
        response = self.client.patch(f"/api/orgunits/{ou.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)
        ou.refresh_from_db()

        # Just checking that the update was successful, we don't care which fields were updated
        self.assertEqual(ou.opening_date, datetime.date(2024, 1, 1))
        self.assertEqual(ou.closed_date, datetime.date(2025, 1, 1))

    def test_search_org_unit_based_on_group_and_type(self):
        self.client.force_authenticate(self.yoda)
        self.jedi_council_corruscant.groups.set([self.elite_group, self.unofficial_group, self.another_group])
        self.jedi_council_corruscant.save()

        response = self.client.get(
            f'/api/orgunits/?limit=20&order=id&page=1&searches=[{{"validation_status":"all","group":"{self.elite_group.pk},{self.unofficial_group.pk},{self.another_group.pk}","orgUnitTypeId":"{self.jedi_council.pk}"}}]'
        )
        org_units = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(org_units["count"], 1)
        self.assertEqual(org_units["page"], 1)
        first_org_unit = org_units["orgunits"][0]
        self.assertEqual(first_org_unit["id"], self.jedi_council_corruscant.pk)

    def search_org_unit_ids(self, search: dict) -> list:
        response = self.client.get(
            f"/api/orgunits/?{urlencode({'limit': 1000, 'page': 1, 'searches': json.dumps([search])})}"
        )
        org_units = self.assertJSONResponse(response, status.HTTP_200_OK)
        return [org_unit["id"] for org_unit in org_units["orgunits"]]

    # IA-5518: API clients send ids as JSON numbers in `searches`, which raised a 500 (int has no split)
    def test_search_org_unit_with_integer_parent_and_type(self):
        self.client.force_authenticate(self.yoda)

        org_unit_ids = self.search_org_unit_ids(
            {
                "validation_status": "VALID",
                "orgUnitParentId": self.jedi_council_endor.pk,
                "orgUnitTypeId": self.jedi_squad.pk,
            }
        )

        self.assertCountEqual(org_unit_ids, [self.jedi_squad_endor.pk, self.jedi_squad_endor_2.pk])

    def test_search_org_unit_with_integer_group(self):
        self.client.force_authenticate(self.yoda)

        org_unit_ids = self.search_org_unit_ids({"validation_status": "all", "group": self.elite_group.pk})

        self.assertCountEqual(org_unit_ids, [self.jedi_council_corruscant.pk])

    def test_search_org_unit_with_integer_parent_ids(self):
        self.client.force_authenticate(self.yoda)

        org_unit_ids = self.search_org_unit_ids(
            {"validation_status": "all", "orgUnitParentIds": self.jedi_council_endor.pk}
        )

        self.assertCountEqual(
            org_unit_ids, [self.jedi_council_endor.pk, self.jedi_squad_endor.pk, self.jedi_squad_endor_2.pk]
        )

    def test_search_org_unit_with_integer_excluded_parent_ids(self):
        self.client.force_authenticate(self.yoda)

        org_unit_ids = self.search_org_unit_ids(
            {"validation_status": "all", "excludedOrgUnitParentIds": self.jedi_council_endor.pk}
        )

        self.assertCountEqual(org_unit_ids, [self.jedi_council_corruscant.pk, self.jedi_council_brussels.pk])

    def test_search_org_unit_with_null_ids_ignores_filters(self):
        self.client.force_authenticate(self.yoda)
        unfiltered_ids = self.search_org_unit_ids({"validation_status": "all"})

        org_unit_ids = self.search_org_unit_ids(
            {
                "validation_status": "all",
                "group": None,
                "orgUnitTypeId": None,
                "orgUnitParentIds": None,
                "excludedOrgUnitParentIds": None,
            }
        )

        self.assertCountEqual(org_unit_ids, unfiltered_ids)
        # both types, grouped and ungrouped, parents and children: no filter was applied
        self.assertIn(self.jedi_council_corruscant.pk, org_unit_ids)
        self.assertIn(self.jedi_council_endor.pk, org_unit_ids)
        self.assertIn(self.jedi_squad_endor.pk, org_unit_ids)

    def test_descending_order_without_as_location(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/orgunits/?limit=20&order=-name&page=1")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_descending_order_with_as_location(self):
        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/orgunits/?limit=20&order=-name&page=1&asLocation=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_org_unit_excluded_parent_ids_filter(self):
        """Test that excludedOrgUnitParentIds parameter excludes org units in the hierarchy of specified parent IDs"""
        self.client.force_authenticate(self.yoda)

        # Create a simple, deterministic pyramid for testing
        # Structure: Country -> Region -> District -> Health Center
        country = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            name="Test Country",
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        region1 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test Region 1",
            parent=country,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        region2 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test Region 2",
            parent=country,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        district1 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test District 1",
            parent=region1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        district2 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test District 2",
            parent=region2,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        health_center = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test Health Center",
            parent=district1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        # Get all org units to establish baseline
        response = self.client.get("/api/orgunits/?limit=100")
        all_count = response.json()["count"]

        # Test excluding region1 - should exclude region1, district1, and health_center
        # (region1 + its descendants: district1 + health_center = 3 org units)
        response = self.client.get(f"/api/orgunits/?limit=100&excludedOrgUnitParentIds={region1.id}")
        filtered_count = response.json()["count"]
        filtered_org_units = response.json()["orgunits"]

        # Should exclude 3 org units: region1, district1, health_center
        self.assertEqual(filtered_count, all_count - 3)

        # Verify specific org units are excluded
        filtered_ids = {ou["id"] for ou in filtered_org_units}
        self.assertNotIn(region1.id, filtered_ids)
        self.assertNotIn(district1.id, filtered_ids)
        self.assertNotIn(health_center.id, filtered_ids)

        # Verify other org units are still present
        self.assertIn(country.id, filtered_ids)
        self.assertIn(region2.id, filtered_ids)
        self.assertIn(district2.id, filtered_ids)

    def test_org_unit_excluded_multiple_parent_ids_filter(self):
        """Test that excludedOrgUnitParentIds parameter works with multiple comma-separated parent IDs (hierarchy exclusion)"""
        self.client.force_authenticate(self.yoda)

        # Create a simple, deterministic pyramid for testing
        # Structure: Country -> Region -> District -> Health Center
        country = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_council,
            version=self.sw_version_1,
            name="Test Country 2",
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        region1 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test Region A",
            parent=country,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        region2 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test Region B",
            parent=country,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        district1 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test District A",
            parent=region1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        district2 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test District B",
            parent=region2,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        health_center1 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test Health Center A",
            parent=district1,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        health_center2 = m.OrgUnit.objects.create(
            org_unit_type=self.jedi_squad,
            version=self.sw_version_1,
            name="Test Health Center B",
            parent=district2,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )

        # Get all org units to establish baseline
        response = self.client.get("/api/orgunits/?limit=100")
        all_count = response.json()["count"]

        # Test excluding both region1 and region2 - should exclude both regions and all their descendants
        # region1 hierarchy: region1 + district1 + health_center1 = 3 org units
        # region2 hierarchy: region2 + district2 + health_center2 = 3 org units
        # Total excluded: 6 org units
        excluded_ids_param = f"{region1.id},{region2.id}"
        response = self.client.get(f"/api/orgunits/?limit=100&excludedOrgUnitParentIds={excluded_ids_param}")
        filtered_count = response.json()["count"]
        filtered_org_units = response.json()["orgunits"]

        # Should exclude 6 org units total
        self.assertEqual(filtered_count, all_count - 6)

        # Verify specific org units are excluded
        filtered_ids = {ou["id"] for ou in filtered_org_units}
        self.assertNotIn(region1.id, filtered_ids)
        self.assertNotIn(region2.id, filtered_ids)
        self.assertNotIn(district1.id, filtered_ids)
        self.assertNotIn(district2.id, filtered_ids)
        self.assertNotIn(health_center1.id, filtered_ids)
        self.assertNotIn(health_center2.id, filtered_ids)

        # Verify country is still present
        self.assertIn(country.id, filtered_ids)
