from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.test import SimpleTestCase, TestCase

from iaso.utils.gis import parse_geom, simplify_geom


class ParseGeomTestCase(SimpleTestCase):
    def test_parses_a_wkt_string(self):
        parsed = parse_geom("MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")
        self.assertTrue(parsed.is_valid)
        self.assertEqual(parsed.geom, GEOSGeometry("MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))", srid=4326))

    def test_parses_a_geojson_dict(self):
        parsed = parse_geom({"type": "MultiPolygon", "coordinates": [[[[0, 0], [0, 1], [1, 1], [0, 0]]]]})
        self.assertTrue(parsed.is_valid)
        self.assertEqual(parsed.geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_empty_value_is_valid_and_parses_to_none(self):
        for value in ("", None):
            parsed = parse_geom(value)
            self.assertTrue(parsed.is_valid)
            self.assertIsNone(parsed.geom)

    def test_rejects_other_empty_or_falsy_values(self):
        for value in ({}, [], 0, False):
            with self.subTest(value=value):
                self.assertEqual(parse_geom(value), (None, False))

    def test_wraps_a_polygon_in_a_multipolygon(self):
        parsed = parse_geom("POLYGON ((0 0, 0 1, 1 1, 0 0))")
        self.assertTrue(parsed.is_valid)
        self.assertIsInstance(parsed.geom, MultiPolygon)
        self.assertEqual(parsed.geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_rejects_non_polygon_geometries(self):
        for value in (
            "POINT (1 2)",
            "LINESTRING (0 0, 1 1)",
            "GEOMETRYCOLLECTION (POLYGON ((0 0, 0 1, 1 1, 0 0)))",
            {"type": "Point", "coordinates": [1, 2]},
        ):
            with self.subTest(value=value):
                self.assertEqual(parse_geom(value), (None, False))

    def test_defaults_to_srid_4326(self):
        self.assertEqual(parse_geom("MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))").geom.srid, 4326)

    def test_rejects_a_3d_geometry(self):
        for value in (
            "MULTIPOLYGON Z (((0 0 5, 0 1 5, 1 1 5, 0 0 5)))",
            {"type": "Polygon", "coordinates": [[[0, 0, 5], [0, 1, 5], [1, 1, 5], [0, 0, 5]]]},
        ):
            with self.subTest(value=value):
                self.assertEqual(parse_geom(value), (None, False))

    def test_keeps_an_explicit_srid_4326(self):
        parsed = parse_geom("SRID=4326;POLYGON ((0 0, 0 1, 1 1, 0 0))")
        self.assertEqual(parsed.geom, "SRID=4326;MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")

    def test_rejects_another_srid(self):
        for value in (
            "SRID=3857;POLYGON ((0 0, 0 1, 1 1, 0 0))",
            {
                "type": "Polygon",
                "crs": {"type": "name", "properties": {"name": "EPSG:3857"}},
                "coordinates": [[[0, 0], [0, 1], [1, 1], [0, 0]]],
            },
        ):
            with self.subTest(value=value):
                self.assertEqual(parse_geom(value), (None, False))


class SimplifyGeomTestCase(TestCase):
    def test_simplify_geom_cameroon(self):
        with open("iaso/tests/fixtures/geometry/cameroon_multipolygon.txt") as multipolygon_file:
            geom = GEOSGeometry(multipolygon_file.read(), srid=4326)
        simplified_geom = simplify_geom(geom)
        self.assertEqual(geom.num_coords, 38547)
        self.assertEqual(simplified_geom.num_coords, 678)

    def test_simplify_as_essomba_geometry(self):
        with open("iaso/tests/fixtures/geometry/as_essomba_multipolygon.txt") as multipolygon_file:
            geom = GEOSGeometry(multipolygon_file.read(), srid=4326)
        simplified_geom = simplify_geom(geom)
        self.assertEqual(geom.num_coords, 91)
        self.assertTrue(simplified_geom.num_coords >= 90)  # nearly number of coords.
        self.assertTrue(simplified_geom.num_coords <= 91)  # nearly number of coords.
