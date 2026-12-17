import sqlite3
import tempfile

from pathlib import Path
from typing import Optional

import fiona

from django.contrib.gis.geos import Point
from django.db import connection
from django.test.utils import CaptureQueriesContext

from hat.audit.models import Modification, serialize_instance
from iaso.gpkg.export_gpkg import CREATE_GROUPS_TABLE_QUERY, INSERT_TABLE_IN_GPKG_CONTENT
from iaso.gpkg.import_gpkg import import_gpkg_file2
from iaso.models import Account, DataSource, Group, OrgUnit, OrgUnitType, Project, SourceVersion
from iaso.test import TestCase


def point(x: float, y: float) -> dict:
    return {"type": "Point", "coordinates": (x, y)}


def square(x: float, y: float) -> dict:
    return {"type": "MultiPolygon", "coordinates": [[[(x, y), (x, y + 1), (x + 1, y + 1), (x + 1, y), (x, y)]]]}


def serialized(instances: list[dict]) -> list[dict]:
    """A serialized audit value with its many-to-many id lists sorted: their order is not meaningful"""
    return [
        {**instance, "fields": {k: sorted(v) if isinstance(v, list) else v for k, v in instance["fields"].items()}}
        for instance in instances
    ]


def ref_of_group(group: Group) -> str:
    return group.source_ref or f"iaso:{group.id}"


def write_gpkg(path: str, layers: dict[str, list[dict]], groups: Optional[list[tuple[str, str]]] = None) -> str:
    """Write a GeoPackage like the export does: one layer per org unit type, plus the `groups` table.

    Each row is a dict of the columns (ref, name, parent_ref, group_refs, code, opening_date, closed_date)
    and an optional `geometry`. A column is in the layer only if one of its rows has it.
    """
    Path(path).unlink(missing_ok=True)
    for layer_name, rows in layers.items():
        columns = sorted({column for row in rows for column in row if column != "geometry"})
        schema = {"geometry": "Unknown", "properties": {column: "str" for column in columns}}
        with fiona.open(path, "w", driver="GPKG", layer=layer_name, schema=schema, crs="EPSG:4326") as layer:
            for row in rows:
                properties = {column: row.get(column) for column in columns}
                layer.write(fiona.Feature.from_dict(geometry=row.get("geometry"), properties=properties))
    with sqlite3.connect(path) as conn:
        conn.execute(CREATE_GROUPS_TABLE_QUERY)
        conn.executemany("INSERT INTO groups(ref, name) values (?,?)", groups or [])
        conn.execute(INSERT_TABLE_IN_GPKG_CONTENT)
    return path


