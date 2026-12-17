import json

from typing import NamedTuple, Optional

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Point, Polygon


class ParsedGeom(NamedTuple):
    geom: Optional[GEOSGeometry]
    is_valid: bool


def parse_geom(value) -> ParsedGeom:
    """Parse a shape value into the 2D MultiPolygon in SRID 4326 that org unit shape columns take.

    Accepts a WKT / HEX / WKB / GeoJSON string, or a GeoJSON ``dict``. Returns
    the parsed geometry and whether it is valid. ``None`` or ``""`` is valid
    and parses to ``None`` (no geometry).

    A Polygon is wrapped in a MultiPolygon. No SRID means 4326. Any other
    geometry type, a 3D geometry or another SRID is invalid.

    This is the single entry point for turning an external value into a
    geometry: assign ``geom`` to a geometry field only when ``is_valid``, and
    never assign the raw value, so the input is always validated first.
    """
    if value is None or value == "":
        return ParsedGeom(None, True)
    try:
        if isinstance(value, dict):
            value = json.dumps(value)
        geom = GEOSGeometry(value)
        if isinstance(geom, Polygon):
            geom = MultiPolygon(geom, srid=geom.srid)
        if not isinstance(geom, MultiPolygon):
            return ParsedGeom(None, False)
        if geom.srid is None:
            geom.srid = 4326
        if geom.srid != 4326 or geom.hasz:
            return ParsedGeom(None, False)
        return ParsedGeom(geom, True)
    except Exception:
        return ParsedGeom(None, False)


def convert_2d_point_to_3d(point: Point) -> Point:
    """Convert a 2D point to a 3D point

    Return the initial point if it's already 3D
    """
    if point.z is None:
        return Point(x=point.x, y=point.y, z=0, srid=point.srid)

    return point


def simplify_geom(geom: MultiPolygon) -> MultiPolygon:
    """
    Simplify a multipolygon geometry using `ST_Simplify`.

    `ST_Simplify` has a `tolerance` parameter which:
    - represents the tolerance level of the Ramer-Douglas-Peucker algorithm
    - seems to be expressed in degrees
    But who does really know how tolerance works and is able to use it in a predictable way?

    Here, we calculate the size of the bounding box and then a proportional tolerance.
    This has better results than a hardcoded tolerance of e.g. 0.002 (especially for large or small shapes).
    """
    (xmin, ymin, xmax, ymax) = geom.extent
    height = abs(xmin - xmax)
    width = abs(ymin - ymax)
    _max = max(height, width)
    tolerance = round(0.001 * _max, 10)
    simplified_geom = geom.simplify(tolerance=tolerance)

    if isinstance(simplified_geom, Polygon):
        simplified_geom = MultiPolygon(simplified_geom)

    return simplified_geom
