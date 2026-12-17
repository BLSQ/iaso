from django.contrib.gis.geos import GEOSGeometry
from django.test import SimpleTestCase, TestCase

from iaso.utils.gis import parse_geom, simplify_geom


class ParseGeomTestCase(SimpleTestCase):
    def test_parses_a_wkt_string(self):
        parsed = parse_geom("MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))")
        self.assertTrue(parsed.is_valid)
        self.assertEqual(parsed.geom, GEOSGeometry("MULTIPOLYGON (((0 0, 0 1, 1 1, 0 0)))"))

    def test_parses_a_geojson_dict(self):
        parsed = parse_geom({"type": "Point", "coordinates": [1, 2]})
        self.assertTrue(parsed.is_valid)
        self.assertEqual(parsed.geom.wkt, "POINT (1 2)")

    def test_empty_value_is_valid_and_parses_to_none(self):
        for value in ("", None):
            parsed = parse_geom(value)
            self.assertTrue(parsed.is_valid)
            self.assertIsNone(parsed.geom)

    def test_rejects_a_non_geometry_string(self):
        parsed = parse_geom("this is not a geometry")
        self.assertFalse(parsed.is_valid)
        self.assertIsNone(parsed.geom)

    def test_rejects_a_non_geometry_dict(self):
        parsed = parse_geom({"driver": "GTiff", "name": "/tmp/whatever.tif"})
        self.assertFalse(parsed.is_valid)
        self.assertIsNone(parsed.geom)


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
