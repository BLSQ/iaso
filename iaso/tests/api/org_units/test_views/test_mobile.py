import logging

import time_machine

from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.cache import cache
from django.db import connection
from django.db.models import Q
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework import status

from iaso.api.org_units.pagination import SHAPE_RESULTS_MAX
from iaso.api.query_params import APP_ID, CURSOR, IDS, LIMIT, PAGE, encode_cursor
from iaso.models import (
    Account,
    DataSource,
    FeatureFlag,
    Form,
    FormVersion,
    Group,
    Instance,
    InstanceFile,
    MissionForm,
    MissionOrgUnitType,
    OrgUnit,
    OrgUnitReferenceInstance,
    OrgUnitType,
    Planning,
    Project,
    SourceVersion,
    Team,
)
from iaso.permissions.core_permissions import CORE_ORG_UNITS_PERMISSION, CORE_ORG_UNITS_READ_PERMISSION
from iaso.test import APITestCase


BASE_URL = "/api/mobile/orgunits/"
BOUNDINGXBOX_URL = "/api/mobile/orgunits/boundingbox/"
BASE_APP_ID = "dragon.ball.saiyans"


class MobileOrgUnitAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.account = account = Account.objects.create(name="Dragon Ball")
        cls.account2 = account2 = Account.objects.create(name="Saint Seiya")
        cls.project = project = Project.objects.create(
            name="Saiyans",
            app_id=BASE_APP_ID,
            account=account,
            needs_authentication=True,
        )
        cls.project2 = project2 = Project.objects.create(
            name="Nameks",
            app_id="dragon.ball.nameks",
            account=account,
            needs_authentication=False,
        )
        cls.project_other_account = Project.objects.create(
            name="project_other_account",
            app_id="project.other.account",
            account=account2,
            needs_authentication=False,
        )
        cls.user = user = cls.create_user_with_profile(
            username="user", account=account, permissions=[CORE_ORG_UNITS_PERMISSION]
        )
        cls.user2 = cls.create_user_with_profile(
            username="user2", account=account2, permissions=[CORE_ORG_UNITS_PERMISSION]
        )

        cls.team = Team.objects.create(project=cls.project, name="team1", manager=user)
        cls.team2 = Team.objects.create(project=cls.project2, name="team2", manager=cls.user2)

        cls.sw_source = sw_source = DataSource.objects.create(name="Vegeta Planet", organization=account.organization)
        sw_source.projects.add(project)
        cls.sw_version_1 = sw_version_1 = SourceVersion.objects.create(data_source=sw_source, number=1)
        cls.sw_version_2 = sw_version_2 = SourceVersion.objects.create(data_source=sw_source, number=2)
        sw_version = sw_version_2
        account.default_version = sw_version
        account.save()

        cls.group_1 = Group.objects.create(name="Old parent", source_version=sw_version_1)
        cls.group_2 = group_2 = Group.objects.create(name="Parent", source_version=sw_version_2)

        cls.warriors = warriors = OrgUnitType.objects.create(name="Warriors", organization=account.organization)
        warriors.projects.add(project)

        cls.super_saiyans = super_saiyans = OrgUnitType.objects.create(
            name="Super Saiyans", organization=account.organization
        )
        super_saiyans.projects.add(project)
        warriors.sub_unit_types.add(super_saiyans)

        cls.on_earth = on_earth = OrgUnitType.objects.create(name="Born on Earth", organization=account.organization)
        on_earth.projects.add(project)
        super_saiyans.sub_unit_types.add(on_earth)

        cls.nameks = nameks = OrgUnitType.objects.create(name="Nameks", organization=account.organization)
        nameks.projects.add(project2)

        cls.raditz = raditz = OrgUnit.objects.create(
            uuid="702dbae8-0f47-4065-ad0c-b2557f31cc96",
            org_unit_type=super_saiyans,
            version=sw_version,
            name="Raditz",
            validation_status=OrgUnit.VALIDATION_VALID,
        )

        cls.bardock = bardock = OrgUnit.objects.create(
            parent=None,
            org_unit_type=warriors,
            version=sw_version,
            name="Bardock",
            validation_status=OrgUnit.VALIDATION_VALID,
            simplified_geom=MultiPolygon(Polygon([(1, 2), (3, 4), (5, 6), (1, 2)])),
        )

        raditz.parent = bardock
        raditz.save()

        # bardock
        #  -goku
        #    - gohan
        #    - goten

        cls.goku = goku = OrgUnit.objects.create(
            parent=bardock,
            org_unit_type=super_saiyans,
            version=sw_version,
            name="Son Goku",
            validation_status=OrgUnit.VALIDATION_REJECTED,
        )

        cls.gohan = OrgUnit.objects.create(
            parent=goku,
            org_unit_type=on_earth,
            version=sw_version,
            name="Son Gohan",
            validation_status=OrgUnit.VALIDATION_VALID,
        )

        cls.goten = OrgUnit.objects.create(
            parent=goku,
            org_unit_type=on_earth,
            version=sw_version,
            name="Son Goten",
            validation_status=OrgUnit.VALIDATION_VALID,
            location=Point(-4, -5, 0),
        )

        group_2.org_units.set([bardock, goku])
        user.iaso_profile.org_units.set([raditz, goku])

        # creating missions

        # out

        cls.out = OrgUnitType.objects.create(name="out", organization=account.organization)
        cls.out_2 = OrgUnitType.objects.create(name="out2", organization=account.organization)
        cls.out_3 = OrgUnitType.objects.create(name="out2", organization=account.organization)

        cls.out.projects.add(cls.project)
        cls.out_2.projects.add(cls.project)

        # forms
        cls.form_1 = Form.objects.create(name="form_1")
        cls.form_2 = Form.objects.create(name="form_2")
        cls.form_3 = Form.objects.create(name="form_3")

        cls.form_1.projects.add(cls.project)
        cls.form_2.projects.add(cls.project)
        cls.form_3.projects.add(cls.project)

        # missions
        cls.mission_form_1 = MissionForm.objects.create(name="mission_form_1", account=cls.account)

        cls.mission_out_1 = MissionOrgUnitType.objects.create(
            name="mission_out_1", account=cls.account, org_unit_type=cls.out, min_cardinality=1, max_cardinality=3
        )
        cls.mission_soft_deleted = MissionOrgUnitType.objects.create(
            name="mission_out_soft_deleted",
            account=cls.account,
            org_unit_type=cls.out,
            min_cardinality=1,
            max_cardinality=3,
            deleted_at=timezone.now(),
        )
        cls.mission_out_2 = MissionOrgUnitType.objects.create(
            name="mission_out_2", account=cls.account2, org_unit_type=cls.out_2, min_cardinality=2, max_cardinality=4
        )

        # creating plannings
        cls.org_unit = OrgUnit.objects.create(name="ou")

        cls.planning = Planning.objects.create(
            name="Test Planning", project=cls.project, team=cls.team, org_unit=cls.org_unit
        )
        cls.soft_deleted_planning = Planning.objects.create(
            project=cls.project, team=cls.team, org_unit=cls.org_unit, deleted_at=timezone.now()
        )
        cls.other_account_planning = Planning.objects.create(
            name="Other planning", project=cls.project_other_account, team=cls.team2, org_unit=cls.org_unit
        )

    def setUp(self):
        super().setUp()
        logging.disable(logging.NOTSET)

    def tearDown(self):
        super().tearDown()
        logging.disable(logging.CRITICAL)

    def test_orgunits_list_without_auth_for_project_requiring_auth(self):
        """GET /mobile/orgunits/ without auth for project which requires it: 401"""

        response = self.client.get(BASE_URL, {APP_ID: self.project.app_id})
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_orgunits_list_with_wrong_auth_for_project_requiring_auth(self):
        """GET /mobile/orgunits/ with wrong auth for project which requires it: 401"""

        self.client.force_authenticate(user=self.user2)
        response = self.client.get(BASE_URL, {APP_ID: self.project.app_id})
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_orgunits_list_with_auth_for_project_requiring_auth(self):
        """GET /mobile/orgunits/ with auth for project which requires it: 200"""

        self.client.force_authenticate(user=self.user)
        response = self.client.get(BASE_URL, {APP_ID: self.project.app_id})
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_orgunits_list_includes_code(self):
        self.bardock.code = "BARDOCK-01"
        self.bardock.save()

        self.client.force_authenticate(self.user)
        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID})
        self.assertJSONResponse(response, status.HTTP_200_OK)
        org_units_by_id = self.index_by_id(response.json()["orgUnits"])
        self.assertEqual(org_units_by_id[self.bardock.id]["code"], "BARDOCK-01")
        self.assertEqual(org_units_by_id[self.raditz.id]["code"], "")

    def test_org_unit_with_shapes_limited(self):
        self.client.force_authenticate(self.user)

        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, "shapes": True, "limit": 25000, "page": 1})
        self.assertEqual(response.json()["limit"], SHAPE_RESULTS_MAX)

        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, "limit": 25000, "page": 1})

        self.assertEqual(response.json()["limit"], 25000)

    def test_orgunits_list_does_not_load_geometry_columns(self):
        """geo_json and coordinates are computed in SQL, so geometry columns must never be loaded into Python"""
        self.client.force_authenticate(self.user)
        for shapes in [None, "false", "true"]:
            params = {APP_ID: BASE_APP_ID} if shapes is None else {APP_ID: BASE_APP_ID, "shapes": shapes}
            with self.subTest(shapes=shapes), CaptureQueriesContext(connection) as context:
                response = self.client.get(BASE_URL, data=params)
                response_data = self.assertJSONResponse(response, status.HTTP_200_OK)

            bardock = self.index_by_id(response_data["orgUnits"])[self.bardock.id]
            self.assertEqual("geo_json" in bardock, shapes == "true", f"geo_json presence with shapes={shapes}")

            org_unit_queries = [q["sql"] for q in context.captured_queries if 'FROM "iaso_orgunit"' in q["sql"]]
            self.assertTrue(org_unit_queries, "no org unit query captured")
            for column in ["geom", "simplified_geom", "catchment", "location"]:
                for sql in org_unit_queries:
                    # Django loads geometries as `"table"."column"::bytea`; SQL functions on them are fine
                    self.assertNotIn(f'"iaso_orgunit"."{column}"::bytea', sql, f"{column} loaded with shapes={shapes}")

    def test_orgunits_list_coordinates_and_groups(self):
        self.goten.location = Point(4.35, 50.85, 13.5, srid=4326)  # Brussels
        self.goten.save()
        belgium = Group.objects.create(name="Belgium", source_version=self.sw_version_2)
        self.raditz.groups.set([belgium, self.group_2])

        self.client.force_authenticate(self.user)
        expected_ids = [self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id]
        request_variants = {
            "full list": {},
            "paginated": {LIMIT: 10, PAGE: 1},
            "with shapes": {"shapes": "true"},
            "by ids": {IDS: ",".join(str(ou_id) for ou_id in expected_ids)},
        }
        for variant, params in request_variants.items():
            with self.subTest(variant):
                cache.clear()
                response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, **params})
                org_units = self.index_by_id(self.assertJSONResponse(response, status.HTTP_200_OK)["orgUnits"])
                self.assertCountEqual(org_units.keys(), expected_ids)

                goten = org_units[self.goten.id]
                self.assertEqual((goten["latitude"], goten["longitude"], goten["altitude"]), (50.85, 4.35, 13.5))
                bardock = org_units[self.bardock.id]
                self.assertEqual((bardock["latitude"], bardock["longitude"], bardock["altitude"]), (None, None, None))
                self.assertEqual(org_units[self.raditz.id]["groups"], sorted([belgium.id, self.group_2.id]))
                self.assertEqual(org_units[self.gohan.id]["groups"], [])

    def test_org_unit_have_correct_parent_id_without_limit(self):
        self.client.force_authenticate(self.user)
        with self.assertNumQueries(13):
            # 1. SELECT "iaso_project" (permission / app lookup by app_id)
            # 2. SELECT "iaso_account"
            # 3. SELECT "iaso_orgunit" … profile roots (org_units M2M)
            # 4. SELECT "django_cache_table" (cache get)
            # 5. SELECT "iaso_project" LEFT JOIN "iaso_account" + "iaso_sourceversion"
            #    (Project.get_for_user_and_app_id — select_related avoids extra account/version queries)
            # 6. SELECT EXISTS "iaso_featureflag" (LIMIT_OU_DOWNLOAD_TO_ROOTS)
            # 7. SELECT "iaso_orgunit" … (main list + coordinates + group ids subquery, parent/org_unit_type joins for annotations)
            # 8. Retrieve valid project unit type IDs (M2M via valid_org_unit_type_ids cached_property)
            # 9. SELECT COUNT(*) FROM "django_cache_table"
            # 10. SAVEPOINT (atomic cache write)
            # 11. SELECT "django_cache_table" (cache key)
            # 12. INSERT "django_cache_table"
            # 13. RELEASE SAVEPOINT
            response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID})
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([self.raditz.id, self.goku.id], response_data["roots"])
        self.assertNotIn("count", response_data)
        self.assertNotIn("next", response_data)
        self.assertNotIn("previous", response_data)
        self.assert_parents_listed_before_children(response_data["orgUnits"])
        org_units = self.index_by_id(response_data["orgUnits"])
        self.assertCountEqual(org_units.keys(), [self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id])

        bardock = org_units[self.bardock.id]
        self.assertEqual(bardock["name"], "Bardock")
        self.assertEqual(bardock["parent_id"], None)
        self.assertEqual(bardock["groups"], [self.group_2.id])

        raditz = org_units[self.raditz.id]
        self.assertEqual(raditz["name"], "Raditz")
        self.assertEqual(raditz["parent_id"], self.bardock.id)
        self.assertEqual(raditz["groups"], [])

        gohan = org_units[self.gohan.id]
        self.assertEqual(gohan["name"], "Son Gohan")
        self.assertEqual(gohan["parent_id"], None)  # parent (Goku) is not valid
        self.assertEqual(gohan["groups"], [])

        goten = org_units[self.goten.id]
        self.assertEqual(goten["name"], "Son Goten")
        self.assertEqual(goten["parent_id"], None)  # parent (Goku) is not valid
        self.assertEqual(goten["groups"], [])

    def test_org_unit_have_correct_parent_id_when_everything_is_fine_without_limit(self):
        self.goku.validation_status = OrgUnit.VALIDATION_VALID
        self.goku.save()
        self.client.force_authenticate(self.user)
        with self.assertNumQueries(13):
            # 1. SELECT "iaso_project" (permission / app lookup by app_id)
            # 2. SELECT "iaso_account"
            # 3. SELECT "iaso_orgunit" … profile roots (org_units M2M)
            # 4. SELECT "django_cache_table" (cache get)
            # 5. SELECT "iaso_project" LEFT JOIN "iaso_account" + "iaso_sourceversion"
            #    (Project.get_for_user_and_app_id — select_related avoids extra account/version queries)
            # 6. SELECT EXISTS "iaso_featureflag" (LIMIT_OU_DOWNLOAD_TO_ROOTS)
            # 7. SELECT "iaso_orgunit" … (main list + coordinates + group ids subquery, parent + org unit type)
            # 8. Prefetch org unit types → projects (M2M)
            # 9. SELECT COUNT(*) FROM "django_cache_table"
            # 10. SAVEPOINT (atomic cache write)
            # 11. SELECT "django_cache_table" (cache key)
            # 12. INSERT "django_cache_table"
            # 13. RELEASE SAVEPOINT
            response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID})
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([self.raditz.id, self.goku.id], response_data["roots"])
        self.assertNotIn("count", response_data)
        self.assertNotIn("next", response_data)
        self.assertNotIn("previous", response_data)
        self.assert_parents_listed_before_children(response_data["orgUnits"])
        org_units = self.index_by_id(response_data["orgUnits"])
        self.assertCountEqual(
            org_units.keys(), [self.bardock.id, self.raditz.id, self.goku.id, self.gohan.id, self.goten.id]
        )

        bardock = org_units[self.bardock.id]
        self.assertEqual(bardock["name"], "Bardock")
        self.assertEqual(bardock["parent_id"], None)
        self.assertEqual(bardock["groups"], [self.group_2.id])

        raditz = org_units[self.raditz.id]
        self.assertEqual(raditz["name"], "Raditz")
        self.assertEqual(raditz["parent_id"], self.bardock.id)
        self.assertEqual(raditz["groups"], [])

        goku = org_units[self.goku.id]
        self.assertEqual(goku["name"], "Son Goku")
        self.assertEqual(goku["parent_id"], self.bardock.id)
        self.assertEqual(goku["groups"], [self.group_2.id])

        gohan = org_units[self.gohan.id]
        self.assertEqual(gohan["name"], "Son Gohan")
        self.assertEqual(gohan["parent_id"], self.goku.id)
        self.assertEqual(gohan["groups"], [])

        goten = org_units[self.goten.id]
        self.assertEqual(goten["name"], "Son Goten")
        self.assertEqual(goten["parent_id"], self.goku.id)
        self.assertEqual(goten["groups"], [])

    def test_org_unit_have_correct_parent_id_when_parent_wrong_type_without_limit(self):
        self.goku.validation_status = OrgUnit.VALIDATION_VALID
        self.goku.org_unit_type = self.nameks
        self.goku.save()
        self.client.force_authenticate(self.user)
        with self.assertNumQueries(13):
            # 1. SELECT "iaso_project" (permission / app lookup by app_id)
            # 2. SELECT "iaso_account"
            # 3. SELECT "iaso_orgunit" … profile roots (org_units M2M)
            # 4. SELECT "django_cache_table" (cache get)
            # 5. SELECT "iaso_project" LEFT JOIN "iaso_account" + "iaso_sourceversion"
            #    (Project.get_for_user_and_app_id — select_related avoids extra account/version queries)
            # 6. SELECT EXISTS "iaso_featureflag" (LIMIT_OU_DOWNLOAD_TO_ROOTS)
            # 7. SELECT "iaso_orgunit" … (main list + coordinates + group ids subquery, parent + org unit type)
            # 8. Prefetch org unit types → projects (M2M)
            # 9. SELECT COUNT(*) FROM "django_cache_table"
            # 10. SAVEPOINT (atomic cache write)
            # 11. SELECT "django_cache_table" (cache key)
            # 12. INSERT "django_cache_table"
            # 13. RELEASE SAVEPOINT
            response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID})
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([self.raditz.id, self.goku.id], response_data["roots"])
        self.assertNotIn("count", response_data)
        self.assertNotIn("next", response_data)
        self.assertNotIn("previous", response_data)
        self.assert_parents_listed_before_children(response_data["orgUnits"])
        org_units = self.index_by_id(response_data["orgUnits"])
        self.assertCountEqual(org_units.keys(), [self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id])

        bardock = org_units[self.bardock.id]
        self.assertEqual(bardock["name"], "Bardock")
        self.assertEqual(bardock["parent_id"], None)
        self.assertEqual(bardock["groups"], [self.group_2.id])

        raditz = org_units[self.raditz.id]
        self.assertEqual(raditz["name"], "Raditz")
        self.assertEqual(raditz["parent_id"], self.bardock.id)
        self.assertEqual(raditz["groups"], [])

        gohan = org_units[self.gohan.id]
        self.assertEqual(gohan["name"], "Son Gohan")
        self.assertEqual(gohan["parent_id"], None)  # parent (Goku) has the wrong org unit type
        self.assertEqual(gohan["groups"], [])

        goten = org_units[self.goten.id]
        self.assertEqual(goten["name"], "Son Goten")
        self.assertEqual(goten["parent_id"], None)  # parent (Goku) has the wrong org unit type
        self.assertEqual(goten["groups"], [])

    def test_org_unit_have_correct_parent_id_with_limit(self):
        self.client.force_authenticate(self.user)

        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, LIMIT: 1, PAGE: 1})
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assert_page(response_data, count=4, limit=1, page=1, pages=4, has_next=True, has_previous=False)
        self.assertEqual([self.raditz.id, self.goku.id], response_data["roots"])
        self.assertEqual(len(response_data["orgUnits"]), 1)

        # Bardock is the only root: its path is a prefix of all the other paths, so it's always first
        bardock = response_data["orgUnits"][0]
        self.assertEqual(bardock["id"], self.bardock.id)
        self.assertEqual(bardock["name"], "Bardock")
        self.assertEqual(bardock["parent_id"], None)

        # The order of the next org units depends on their IDs (see `assert_parents_listed_before_children`),
        # so fetch all the pages and check the result as a whole.
        all_org_units = list(response_data["orgUnits"])
        for page in range(2, 5):
            response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, LIMIT: 1, PAGE: page})
            response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
            self.assert_page(response_data, count=4, limit=1, page=page, pages=4, has_next=page < 4, has_previous=True)
            self.assertNotIn("roots", response_data)
            self.assertEqual(len(response_data["orgUnits"]), 1)
            all_org_units += response_data["orgUnits"]

        # no duplicates and no missing org units across pages
        self.assertCountEqual(
            [org_unit["id"] for org_unit in all_org_units],
            [self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id],
        )
        self.assert_parents_listed_before_children(all_org_units)
        org_units = self.index_by_id(all_org_units)
        self.assertEqual(org_units[self.raditz.id]["parent_id"], self.bardock.id)
        self.assertEqual(org_units[self.gohan.id]["parent_id"], None)  # parent (Goku) is not valid
        self.assertEqual(org_units[self.goten.id]["parent_id"], None)  # parent (Goku) is not valid
        for org_unit in all_org_units:
            self.assertNotIn("geojson", org_unit)

        # A different page size must return a consistent slice of the same ordering
        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, LIMIT: 2, PAGE: 2})
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assert_page(response_data, count=4, limit=2, page=2, pages=2, has_next=False, has_previous=True)
        self.assertNotIn("roots", response_data)
        self.assertEqual(
            [org_unit["id"] for org_unit in response_data["orgUnits"]],
            [org_unit["id"] for org_unit in all_org_units[2:4]],
        )

    def assert_page(self, json, count: int, limit: int, page: int, pages: int, has_next: bool, has_previous: bool):
        self.assertEqual(json["count"], count)
        self.assertEqual(json["limit"], limit)
        self.assertEqual(json["page"], page)
        self.assertEqual(json["pages"], pages)
        self.assertEqual(json["has_next"], has_next)
        self.assertEqual(json["has_previous"], has_previous)

    def index_by_id(self, org_units: list[dict]) -> dict[int, dict]:
        return {org_unit["id"]: org_unit for org_unit in org_units}

    def assert_parents_listed_before_children(self, org_units: list[dict], allow_missing_parent: bool = False):
        """
        The API orders org units by `path`, an ltree whose labels (org unit IDs) are compared as *text*
        (e.g. "100" < "99"). The relative order of siblings therefore depends on the IDs given by the DB sequence,
        which vary between test runs: tests must not rely on positions.
        The only guarantee is that a parent is always listed before its children.

        Org units whose `parent_id` is not in the list (e.g. `None` because the parent is invalid or has the wrong
        type) are ignored.
        """
        positions = {org_unit["id"]: index for index, org_unit in enumerate(org_units)}
        for org_unit in org_units:
            parent_id = org_unit["parent_id"]
            if parent_id in positions:
                self.assertLess(
                    positions[parent_id],
                    positions[org_unit["id"]],
                    f"Org unit {org_unit['id']} is listed before its parent {parent_id}",
                )
            elif parent_id and not allow_missing_parent:
                self.fail(
                    f"Org unit {org_unit['name']} ({org_unit['id']}) has parent_id {parent_id} which is not in the list of org units"
                )

    def get_all_pages(self, follow_cursor: bool, **params) -> tuple[list[dict], list[dict]]:
        """(org units, pages without their org units) of a sync following `has_next`, like the app.
        With `follow_cursor`, the next pages pass the `next_cursor` of the previous one, with `page` too."""
        org_units, pages = [], []
        cursor = None
        for page in range(1, 20):
            data = {APP_ID: BASE_APP_ID, PAGE: page, **params}
            if follow_cursor and cursor:
                data[CURSOR] = cursor
            response_data = self.assertJSONResponse(self.client.get(BASE_URL, data=data), status.HTTP_200_OK)
            org_units += response_data.pop("orgUnits")
            pages.append(response_data)
            if not response_data["has_next"]:
                return org_units, pages
            cursor = response_data["next_cursor"]
        raise AssertionError(f"still has_next after {page} pages: the same org units are listed again")

    def assert_cursor_pages_like_page_numbers(self, expected_ids: list[int]):
        """Following `next_cursor` returns the org units of the page number sync, in the same order,
        counted on page 1 only."""
        cache.clear()
        by_page_number, number_pages = self.get_all_pages(follow_cursor=False, **{LIMIT: 1})
        cache.clear()
        with CaptureQueriesContext(connection) as context:
            by_cursor, cursor_pages = self.get_all_pages(follow_cursor=True, **{LIMIT: 1})

        number_ids = [org_unit["id"] for org_unit in by_page_number]
        self.assertCountEqual(number_ids, expected_ids)
        self.assertEqual([org_unit["id"] for org_unit in by_cursor], number_ids, "cursor sync differs from page sync")
        self.assert_parents_listed_before_children(by_cursor, allow_missing_parent=True)

        page_count = len(expected_ids)
        self.assertEqual(len(cursor_pages), page_count)
        self.assert_page(
            cursor_pages[0], count=page_count, limit=1, page=1, pages=page_count, has_next=True, has_previous=False
        )
        for page, cursor_page in enumerate(cursor_pages[1:], start=2):
            is_last = page == page_count
            self.assert_page(
                cursor_page, count=None, limit=1, page=page, pages=None, has_next=not is_last, has_previous=True
            )
            self.assertEqual(cursor_page["next_cursor"] is None, is_last, f"next_cursor of page {page}")
        # the page number sync returns the same cursors, a client can switch to cursors at any page
        self.assertEqual([p["next_cursor"] for p in number_pages], [p["next_cursor"] for p in cursor_pages])

        counts = [
            query["sql"]
            for query in context.captured_queries
            if query["sql"].startswith('SELECT COUNT(*) AS "__count" FROM "iaso_orgunit"')
        ]
        self.assertEqual(len(counts), 1, f"only page 1 is counted: {counts}")

    def test_orgunits_list_cursor(self):
        self.client.force_authenticate(self.user)

        self.assert_cursor_pages_like_page_numbers([self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id])

    def test_orgunits_list_cursor_with_null_paths(self):
        """Postgres lists the org units without path last: the cursor must page through them too, by id"""
        common = {"version": self.sw_version_2, "validation_status": OrgUnit.VALIDATION_VALID}
        belgium = OrgUnit.objects.create(name="Belgium", org_unit_type=self.warriors, **common)
        france = OrgUnit.objects.create(name="France", org_unit_type=self.warriors, **common)
        OrgUnit.objects.filter(id__in=[belgium.id, france.id]).update(path=None)
        self.client.force_authenticate(self.user)

        self.assert_cursor_pages_like_page_numbers(
            [self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id, belgium.id, france.id]
        )

    def test_orgunits_list_cursor_never_ors_null_paths(self):
        """`path > P OR path IS NULL` makes Postgres read the index from the start on every page (the OFFSET cost the
        cursor removes): the null paths are a separate query, run once the others run out"""
        common = {"version": self.sw_version_2, "validation_status": OrgUnit.VALIDATION_VALID}
        belgium = OrgUnit.objects.create(name="Belgium", org_unit_type=self.warriors, **common)
        OrgUnit.objects.filter(id=belgium.id).update(path=None)
        self.client.force_authenticate(self.user)
        cache.clear()

        with CaptureQueriesContext(connection) as context:
            org_units, _ = self.get_all_pages(follow_cursor=True, **{LIMIT: 1})

        ids = [org_unit["id"] for org_unit in org_units]
        self.assertEqual(ids[-1], belgium.id, "the null path comes after all the others")
        self.assertCountEqual(ids, [self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id, belgium.id])
        null_path_queries = [query["sql"] for query in context if '"iaso_orgunit"."path" IS NULL' in query["sql"]]
        self.assertEqual(
            len(null_path_queries),
            2,
            "null paths read only once the others run out: the last page with a path (to know a next page exists), then belgium",
        )
        self.assertFalse([sql for sql in null_path_queries if " OR " in sql], "no `path > P OR path IS NULL`")

    def test_orgunits_list_cache_is_per_cursor(self):
        """Same `page`, different `cursor`: a client switching to cursors mid-sync must not get a cached page"""
        self.client.force_authenticate(self.user)
        cache.clear()
        org_units, pages = self.get_all_pages(follow_cursor=False, **{LIMIT: 1})

        response = self.client.get(
            BASE_URL, data={APP_ID: BASE_APP_ID, LIMIT: 1, PAGE: 2, CURSOR: pages[1]["next_cursor"]}
        )
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual([org_unit["id"] for org_unit in response_data["orgUnits"]], [org_units[2]["id"]])

    def test_orgunits_list_cursor_with_shapes_limited(self):
        self.client.force_authenticate(self.user)
        cursor = encode_cursor("orgunits", self.bardock.id)

        response = self.client.get(
            BASE_URL, data={APP_ID: BASE_APP_ID, "shapes": "true", LIMIT: 25000, PAGE: 2, CURSOR: cursor}
        )

        self.assertEqual(self.assertJSONResponse(response, status.HTTP_200_OK)["limit"], SHAPE_RESULTS_MAX)

    def test_orgunits_list_invalid_cursor(self):
        self.client.force_authenticate(self.user)
        invalid_cursors = {
            "not a cursor": ("abc!", "Invalid cursor 'abc!'."),
            "entities cursor": (
                encode_cursor("entities", self.bardock.id),
                "This cursor pages 'entities', not 'orgunits'.",
            ),
            "unknown org unit": (encode_cursor("orgunits", 0), "The org unit of this cursor no longer exists."),
        }
        for name, (cursor, message) in invalid_cursors.items():
            with self.subTest(name):
                response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, LIMIT: 1, PAGE: 2, CURSOR: cursor})

                self.assertEqual(self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST), {CURSOR: message})

    def test_org_unit_have_correct_parent_id_without_limit_with_shape(self):
        self.client.force_authenticate(self.user)

        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, "shapes": "true"}, format="json")
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([self.raditz.id, self.goku.id], response_data["roots"])
        self.assertNotIn("count", response_data)
        self.assertNotIn("next", response_data)
        self.assertNotIn("previous", response_data)
        self.assert_parents_listed_before_children(response_data["orgUnits"])
        org_units = self.index_by_id(response_data["orgUnits"])
        self.assertCountEqual(org_units.keys(), [self.bardock.id, self.raditz.id, self.gohan.id, self.goten.id])

        bardock = org_units[self.bardock.id]
        self.assertEqual(bardock["name"], "Bardock")
        self.assertEqual(bardock["parent_id"], None)
        self.assertEqual(
            bardock["geo_json"],
            {"type": "MultiPolygon", "coordinates": [[[[1, 2], [3, 4], [5, 6], [1, 2]]]]},
        )

        raditz = org_units[self.raditz.id]
        self.assertEqual(raditz["name"], "Raditz")
        self.assertEqual(raditz["parent_id"], self.bardock.id)
        self.assertEqual(raditz["geo_json"], None)

    def test_LIMIT_OU_DOWNLOAD_TO_ROOTS(self):
        self.user.iaso_profile.org_units.set([self.goku])
        self.goku.validation_status = OrgUnit.VALIDATION_VALID
        self.goku.save()
        self.client.force_authenticate(self.user)
        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID})
        j = self.assertJSONResponse(response, status.HTTP_200_OK)
        # set limit on user

        self.assertEqual([self.goku.id], j["roots"])
        self.assertNotIn("count", j)
        self.assertNotIn("next", j)
        self.assertNotIn("previous", j)
        self.assertEqual(len(j["orgUnits"]), 5)

        ff, _created = FeatureFlag.objects.get_or_create(
            code=FeatureFlag.LIMIT_OU_DOWNLOAD_TO_ROOTS
        )  # created via migrations
        self.project.feature_flags.add(ff)
        cache.clear()  # to fix cache don't clear when the feature flags are modified
        self.client.force_authenticate(self.user)
        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID})
        j = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([self.goku.id], j["roots"])
        self.assertNotIn("count", j)
        self.assertNotIn("next", j)
        self.assertNotIn("previous", j)
        self.assertEqual(len(j["orgUnits"]), 3)

    def test_boundingbox(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(BOUNDINGXBOX_URL, data={APP_ID: BASE_APP_ID})
        j = self.assertJSONResponse(response, status.HTTP_200_OK)

        bbox = j["results"][0]
        self.assertEqual(bbox, {"east": -5.024, "northern": 1.0, "south": -3.976, "west": 6.0})

    def test_boundingbox_with_user_limit(self):
        ff, _created = FeatureFlag.objects.get_or_create(
            code=FeatureFlag.LIMIT_OU_DOWNLOAD_TO_ROOTS
        )  # created via migrations
        self.project.feature_flags.add(ff)
        cache.clear()  # to fix cache don't clear when the feature flags are modified
        self.user.iaso_profile.org_units.set([self.goten])
        self.client.force_authenticate(self.user)
        response = self.client.get(BOUNDINGXBOX_URL, data={APP_ID: BASE_APP_ID})
        j = self.assertJSONResponse(response, status.HTTP_200_OK)
        # set limit on user
        bbox = j["results"][0]
        self.assertEqual(bbox, {"east": -5.024, "northern": -4.024, "south": -3.976, "west": -4.976})

    def create_belgium_and_burundi(self):
        common = {"version": self.sw_version_2, "validation_status": OrgUnit.VALIDATION_VALID}
        belgium = OrgUnit.objects.create(name="Belgium", org_unit_type=self.warriors, **common)
        brussels = OrgUnit.objects.create(name="Brussels", parent=belgium, org_unit_type=self.super_saiyans, **common)
        burundi = OrgUnit.objects.create(name="Burundi", org_unit_type=self.warriors, **common)
        return belgium, brussels, burundi

    def get_mobile_org_units(self, user):
        self.client.force_authenticate(user)
        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID})
        return self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_orgunits_list_excludes_other_source_versions(self):
        belgium_v1 = OrgUnit.objects.create(
            name="Belgium",
            org_unit_type=self.warriors,
            version=self.sw_version_1,
            validation_status=OrgUnit.VALIDATION_VALID,
        )
        cache.clear()

        org_units = self.get_mobile_org_units(self.user)["orgUnits"]
        self.assertNotIn(belgium_v1.id, [org_unit["id"] for org_unit in org_units])

        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, IDS: f"{self.goten.id},{belgium_v1.id}"})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_orgunits_list_cache_is_per_user_roots(self):
        belgium, brussels, burundi = self.create_belgium_and_burundi()
        feature_flag, _ = FeatureFlag.objects.get_or_create(code=FeatureFlag.LIMIT_OU_DOWNLOAD_TO_ROOTS)
        self.project.feature_flags.add(feature_flag)
        user_belgium = self.create_user_with_profile(
            username="belgium", account=self.account, permissions=[CORE_ORG_UNITS_PERMISSION], org_units=[belgium]
        )
        user_burundi = self.create_user_with_profile(
            username="burundi", account=self.account, permissions=[CORE_ORG_UNITS_PERMISSION], org_units=[burundi]
        )
        cache.clear()

        # Same app and page, no cache clear in between: each user must get their own pyramid.
        belgium_response = self.get_mobile_org_units(user_belgium)
        burundi_response = self.get_mobile_org_units(user_burundi)

        self.assertCountEqual([org_unit["id"] for org_unit in belgium_response["orgUnits"]], [belgium.id, brussels.id])
        self.assertEqual(belgium_response["roots"], [belgium.id])
        self.assertCountEqual([org_unit["id"] for org_unit in burundi_response["orgUnits"]], [burundi.id])
        self.assertEqual(burundi_response["roots"], [burundi.id])

    def test_orgunits_list_ignores_user_roots_without_feature_flag(self):
        belgium, brussels, burundi = self.create_belgium_and_burundi()
        user_belgium = self.create_user_with_profile(
            username="belgium", account=self.account, permissions=[CORE_ORG_UNITS_PERMISSION], org_units=[belgium]
        )
        cache.clear()

        response = self.get_mobile_org_units(user_belgium)

        ids = [org_unit["id"] for org_unit in response["orgUnits"]]
        for org_unit in [belgium, brussels, burundi, self.bardock, self.goten]:
            self.assertIn(org_unit.id, ids, org_unit.name)
        self.assertEqual(response["roots"], [belgium.id])

    def test_reference_instances_last_sync(self):
        old_form = Form.objects.create(name="Belgium census")
        new_form = Form.objects.create(name="Burundi census")
        old_instance = Instance.objects.create(form=old_form, org_unit=self.raditz, json={"key": "old"})
        new_instance = Instance.objects.create(form=new_form, org_unit=self.raditz, json={"key": "new"})
        Instance.objects.filter(pk=old_instance.pk).update(updated_at="2023-01-01T00:00:00Z")
        Instance.objects.filter(pk=new_instance.pk).update(updated_at="2023-06-01T00:00:00Z")
        for instance in [old_instance, new_instance]:
            OrgUnitReferenceInstance.objects.create(org_unit=self.raditz, instance=instance, form=instance.form)
        self.client.force_authenticate(self.user)

        response = self.client.get(
            f"{BASE_URL}{self.raditz.pk}/reference_instances/",
            data={APP_ID: BASE_APP_ID, "last_sync": "2023-03-01T00:00:00Z"},
        )

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([instance["id"] for instance in data["instances"]], [new_instance.id])

    def test_reference_instances_limit(self):
        """`limit` still sets the page size of the reference instances (10 by default), with the same response keys"""
        for name in ["Belgium form", "France form"]:
            form = Form.objects.create(name=name)
            instance = Instance.objects.create(
                form=form, org_unit=self.raditz, form_version=FormVersion.objects.create(form=form, version_id=1)
            )
            OrgUnitReferenceInstance.objects.create(org_unit=self.raditz, instance=instance, form=form)
        self.client.force_authenticate(self.user)

        response = self.client.get(
            f"{BASE_URL}{self.raditz.pk}/reference_instances/", data={APP_ID: BASE_APP_ID, LIMIT: 1, PAGE: 2}
        )

        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response_data.pop("instances")), 1)
        self.assertEqual(
            response_data,
            {"count": 2, "has_next": False, "has_previous": True, "page": 2, "pages": 2, "limit": 1},
        )

    @time_machine.travel("2023-10-26T09:00:00.000Z", tick=False)
    def test_reference_instances(self):
        # Instance 1.
        form1 = Form.objects.create(name="Form 1")
        form_version1 = FormVersion.objects.create(form=form1, version_id=1)
        instance1 = Instance.objects.create(
            form=form1, org_unit=self.raditz, json={"key": "foo"}, form_version=form_version1
        )
        # Instance 2.
        form2 = Form.objects.create(name="Form 2")
        form_version2 = FormVersion.objects.create(form=form2, version_id=5)
        instance2 = Instance.objects.create(
            form=form2, org_unit=self.raditz, json={"key": "bar"}, form_version=form_version2
        )
        instance_file1 = InstanceFile.objects.create(instance=instance2, file="test1.jpg")
        # Instance 3. Form is soft-deleted
        form3 = Form.objects.create(name="Form 3", deleted_at=timezone.now())
        form_version3 = FormVersion.objects.create(form=form3, version_id=9)
        instance3 = Instance.objects.create(
            form=form3, org_unit=self.raditz, json={"key": "foobar"}, form_version=form_version3
        )
        # Mark instances as reference instances.
        OrgUnitReferenceInstance.objects.create(org_unit=self.raditz, instance=instance1, form=form1)
        OrgUnitReferenceInstance.objects.create(org_unit=self.raditz, instance=instance2, form=form2)
        OrgUnitReferenceInstance.objects.create(org_unit=self.raditz, instance=instance3, form=form3)

        self.client.force_authenticate(self.user)

        params = {APP_ID: BASE_APP_ID}

        # Fetch OrgUnit by ID.
        response1 = self.client.get(f"{BASE_URL}{self.raditz.pk}/reference_instances/", data=params)
        response1_data = self.assertJSONResponse(response1, status.HTTP_200_OK)

        # Fetch OrgUnit by UUID.
        response2 = self.client.get(f"{BASE_URL}{self.raditz.uuid}/reference_instances/", data=params)
        response2_data = self.assertJSONResponse(response2, status.HTTP_200_OK)

        self.assertEqual(response1_data, response2_data)
        self.assertEqual(
            response1_data,
            {
                "count": 2,
                "instances": [
                    {
                        "id": instance1.pk,
                        "uuid": None,
                        "form_id": form1.id,
                        "form_version_id": form_version1.id,
                        "created_at": 1698310800.0,
                        "updated_at": 1698310800.0,
                        "json": {"key": "foo"},
                        "instance_files": [],
                    },
                    {
                        "id": instance2.pk,
                        "uuid": None,
                        "form_id": form2.id,
                        "form_version_id": form_version2.id,
                        "created_at": 1698310800.0,
                        "updated_at": 1698310800.0,
                        "json": {"key": "bar"},
                        "instance_files": [
                            {
                                "id": instance_file1.pk,
                                "instance_id": instance2.pk,
                                "file": "http://testserver/media/test1.jpg",
                                "created_at": 1698310800.0,
                                "file_type": "image/jpeg",
                                "name": None,
                                "submitted_at": 1698310800.0,
                                "org_unit": {
                                    "id": self.raditz.id,
                                    "name": self.raditz.name,
                                },
                                "form_name": form2.name,
                            },
                        ],
                    },
                ],
                "has_next": False,
                "has_previous": False,
                "page": 1,
                "pages": 1,
                "limit": 10,
            },
        )

        # Ensure soft deleted instances are not returned.

        instance2.deleted = True
        instance2.save()

        response = self.client.get(f"{BASE_URL}{self.raditz.pk}/reference_instances/", data=params)
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(
            response_data,
            {
                "count": 1,
                "instances": [
                    {
                        "id": instance1.pk,
                        "uuid": None,
                        "form_id": form1.id,
                        "form_version_id": form_version1.id,
                        "created_at": 1698310800.0,
                        "updated_at": 1698310800.0,
                        "json": {"key": "foo"},
                        "instance_files": [],
                    },
                ],
                "has_next": False,
                "has_previous": False,
                "page": 1,
                "pages": 1,
                "limit": 10,
            },
        )

    def test_post_to_retrieve_list(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(
            BASE_URL, data={APP_ID: BASE_APP_ID, IDS: f"{self.goku.id},{self.gohan.id},{self.goten.id}"}
        )
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assert_parents_listed_before_children(
            response_data["orgUnits"],
            allow_missing_parent=True,  # we don't ask for Goku's parent (Bardock) so we allow missing parent in this case
        )
        org_units = self.index_by_id(response_data["orgUnits"])
        self.assertCountEqual(org_units.keys(), [self.goku.id, self.gohan.id, self.goten.id])
        self.assertEqual(org_units[self.goku.id]["validation_status"], OrgUnit.VALIDATION_REJECTED)
        self.assertEqual(org_units[self.gohan.id]["validation_status"], OrgUnit.VALIDATION_VALID)
        self.assertEqual(org_units[self.goten.id]["validation_status"], OrgUnit.VALIDATION_VALID)

    def test_post_to_retrieve_list_with_wrong_id(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(BASE_URL, data={APP_ID: BASE_APP_ID, IDS: f"{self.goku.id},-1,{self.goten.id}"})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_put_patch_delete_are_not_allowed(self):
        reader = self.create_user_with_profile(
            username="reader", account=self.account, permissions=[CORE_ORG_UNITS_READ_PERMISSION]
        )
        for user in [self.user, reader]:
            self.client.force_authenticate(user)
            url = f"{BASE_URL}{self.goten.id}/?{APP_ID}={BASE_APP_ID}"
            for method in ["put", "patch", "delete"]:
                with self.subTest(user=user.username, method=method):
                    response = getattr(self.client, method)(url, data={"name": "Renamed"}, format="json")
                    self.assertJSONResponse(response, status.HTTP_405_METHOD_NOT_ALLOWED)
            response = self.client.get(url)
            self.assertJSONResponse(response, status.HTTP_200_OK)

        self.goten.refresh_from_db()
        self.assertEqual(self.goten.name, "Son Goten")

    def test_create_org_unit_not_authenticated_project_requires_authentication(self):
        count_before = OrgUnit.objects.count()
        response = self.client.post(
            f"{BASE_URL}?{APP_ID}={self.project.app_id}",
            data=[
                {
                    "id": "123",
                    "name": "My OrgUnit",
                    "time": 0,
                    "created_at": 1698310800.0,
                    "updated_at": 1698310800.0,
                }
            ],
        )
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(OrgUnit.objects.count(), count_before)
        self.assertFalse(OrgUnit.objects.filter(name="My OrgUnit").exists())

    def test_create_org_unit_authenticated_project_requires_authentication(self):
        count_before = OrgUnit.objects.count()
        self.client.force_authenticate(self.user)
        response = self.client.post(
            f"{BASE_URL}?{APP_ID}={self.project.app_id}",
            data=[
                {
                    "id": "123",
                    "name": "My OrgUnit",
                    "time": 0,
                    "created_at": 1698310800.0,
                    "updated_at": 1698310800.0,
                }
            ],
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(OrgUnit.objects.count(), count_before + 1)
        self.assertTrue(OrgUnit.objects.filter(name="My OrgUnit").exists())

    def test_create_org_unit_not_authenticated_project_doesnt_require_authentication(self):
        count_before = OrgUnit.objects.count()
        response = self.client.post(
            f"{BASE_URL}?{APP_ID}={self.project2.app_id}",
            data=[
                {
                    "id": "123",
                    "name": "My OrgUnit",
                    "time": 0,
                    "created_at": 1698310800.0,
                    "updated_at": 1698310800.0,
                }
            ],
        )
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(OrgUnit.objects.count(), count_before + 1)
        self.assertTrue(OrgUnit.objects.filter(name="My OrgUnit").exists())

    def test_safe_api_import(self):
        self.client.force_authenticate(self.user)
        uuid = "61e1dbfe-a0fc-4075-bfa2-5f3201c918f3"
        name = "Hopital Sous Fifre"
        unit_body = [
            {
                "id": uuid,
                "latitude": 0,
                "created_at": 1565194077699,
                "updated_at": 1565194077800,
                "longitude": 0,
                "accuracy": 0,
                "altitude": 0,
                "time": 0,
                "name": name,
            }
        ]
        # No app id - An APIImport record with has_problem set to True should be created
        response = self.client.post("/api/mobile/orgunits/", data=unit_body, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertAPIImport(
            "orgUnit",
            request_body=unit_body,
            has_problems=True,
            exception_contains_string="Could not find project for user",
            exception_contains_code="404",
        )

        # Wrong app id - An APIImport record with has_problem set to True should be created
        response = self.client.post("/api/mobile/orgunits/?app_id=1234", data=unit_body, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertAPIImport(
            "orgUnit",
            request_body=unit_body,
            has_problems=True,
            exception_contains_string="Could not find project for user",
            exception_contains_code="404",
        )

    def test_create_org_unit_from_different_level_from_mobile(self):
        self.client.force_authenticate(self.user)

        ou_type = OrgUnitType.objects.create(name="Test_type", organization=self.account.organization)
        org_unit_parent = OrgUnit.objects.create(name="A_new_OU")
        count_of_orgunits = OrgUnit.objects.all().count()

        data = [
            {
                "id": "26668d58-7604-40bb-b783-71c2a2b3e6d1",
                "name": "A",
                "time": 1675099612000,
                "accuracy": 1.5,
                "altitude": 115.0,
                "latitude": 50.82521833333333,
                "longitude": 4.353595,
                "parent_id": "dd9360d0-3a2f-434d-a48f-298b3068b3a6",
                "created_at": 1675099611.938,
                "updated_at": 1675099611.938,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "5738b6b9-88f7-49ee-a211-632030f68f46",
                "name": "Bluesquare ",
                "time": 1674833629688,
                "accuracy": 15.67,
                "altitude": 127.80000305175781,
                "latitude": 50.8369448,
                "longitude": 4.3999539,
                "parent_id": str(org_unit_parent.pk),
                "created_at": 1674833640.146,
                "updated_at": 1674833640.146,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "76097602-92ed-45dd-a15a-a81c3fa44461",
                "name": "Saint+Luc",
                "time": 1675099739000,
                "accuracy": 2.2,
                "altitude": 113.6,
                "latitude": 50.825905,
                "longitude": 4.351918333333333,
                "parent_id": "dd9360d0-3a2f-434d-a48f-298b3068b3a6",
                "created_at": 1675099740.112,
                "updated_at": 1675099740.112,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "8818ed97-f238-4a9c-be90-19621af7edd5",
                "name": "Martin's place",
                "time": 1675099856000,
                "accuracy": 2.1,
                "altitude": 111.6,
                "latitude": 50.826703333333334,
                "longitude": 4.350505,
                "parent_id": "dd9360d0-3a2f-434d-a48f-298b3068b3a6",
                "created_at": 1675099855.568,
                "updated_at": 1675099855.568,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "8c646641-499d-4d65-aafb-5c98ef997e45",
                "name": "Delicelte",
                "time": 1675079431779,
                "accuracy": 11.483,
                "altitude": 110.5999984741211,
                "latitude": 50.8376697,
                "longitude": 4.3963584,
                "parent_id": str(org_unit_parent.pk),
                "created_at": 1675079445.755,
                "updated_at": 1675079445.755,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "98524cec-fc7d-4fcf-8353-b000786e765f",
                "name": "Crayon",
                "time": 1675099637000,
                "accuracy": 2.6,
                "altitude": 115.5,
                "latitude": 50.82513166666666,
                "longitude": 4.353408333333333,
                "parent_id": "dd9360d0-3a2f-434d-a48f-298b3068b3a6",
                "created_at": 1675099637.062,
                "updated_at": 1675099637.062,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "b579bba1-622c-4001-90bb-62f85a4ffbd1",
                "name": "mevan",
                "time": 1675079921000,
                "accuracy": 2.1,
                "altitude": 115.30000000000001,
                "latitude": 50.8376,
                "longitude": 4.396518333333333,
                "parent_id": str(org_unit_parent.pk),
                "created_at": 1675079920.602,
                "updated_at": 1675079920.602,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "b779e108-8f2a-48af-aa9e-7f1642cfe5bc",
                "name": "Pizza Mniam Mniam",
                "time": 1675079730000,
                "accuracy": 1.5,
                "altitude": 115.5,
                "latitude": 50.837444999999995,
                "longitude": 4.396443333333334,
                "parent_id": str(org_unit_parent.pk),
                "created_at": 1675079729.65,
                "updated_at": 1675079729.65,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "dd9360d0-3a2f-434d-a48f-298b3068b3a6",
                "name": "Some_New_STUF",
                "time": 1675099587000,
                "accuracy": 1.9,
                "altitude": 113.3,
                "latitude": 50.82527666666667,
                "longitude": 4.35383,
                "parent_id": str(org_unit_parent.pk),
                "created_at": 1675099586.754,
                "updated_at": 1675099586.755,
                "org_unit_type_id": ou_type.pk,
            },
        ]

        response = self.client.post(
            f"/api/mobile/orgunits/?app_id={BASE_APP_ID}",
            data=data,
            format="json",
        )
        new_count = OrgUnit.objects.all().count()

        result = self.assertJSONResponse(response, status.HTTP_200_OK)
        # ensure results are ordered by creation date ascending and that extra white spaces are trimmed
        self.assertIn(result[0]["name"], "Bluesquare")
        self.assertEqual(new_count, count_of_orgunits + 9)
        saved_org_unit = OrgUnit.objects.get(uuid="5738b6b9-88f7-49ee-a211-632030f68f46")
        self.assertEqual(saved_org_unit.name, "Bluesquare")
        self.assertEqual(saved_org_unit.source_created_at.timestamp(), 1674833640)

    def test_create_org_unit_mobile_already_exists(self):
        self.client.force_authenticate(self.user)

        ou_type = OrgUnitType.objects.create(name="Test_type", organization=self.account.organization)
        org_unit_parent = OrgUnit.objects.create(name="A_new_OU")
        starting_count = OrgUnit.objects.all().count()
        url = f"/api/mobile/orgunits/?app_id={BASE_APP_ID}"

        data = [
            {
                "id": "26668d58-7604-40bb-b783-71c2a2b3e6d1",
                "name": "A",
                "time": 1675099612000,
                "accuracy": 1.5,
                "altitude": 115.0,
                "latitude": 50.82521833333333,
                "longitude": 4.353595,
                "parent_id": None,
                "created_at": 1665099611.938,
                "updated_at": 1665099611.938,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "5738b6b9-88f7-49ee-a211-632030f68f46",
                "name": "Bluesquare ",
                "time": 1674833629688,
                "accuracy": 15.67,
                "altitude": 127.80000305175781,
                "latitude": 50.8369448,
                "longitude": 4.3999539,
                "parent_id": str(org_unit_parent.pk),
                "created_at": 1674833640.146,
                "updated_at": 1674833640.146,
                "org_unit_type_id": ou_type.pk,
            },
            {
                "id": "76097602-92ed-45dd-a15a-a81c3fa44461",
                "name": "Saint+Luc",
                "time": 1675099739000,
                "accuracy": 2.2,
                "altitude": 113.6,
                "latitude": 50.825905,
                "longitude": 4.351918333333333,
                "parent_id": None,
                "created_at": 1685099740.112,
                "updated_at": 1685099740.112,
                "org_unit_type_id": ou_type.pk,
            },
        ]

        data_single_unit = [data[1]]

        # post a single org unit
        response = self.client.post(url, data=data_single_unit, format="json")
        result = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertAPIImport("orgUnit", request_body=data_single_unit, has_problems=False)
        new_count = OrgUnit.objects.all().count()
        self.assertEqual(new_count, starting_count + 1)
        self.assertEqual(len(result), 1)

        # post the same org unit a second time
        response = self.client.post(url, data=data_single_unit, format="json")
        result = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertAPIImport("orgUnit", request_body=data_single_unit, has_problems=False)
        new_count = OrgUnit.objects.all().count()
        self.assertEqual(new_count, starting_count + 1)
        self.assertEqual(len(result), 0)

        # now do it again with all the data
        response = self.client.post(url, data=data, format="json")
        new_count = OrgUnit.objects.all().count()
        result = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertAPIImport("orgUnit", request_body=data, has_problems=False)
        self.assertEqual(new_count, starting_count + 3)
        # only the newly created org units will be returned in the api response
        self.assertEqual(len(result), 2)

    def test_create_with_mission_and_planning_id_raise_an_error_if_not_belonging_to_user(self):
        self.client.force_authenticate(self.user)

        with self.subTest("planning"):
            data = [
                {
                    "id": "123",
                    "name": "My OrgUnit",
                    "time": 0,
                    "created_at": 1698310800.0,
                    "updated_at": 1698310800.0,
                    "planning_id": self.other_account_planning.id,
                }
            ]
            response = self.client.post(
                f"{BASE_URL}?{APP_ID}={self.project.app_id}",
                data=data,
            )
            self.assertJSONResponse(response, status.HTTP_200_OK)
            self.assertAPIImport(
                "orgUnit", request_body=data, has_problems=True, exception_contains_string="planning_id"
            )

        with self.subTest("mission"):
            data = [
                {
                    "id": "123",
                    "name": "My OrgUnit",
                    "time": 0,
                    "created_at": 1698310800.0,
                    "updated_at": 1698310800.0,
                    "mission_id": self.mission_out_2.id,
                }
            ]
            response = self.client.post(
                f"{BASE_URL}?{APP_ID}={self.project.app_id}",
                data=data,
            )
            self.assertJSONResponse(response, status.HTTP_200_OK)
            self.assertAPIImport(
                "orgUnit", request_body=data, has_problems=True, exception_contains_string="mission_id"
            )

        # todo: kind of odd that the api returns a 200 but nothing is created ...
        self.assertFalse(
            OrgUnit.objects.filter(
                Q(planning_id=self.other_account_planning.id) | Q(mission_id=self.mission_out_2.id)
            ).exists()
        )

    def test_create_with_mission_and_planning_allows_soft_deleted(self):
        self.assertIsNotNone(self.soft_deleted_planning.deleted_at)
        self.assertIsNotNone(self.mission_soft_deleted.deleted_at)

        self.client.force_authenticate(self.user)
        data = [
            {
                "id": "123",
                "name": "My OrgUnit",
                "time": 0,
                "created_at": 1698310800.0,
                "updated_at": 1698310800.0,
                "mission_id": self.mission_soft_deleted.id,
                "planning_id": self.soft_deleted_planning.id,
            }
        ]
        response = self.client.post(
            f"{BASE_URL}?{APP_ID}={self.project.app_id}",
            data=data,
        )
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(len(res_data), 1)
        ou = OrgUnit.objects.get(pk=res_data[0]["id"])
        self.assertEqual(ou.mission.id, self.mission_soft_deleted.id)
        self.assertEqual(ou.planning.id, self.soft_deleted_planning.id)

    def test_create_with_mission_and_planning_id_happy_path(self):
        self.client.force_authenticate(self.user)
        data = [
            {
                "id": "123",
                "name": "My OrgUnit",
                "time": 0,
                "created_at": 1698310800.0,
                "updated_at": 1698310800.0,
                "mission_id": self.mission_out_1.id,
                "planning_id": self.planning.id,
            }
        ]
        response = self.client.post(
            f"{BASE_URL}?{APP_ID}={self.project.app_id}",
            data=data,
        )
        res_data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(len(res_data), 1)
        ou = OrgUnit.objects.get(pk=res_data[0]["id"])
        self.assertEqual(ou.mission.id, self.mission_out_1.id)
        self.assertEqual(ou.planning.id, self.planning.id)

    def test_create_with_wrong_mission_type_assert_log(self):
        self.client.force_authenticate(self.user)
        data = [
            {
                "id": "123",
                "name": "My OrgUnit",
                "time": 0,
                "created_at": 1698310800.0,
                "updated_at": 1698310800.0,
                "mission_id": self.mission_form_1.id,
            }
        ]
        with self.assertLogs(logger="iaso.api.org_units.serializers.misc", level="WARNING") as log:
            response = self.client.post(
                f"{BASE_URL}?{APP_ID}={self.project.app_id}",
                data=data,
            )

        log_record = log.records[-1]
        self.assertEqual(log_record.message, "Unexpected mission type")
        self.assertEqual(log_record.mission_id, self.mission_form_1.id)
        self.assertEqual(log_record.mission_type, self.mission_form_1.MISSION_TYPE)
        self.assertEqual(log_record.org_unit_uuid, "123")
        self.assertEqual(vars(log_record)["from"], "org_unit_creation")
        self.assertEqual(log_record.model, "OrgUnit")
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertTrue(OrgUnit.objects.filter(mission_id=self.mission_form_1.id).exists())