class GPKGIncrementalImport(TestCase):
    """Import a gpkg into a source version that already has org units: they are matched by source_ref,
    or by iaso:<id> (iaso#<id> in old exports) when they have no source_ref."""

    maxDiff = None

    @classmethod
    def setUpTestData(cls):
        cls.account = Account.objects.create(name="Belgium account")
        cls.project = Project.objects.create(name="Belgium project", account=cls.account, app_id="belgium")
        cls.source = DataSource.objects.create(name="Belgium source", organization=cls.account.organization)
        cls.source.projects.add(cls.project)
        cls.version = SourceVersion.objects.create(number=1, data_source=cls.source)
        cls.account.default_version = cls.version
        cls.account.save()

        cls.country_type = OrgUnitType.objects.create(name="Country", depth=1, organization=cls.account.organization)
        cls.region_type = OrgUnitType.objects.create(name="Region", depth=2, organization=cls.account.organization)
        cls.province_type = OrgUnitType.objects.create(name="Province", depth=3, organization=cls.account.organization)
        cls.facility_type = OrgUnitType.objects.create(name="Facility", depth=4, organization=cls.account.organization)
        for org_unit_type in [cls.country_type, cls.region_type, cls.province_type, cls.facility_type]:
            org_unit_type.projects.add(cls.project)

        def create(name, source_ref, parent, org_unit_type, **kwargs):
            return OrgUnit.objects.create(
                name=name,
                source_ref=source_ref,
                parent=parent,
                org_unit_type=org_unit_type,
                version=cls.version,
                validation_status=OrgUnit.VALIDATION_VALID,
                **kwargs,
            )

        cls.belgium = create("Belgium", "BE", None, cls.country_type)
        cls.flanders = create("Flanders", "BE-VLG", cls.belgium, cls.region_type)
        cls.wallonia = create("Wallonia", None, cls.belgium, cls.region_type)  # no source_ref: iaso:<id>
        cls.brussels = create("Brussels", "BE-BRU", cls.belgium, cls.region_type)  # never in the gpkg
        cls.antwerp = create(
            "Antwerp",
            "BE-VAN",
            cls.flanders,
            cls.province_type,
            code="VAN",
            location=Point(4.4, 51.2, 0),
            opening_date="2020-01-01",
            closed_date="2030-12-31",
        )
        cls.hospital = create("Antwerp hospital", "BE-VAN-HOSP", cls.antwerp, cls.facility_type)  # never in the gpkg

        cls.hospitals = Group.objects.create(name="Hospitals", source_ref="grp-hospitals", source_version=cls.version)
        cls.no_ref_group = Group.objects.create(name="Group without ref", source_version=cls.version)
        cls.antwerp.groups.set([cls.hospitals])
        cls.brussels.groups.set([cls.hospitals])

        # another account, same source_ref or no source_ref (iaso:<id>): never touched nor referenced
        france_account = Account.objects.create(name="France account")
        france_project = Project.objects.create(name="France project", account=france_account, app_id="france")
        france_source = DataSource.objects.create(name="France source", organization=france_account.organization)
        france_source.projects.add(france_project)
        france_version = SourceVersion.objects.create(number=1, data_source=france_source)
        cls.other_version_antwerp = OrgUnit.objects.create(
            name="Antwerp elsewhere", source_ref="BE-VAN", version=france_version
        )
        cls.paris = OrgUnit.objects.create(name="Paris", version=france_version)
        cls.france_group = Group.objects.create(name="France group", source_version=france_version)

    def setUp(self):
        super().setUp()
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        self.gpkg_path = str(Path(tmp_dir.name) / "import.gpkg")

    def import_gpkg(self, layers: dict[str, list[dict]], groups: Optional[list[tuple[str, str]]] = None) -> int:
        write_gpkg(self.gpkg_path, layers, groups)
        return import_gpkg_file2(
            self.gpkg_path,
            source=self.source,
            version_number=1,
            validation_status=OrgUnit.VALIDATION_NEW,
            user=None,
            description="",
            task=None,
            account=self.account,
        )

    def pyramid_state(self) -> dict[str, dict]:
        """The org units of the version by name, with the path as names, for one readable diff on failure"""
        org_units = (
            OrgUnit.objects.filter(version=self.version)
            .select_related("parent", "org_unit_type")
            .prefetch_related("groups")
        )
        names_by_id = {org_unit.id: org_unit.name for org_unit in org_units}
        return {
            org_unit.name: {
                "source_ref": org_unit.source_ref,
                "type": org_unit.org_unit_type.name if org_unit.org_unit_type else None,
                "parent": org_unit.parent.name if org_unit.parent else None,
                "path": " / ".join(names_by_id[int(i)] for i in org_unit.path) if org_unit.path is not None else None,
                "groups": sorted(group.name for group in org_unit.groups.all()),
                "validation_status": org_unit.validation_status,
                "code": org_unit.code,
                "opening_date": str(org_unit.opening_date) if org_unit.opening_date else None,
                "closed_date": str(org_unit.closed_date) if org_unit.closed_date else None,
                "location": (org_unit.location.x, org_unit.location.y, org_unit.location.z)
                if org_unit.location
                else None,
                "geom": org_unit.geom.coords if org_unit.geom else None,
                "simplified_geom": org_unit.simplified_geom is not None,
            }
            for org_unit in org_units
        }

    @staticmethod
    def new_org_unit(**fields) -> dict:
        """pyramid_state() of an org unit created by the import with only ref, name and parent_ref"""
        return {
            "groups": [],
            "validation_status": OrgUnit.VALIDATION_NEW,
            "code": "",
            "opening_date": None,
            "closed_date": None,
            "location": None,
            "geom": None,
            "simplified_geom": False,
            **fields,
        }

    def assertPyramidChanges(self, before: dict[str, dict], changes: dict[str, Optional[dict]]):
        """The pyramid is `before` with only `changes` applied: changed fields, new org units, None for a renamed one"""
        expected = {name: dict(state) for name, state in before.items()}
        for name, changed_fields in changes.items():
            if changed_fields is None:
                del expected[name]
            else:
                expected.setdefault(name, {}).update(changed_fields)
        self.assertEqual(self.pyramid_state(), expected)

    def gpkg_row(self, org_unit: OrgUnit, drop: tuple[str, ...] = (), **overrides) -> dict:
        """A gpkg row describing the org unit as it is, like the export does (without geometry):
        `overrides` applied and the `drop` columns left out"""

        def ref(unit: Optional[OrgUnit]) -> str:
            return (unit.source_ref or f"iaso:{unit.id}") if unit else ""

        row = {
            "ref": ref(org_unit),
            "name": org_unit.name,
            "parent_ref": ref(org_unit.parent),
            "code": org_unit.code,
            "opening_date": str(org_unit.opening_date) if org_unit.opening_date else "",
            "closed_date": str(org_unit.closed_date) if org_unit.closed_date else "",
            "group_refs": ",".join(ref_of_group(group) for group in org_unit.groups.order_by("id")),
            **overrides,
        }
        return {column: value for column, value in row.items() if column not in drop}

    # Lookup of existing org units

    def test_org_unit_matched_by_source_ref_is_updated_in_place(self):
        before = self.pyramid_state()

        total = self.import_gpkg(
            {
                "level-3-Province": [
                    self.gpkg_row(
                        self.antwerp,
                        name="Antwerpen",
                        code=" VAN-2 ",
                        opening_date="2021-02-03",
                        closed_date="",
                        geometry=point(4.5, 51.3),
                    )
                ]
            }
        )

        self.assertEqual(total, 1)
        self.assertEqual(OrgUnit.objects.get(source_ref="BE-VAN", version=self.version).id, self.antwerp.id)
        self.assertPyramidChanges(
            before,
            {
                "Antwerp": None,  # renamed
                "Antwerpen": {
                    **before["Antwerp"],
                    "path": "Belgium / Flanders / Antwerpen",
                    "validation_status": OrgUnit.VALIDATION_NEW,
                    "code": "VAN-2",  # stripped
                    "opening_date": "2021-02-03",
                    "closed_date": None,  # empty value clears the date
                    "location": (4.5, 51.3, 0),
                },
                "Antwerp hospital": {
                    "parent": "Antwerpen",
                    "path": "Belgium / Flanders / Antwerpen / Antwerp hospital",
                },
            },
        )
        self.other_version_antwerp.refresh_from_db()
        self.assertEqual(self.other_version_antwerp.name, "Antwerp elsewhere")

    def test_org_unit_without_source_ref_matched_by_iaso_id(self):
        before = self.pyramid_state()

        self.import_gpkg({"level-2-Region": [self.gpkg_row(self.wallonia, name="Wallonie")]})

        self.assertEqual(OrgUnit.objects.get(name="Wallonie").id, self.wallonia.id)
        self.assertPyramidChanges(
            before,
            {
                "Wallonia": None,  # renamed
                "Wallonie": {
                    **before["Wallonia"],
                    "source_ref": f"iaso:{self.wallonia.id}",  # the internal ref is stored as source_ref
                    "path": "Belgium / Wallonie",
                    "validation_status": OrgUnit.VALIDATION_NEW,
                },
            },
        )

    def test_old_internal_ref_format_is_matched_and_stored_in_new_format(self):
        self.import_gpkg(
            {"level-2-Region": [self.gpkg_row(self.wallonia, ref=f"iaso#{self.wallonia.id}", name="Wallonie")]}
        )

        self.wallonia.refresh_from_db()
        self.assertEqual(self.wallonia.name, "Wallonie")
        self.assertEqual(self.wallonia.source_ref, f"iaso:{self.wallonia.id}")
        self.assertEqual(OrgUnit.objects.filter(version=self.version).count(), 6)

    def test_unknown_ref_creates_an_org_unit_under_an_existing_parent(self):
        before = self.pyramid_state()

        self.import_gpkg(
            {
                "level-3-Province": [
                    {
                        "ref": "BE-WLG",
                        "name": "Liège",
                        "parent_ref": f"iaso:{self.wallonia.id}",
                        "geometry": square(5, 50),
                    },
                    {"ref": "BE-WBR", "name": "Walloon Brabant", "parent_ref": f"iaso#{self.wallonia.id}"},
                ]
            }
        )

        liege = OrgUnit.objects.get(version=self.version, source_ref="BE-WLG")
        self.assertEqual(liege.path, [str(self.belgium.id), str(self.wallonia.id), str(liege.id)])
        self.assertPyramidChanges(
            before,
            {
                "Liège": self.new_org_unit(
                    source_ref="BE-WLG",
                    type="Province",
                    parent="Wallonia",
                    path="Belgium / Wallonia / Liège",
                    geom=(((((5, 50), (5, 51), (6, 51), (6, 50), (5, 50))),),),
                    simplified_geom=True,
                ),
                "Walloon Brabant": self.new_org_unit(
                    source_ref="BE-WBR",
                    type="Province",
                    parent="Wallonia",  # parent_ref in the old iaso#<id> format
                    path="Belgium / Wallonia / Walloon Brabant",
                ),
            },
        )

    def test_iaso_id_of_an_org_unit_with_a_source_ref_is_not_matched(self):
        """Only org units without source_ref are referenced by iaso:<id>: here a new org unit is created"""
        self.import_gpkg(
            {"level-3-Province": [self.gpkg_row(self.antwerp, ref=f"iaso:{self.antwerp.id}", name="Copy")]}
        )

        self.antwerp.refresh_from_db()
        self.assertEqual(self.antwerp.name, "Antwerp")
        copy = OrgUnit.objects.get(version=self.version, name="Copy")
        self.assertNotEqual(copy.id, self.antwerp.id)
        self.assertEqual(copy.source_ref, f"iaso:{self.antwerp.id}")

    def test_iaso_id_of_an_org_unit_of_another_account_creates_a_new_org_unit(self):
        before = self.pyramid_state()

        self.import_gpkg({"level-2-Region": [{"ref": f"iaso:{self.paris.id}", "name": "Paris", "parent_ref": "BE"}]})

        self.assertPyramidChanges(
            before,
            {
                "Paris": self.new_org_unit(
                    source_ref=f"iaso:{self.paris.id}", type="Region", parent="Belgium", path="Belgium / Paris"
                )
            },
        )
        self.assertNotEqual(OrgUnit.objects.get(version=self.version, name="Paris").id, self.paris.id)
        paris = OrgUnit.objects.get(id=self.paris.id)
        self.assertEqual((paris.name, paris.source_ref, paris.parent, paris.org_unit_type), ("Paris", None, None, None))

    def test_parent_iaso_id_of_an_org_unit_of_another_account_is_refused(self):
        before = self.pyramid_state()

        with self.assertRaisesRegex(ValueError, rf"^Bad GPKG parent iaso:{self.paris.id} for #\d+ Antwerp don't exist"):
            self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp, parent_ref=f"iaso:{self.paris.id}")]})

        self.assertEqual(self.pyramid_state(), before)
        self.assertQuerySetEqual(OrgUnit.objects.filter(parent=self.paris), [])

    def test_group_iaso_id_of_another_account_is_refused(self):
        before = self.pyramid_state()

        with self.assertRaisesRegex(ValueError, rf"^Bad GPKG group \['iaso:{self.france_group.id}'\] for #\d+ Antwerp"):
            self.import_gpkg(
                {"level-3-Province": [self.gpkg_row(self.antwerp, group_refs=f"iaso:{self.france_group.id}")]}
            )

        self.assertEqual(self.pyramid_state(), before)
        self.assertQuerySetEqual(self.france_group.org_units.all(), [])

    def test_re_importing_the_same_pyramid_changes_nothing_but_the_validation_status(self):
        before = self.pyramid_state()

        self.import_gpkg(
            {
                "level-1-Country": [self.gpkg_row(self.belgium)],
                "level-2-Region": [self.gpkg_row(self.flanders), self.gpkg_row(self.wallonia)],
                "level-3-Province": [self.gpkg_row(self.antwerp)],
            }
        )

        self.assertPyramidChanges(
            before,
            {
                "Belgium": {"validation_status": OrgUnit.VALIDATION_NEW},
                "Flanders": {"validation_status": OrgUnit.VALIDATION_NEW},
                "Wallonia": {"validation_status": OrgUnit.VALIDATION_NEW, "source_ref": f"iaso:{self.wallonia.id}"},
                "Antwerp": {"validation_status": OrgUnit.VALIDATION_NEW},
            },
        )

    # Parents and paths

    def test_moving_an_org_unit_updates_its_path_and_the_paths_of_its_descendants(self):
        before = self.pyramid_state()

        self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp, parent_ref=f"iaso:{self.wallonia.id}")]})

        self.hospital.refresh_from_db()
        self.assertEqual(
            self.hospital.path,
            [str(self.belgium.id), str(self.wallonia.id), str(self.antwerp.id), str(self.hospital.id)],
        )
        self.assertPyramidChanges(
            before,
            {
                "Antwerp": {
                    "parent": "Wallonia",
                    "path": "Belgium / Wallonia / Antwerp",
                    "validation_status": OrgUnit.VALIDATION_NEW,
                },
                "Antwerp hospital": {"path": "Belgium / Wallonia / Antwerp / Antwerp hospital"},
            },
        )

    def test_empty_parent_ref_makes_the_org_unit_a_root(self):
        before = self.pyramid_state()

        self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp, parent_ref="")]})

        self.assertPyramidChanges(
            before,
            {
                "Antwerp": {"parent": None, "path": "Antwerp", "validation_status": OrgUnit.VALIDATION_NEW},
                "Antwerp hospital": {"path": "Antwerp / Antwerp hospital"},
            },
        )

    def test_parent_in_a_later_layer_or_later_row(self):
        """Layers are not always in depth order, and a parent can be in the same layer after its child"""
        before = self.pyramid_state()

        self.import_gpkg(
            {
                "level-4-Facility": [
                    {"ref": "BE-GNT-HOSP", "name": "Ghent hospital", "parent_ref": "BE-VOV-GNT"},
                    {"ref": "BE-VOV-GNT", "name": "Ghent", "parent_ref": "BE-VOV"},  # parent after its child
                ],
                "level-3-Province": [
                    {"ref": "BE-VOV", "name": "East Flanders", "parent_ref": "BE-VLG"},
                    self.gpkg_row(self.antwerp, parent_ref="BE-VOV"),  # moved under a new org unit
                ],
            }
        )

        self.assertPyramidChanges(
            before,
            {
                "East Flanders": self.new_org_unit(
                    source_ref="BE-VOV", type="Province", parent="Flanders", path="Belgium / Flanders / East Flanders"
                ),
                "Ghent": self.new_org_unit(
                    source_ref="BE-VOV-GNT",
                    type="Facility",
                    parent="East Flanders",
                    path="Belgium / Flanders / East Flanders / Ghent",
                ),
                "Ghent hospital": self.new_org_unit(
                    source_ref="BE-GNT-HOSP",
                    type="Facility",
                    parent="Ghent",
                    path="Belgium / Flanders / East Flanders / Ghent / Ghent hospital",
                ),
                "Antwerp": {
                    "parent": "East Flanders",
                    "path": "Belgium / Flanders / East Flanders / Antwerp",
                    "validation_status": OrgUnit.VALIDATION_NEW,
                },
                "Antwerp hospital": {"path": "Belgium / Flanders / East Flanders / Antwerp / Antwerp hospital"},
            },
        )

    def test_unknown_parent_ref_is_refused_and_nothing_is_saved(self):
        before = self.pyramid_state()

        with self.assertRaisesRegex(
            ValueError, r"^Bad GPKG parent BE-UNKNOWN for #\d+ Liège don't exist in input or SourceVersion$"
        ):
            self.import_gpkg(
                {
                    "level-3-Province": [
                        self.gpkg_row(self.antwerp, name="Antwerpen"),
                        {"ref": "BE-WLG", "name": "Liège", "parent_ref": "BE-UNKNOWN"},
                    ]
                }
            )

        self.assertEqual(self.pyramid_state(), before)

    # Groups

    def test_group_refs_replace_the_groups(self):
        before = self.pyramid_state()

        self.import_gpkg(
            {
                "level-3-Province": [
                    self.gpkg_row(self.antwerp, group_refs=f"grp-vaccination, iaso:{self.no_ref_group.id}"),
                ]
            },
            groups=[("grp-vaccination", "Vaccination"), ("grp-hospitals", "Hospitals renamed")],
        )

        self.hospitals.refresh_from_db()
        self.assertEqual(self.hospitals.name, "Hospitals renamed")
        self.assertPyramidChanges(
            before,
            {
                "Antwerp": {
                    "groups": ["Group without ref", "Vaccination"],
                    "validation_status": OrgUnit.VALIDATION_NEW,
                },
                "Brussels": {"groups": ["Hospitals renamed"]},  # not in the gpkg: groups kept
            },
        )

    def test_empty_group_refs_removes_the_groups(self):
        self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp, group_refs="")]})

        self.assertQuerySetEqual(self.antwerp.groups.all(), [])
        self.assertQuerySetEqual(self.brussels.groups.all(), [self.hospitals])

    def test_without_group_refs_column_the_groups_are_kept(self):
        self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp, drop=("group_refs",), name="Antwerpen")]})

        self.assertQuerySetEqual(self.antwerp.groups.all(), [self.hospitals])

    def test_unknown_group_ref_is_refused(self):
        with self.assertRaisesRegex(
            ValueError, r"^Bad GPKG group \['grp-unknown'\] for #\d+ Antwerp don't exist in input or SourceVersion$"
        ):
            self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp, group_refs="grp-unknown")]})

        self.assertQuerySetEqual(self.antwerp.groups.all(), [self.hospitals])

    # Geometry and other fields

    def test_polygon_sets_the_shape_and_keeps_the_location(self):
        self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp, geometry=square(4, 51))]})

        self.antwerp.refresh_from_db()
        self.assertEqual(self.antwerp.geom.coords, (((((4, 51), (4, 52), (5, 52), (5, 51), (4, 51))),),))
        self.assertIsNotNone(self.antwerp.simplified_geom)
        self.assertEqual((self.antwerp.location.x, self.antwerp.location.y), (4.4, 51.2))

    def test_no_geometry_keeps_the_location(self):
        self.import_gpkg({"level-3-Province": [self.gpkg_row(self.antwerp)]})

        self.antwerp.refresh_from_db()
        self.assertEqual((self.antwerp.location.x, self.antwerp.location.y), (4.4, 51.2))

    def test_columns_absent_from_the_gpkg_keep_the_values(self):
        """code is the exception: a missing code column clears it"""
        self.import_gpkg(
            {"level-3-Province": [self.gpkg_row(self.antwerp, drop=("code", "opening_date", "closed_date"))]}
        )

        self.antwerp.refresh_from_db()
        self.assertEqual(str(self.antwerp.opening_date), "2020-01-01")
        self.assertEqual(str(self.antwerp.closed_date), "2030-12-31")
        self.assertEqual(self.antwerp.code, "")

    def test_org_unit_type_comes_from_the_layer_name(self):
        self.import_gpkg({"level-4-Facility": [self.gpkg_row(self.antwerp)]})

        self.antwerp.refresh_from_db()
        self.assertEqual(self.antwerp.org_unit_type, self.facility_type)

    # Audit log

    def test_audit_log_has_the_org_unit_before_and_after_the_import(self):
        """past_value / new_value are the whole org unit as stored before / after the import"""
        antwerp_before = serialize_instance(OrgUnit.objects.get(id=self.antwerp.id))

        self.import_gpkg(
            {
                "level-3-Province": [
                    self.gpkg_row(
                        self.antwerp,
                        name="Antwerpen",
                        parent_ref=f"iaso:{self.wallonia.id}",
                        code="VAN-2",
                        opening_date="2021-02-03",
                        closed_date="",
                        geometry=point(4.5, 51.3),
                    ),
                    {
                        "ref": "BE-WLG",
                        "name": "Liège",
                        "parent_ref": f"iaso:{self.wallonia.id}",
                        "geometry": square(5, 50),
                    },
                ],
            }
        )

        antwerp_modification = Modification.objects.get(object_id=self.antwerp.id, source="gpkg_import")
        self.assertEqual(antwerp_modification.content_object, self.antwerp)
        self.assertIsNone(antwerp_modification.user)
        self.assertEqual(antwerp_modification.past_value, antwerp_before)
        self.assertEqual(antwerp_modification.new_value, serialize_instance(OrgUnit.objects.get(id=self.antwerp.id)))
        # the fields that changed, spelled out
        old_values = antwerp_modification.past_value[0]["fields"]
        new_values = antwerp_modification.new_value[0]["fields"]
        changed_fields = {field for field in new_values if new_values[field] != old_values[field]}
        self.assertEqual(
            changed_fields,
            {
                "name",
                "parent",
                "path",
                "code",
                "opening_date",
                "closed_date",
                "location",
                "validation_status",
                "updated_at",
            },
        )
        self.assertEqual(new_values["parent"], self.wallonia.id)
        self.assertEqual(new_values["path"], f"{self.belgium.id}.{self.wallonia.id}.{self.antwerp.id}")
        self.assertEqual(new_values["location"], "SRID=4326;POINT Z (4.5 51.3 0)")

        liege = OrgUnit.objects.get(version=self.version, source_ref="BE-WLG")
        liege_modification = Modification.objects.get(object_id=liege.id, source="gpkg_import")
        self.assertEqual(liege_modification.past_value, [])
        self.assertEqual(liege_modification.new_value, serialize_instance(liege))
        self.assertEqual(
            liege_modification.new_value[0]["fields"]["path"], f"{self.belgium.id}.{self.wallonia.id}.{liege.id}"
        )
        self.assertIsNotNone(liege_modification.new_value[0]["fields"]["geom"])

    def test_audit_log_of_the_groups(self):
        hospitals_before = serialize_instance(self.hospitals)

        self.import_gpkg(
            {"level-3-Province": [self.gpkg_row(self.antwerp)]},
            groups=[("grp-hospitals", "Hospitals renamed"), ("grp-vaccination", "Vaccination")],
        )

        self.hospitals.refresh_from_db()
        hospitals_modification = Modification.objects.get(object_id=self.hospitals.id, content_type__model="group")
        self.assertEqual(serialized(hospitals_modification.past_value), serialized(hospitals_before))
        self.assertEqual(serialized(hospitals_modification.new_value), serialized(serialize_instance(self.hospitals)))
        self.assertEqual(hospitals_modification.new_value[0]["fields"]["name"], "Hospitals renamed")
        vaccination = Group.objects.get(source_version=self.version, source_ref="grp-vaccination")
        vaccination_modification = Modification.objects.get(object_id=vaccination.id, content_type__model="group")
        self.assertEqual(vaccination_modification.past_value, [])
        self.assertEqual(serialized(vaccination_modification.new_value), serialized(serialize_instance(vaccination)))

    def test_audit_log_path_when_the_parent_comes_in_a_later_layer(self):
        self.import_gpkg(
            {
                "level-3-Province": [
                    {"ref": "BE-WLG", "name": "Liège", "parent_ref": "BE-WAL-E", "geometry": point(5.5, 50.6)}
                ],
                "level-2-Region": [{"ref": "BE-WAL-E", "name": "East Wallonia", "parent_ref": "BE"}],
            }
        )

        liege = OrgUnit.objects.get(version=self.version, source_ref="BE-WLG")
        east_wallonia = OrgUnit.objects.get(version=self.version, source_ref="BE-WAL-E")
        new_values = Modification.objects.get(object_id=liege.id, source="gpkg_import").new_value[0]["fields"]
        self.assertEqual(new_values["parent"], east_wallonia.id)
        self.assertEqual(new_values["path"], f"{self.belgium.id}.{east_wallonia.id}.{liege.id}")

    def test_org_units_without_geometry_or_location_are_not_in_the_audit_log(self):
        self.import_gpkg(
            {
                "level-2-Region": [self.gpkg_row(self.wallonia, name="Wallonie")],
                "level-3-Province": [self.gpkg_row(self.antwerp, name="Antwerpen")],  # existing location
            }
        )

        logged_ids = Modification.objects.filter(source="gpkg_import").values_list("object_id", flat=True)
        self.assertCountEqual(logged_ids, [str(self.antwerp.id)])

    # Performance

    def test_one_query_per_extra_org_unit(self):
        """Parents, paths, groups and audit log are saved in bulk: only the org unit itself is saved one by one"""

        def import_new_org_units(prefix: str, count: int) -> int:
            rows = [
                {"ref": f"{prefix}-{i}", "name": f"{prefix} {i}", "parent_ref": "BE-VAN", "group_refs": "grp-hospitals"}
                | {"geometry": point(4.4, 51.2)}
                for i in range(count)
            ]
            with CaptureQueriesContext(connection) as queries:
                self.import_gpkg({"level-4-Facility": rows}, groups=[("grp-hospitals", "Hospitals")])
            return len(queries)

        queries_for_2 = import_new_org_units("Ghent hospital", 2)
        queries_for_12 = import_new_org_units("Liège hospital", 12)

        self.assertLessEqual(queries_for_12 - queries_for_2, 10, "at most one query (INSERT) per extra org unit")
