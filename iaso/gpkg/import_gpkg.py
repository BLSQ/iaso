import math
import sqlite3

from collections.abc import Iterable
from copy import deepcopy
from datetime import datetime, timezone
from typing import Optional, Union

import fiona  # type: ignore

from django.contrib.auth.models import User
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.db import transaction

from hat.audit import models as audit_models
from iaso.models import Account, DataSource, Group, OrgUnit, OrgUnitType, SourceVersion, Task
from iaso.models.org_unit import get_or_create_org_unit_type
from iaso.utils.gis import simplify_geom


try:  # only in 3.8
    from typing import TypedDict  # type: ignore
except ImportError:
    TypedDict = type


def get_or_create_org_unit_type_and_assign_project(
    name: str, account: Account, projects: list, depth: int
) -> OrgUnitType:
    """Get or create the OUT (in the scope of the account) then assign it to all projects"""
    preferred_project = next(project for project in projects if project.account_id == account.id)
    out = get_or_create_org_unit_type(name=name, depth=depth, account=account, preferred_project=preferred_project)
    # Assign to all projects in the source
    for project in projects:
        out.projects.add(project)
    return out


class PropertyDict(TypedDict):
    """Layer table has columns: table, ref, parent_ref"""

    name: str
    parent_ref: str
    ref: str
    group_refs: str
    opening_date: Optional[str]
    closed_date: Optional[str]


class GeomDict(TypedDict):
    type: str
    coordinates: list


class OrgUnitData(TypedDict):
    """Fiona separate layer in the geometry and properties for the rest of the column"""

    geometry: GeomDict
    properties: PropertyDict
    type: Optional[OrgUnitType]


BATCH_SIZE = 500
AUDIT_BATCH_MAX_COORDINATES = 10_000
STREAM_CHUNK_SIZE = 2_000

OLD_INTERNAL_REF = "iaso#"
NEW_INTERNAL_REF = "iaso:"


def convert_to_geography(geom_type: str, coordinates: list):
    """Convert a geography dict from gpkg/fiona to a geodjango.Geom

    it's ${current_year} and I can't believe I still have to do this.
    Shapely normally can do this natively but is not compatible with geography col
    and geodjango don't support geo yay"""
    geom_type = geom_type.lower()
    geom: Union[Point, MultiPolygon]
    if geom_type == "point":
        if any(math.isnan(coordinate) for coordinate in coordinates):
            # the lib return Nan for empty point, we don't want to store it in that case
            # and geom.empty don't work at that point (it only work after we get it back from the db).
            return None
        # For some reason point in iaso are in 3D

        geom = Point(*coordinates, z=0) if len(coordinates) == 2 else Point(*coordinates)

    elif geom_type == "polygon":
        geom = MultiPolygon(Polygon(*coordinates))
    elif geom_type == "multipolygon":
        geom = MultiPolygon(*[Polygon(*coord) for coord in coordinates])
    else:
        raise Exception(f"Unhandled geom type {geom_type}")
    if geom.empty:
        return None
    return geom


def create_or_update_group(group: Group, ref: str, name: str, version: SourceVersion):
    if not group:
        group = Group()
    group.name = name
    group.source_ref = ref
    group.source_version = version
    group.save()
    return group


def apply_date_field(field_name: str, props: dict[str, str], orgunit: OrgUnit, task):
    # if the field is not the geopackage don't touch the orgunit
    if field_name not in props:
        return

    new_date = props.get(field_name)

    if new_date:
        try:
            setattr(orgunit, field_name, datetime.strptime(new_date, "%Y-%m-%d").replace(tzinfo=timezone.utc).date())
        except (ValueError, TypeError) as e:
            message = f"Error parsing {field_name} for {orgunit.name}: {e}"
            if task:
                task.report_progress_and_stop_if_killed(progress_message=message)
            raise Exception(message) from e
    else:
        # the attribute was in the geopackge but "empty" so we delete the value in the orgunit
        setattr(orgunit, field_name, None)


def create_or_update_orgunit(
    orgunit: Optional[OrgUnit],
    data: OrgUnitData,
    source_version: SourceVersion,
    validation_status: str,
    task=None,
    parent: Optional[OrgUnit] = None,
) -> OrgUnit:
    props = data["properties"]
    geometry = data["geometry"]

    orgunit = (
        OrgUnit() if not orgunit else deepcopy(orgunit)
    )  # Make a copy, so we can do the audit log, otherwise we would edit in place

    # Validate required name
    name = validate_required_property(props, "name")
    orgunit.name = name
    orgunit.org_unit_type = data["type"]
    if parent is not None:
        orgunit.parent = parent

    if validation_status is not None:
        orgunit.validation_status = validation_status
    # Validate required ref
    ref = validate_required_property(props, "ref")
    if ref and ref.startswith(OLD_INTERNAL_REF):
        ref = ref.replace(OLD_INTERNAL_REF, NEW_INTERNAL_REF)
    orgunit.source_ref = ref
    orgunit.version = source_version

    # Import code if it exists in properties
    code = props.get("code", "")
    orgunit.code = code.strip() if code else ""  # code could be null in gpkg

    # Import dates if they exist in properties

    apply_date_field("closed_date", props, orgunit, task)
    apply_date_field("opening_date", props, orgunit, task)

    if geometry:
        geom = convert_to_geography(geometry["type"], geometry["coordinates"])
        if isinstance(geom, Point):
            orgunit.location = geom
        elif geom is not None:
            orgunit.geom = geom
            orgunit.simplified_geom = simplify_geom(geom)

    orgunit.save(skip_calculate_path=True)
    return orgunit


def get_groups(props: dict[str, str], ref_group: dict[str, Group], orgunit: OrgUnit) -> Optional[list[Group]]:
    """The groups the org unit should be in, or None if the gpkg has no group_refs column (groups left untouched)"""
    if "group_refs" not in props:
        return None
    if not props["group_refs"]:
        # if it's an empty string or null we will remove all groups presumably
        # I previously wanted to differentiate the case of empty str vs null but QGIS don't show the difference
        #  in the ui so it's perilous
        return []
    group_refs = props["group_refs"].split(",")
    group_refs = [ref.strip().replace(OLD_INTERNAL_REF, NEW_INTERNAL_REF) for ref in group_refs]
    try:
        return [ref_group[ref] for ref in group_refs if ref]
    except KeyError:
        raise ValueError(f"Bad GPKG group {group_refs} for {orgunit} don't exist in input or SourceVersion") from None


def set_groups(group_ids_per_orgunit: dict[int, list[int]]):
    """Same as orgunit.groups.set(groups) for each org unit, in a few bulk queries per batch of org units"""
    through = OrgUnit.groups.through
    orgunit_ids = list(group_ids_per_orgunit.keys())
    for start in range(0, len(orgunit_ids), BATCH_SIZE):
        batch_ids = orgunit_ids[start : start + BATCH_SIZE]
        through.objects.filter(orgunit_id__in=batch_ids).delete()
        through.objects.bulk_create(
            through(orgunit_id=orgunit_id, group_id=group_id)
            for orgunit_id in batch_ids
            for group_id in dict.fromkeys(group_ids_per_orgunit[orgunit_id])
        )


def bulk_update_in_batches(orgunits: Iterable[OrgUnit], fields: list[str]):
    """bulk_update() batch by batch: bulk_update(batch_size=...) prepares all the batches before saving the first"""
    batch = []
    for orgunit in orgunits:
        batch.append(orgunit)
        if len(batch) == BATCH_SIZE:
            OrgUnit.objects.bulk_update(batch, fields)
            batch = []
    if batch:
        OrgUnit.objects.bulk_update(batch, fields)


def update_paths(version: SourceVersion, orgunits: list[OrgUnit]):
    """Set the path of every org unit of the version from its parents, in bulk (instead of a save() per org unit)

    The given in-memory org units get their path too, so the audit log has it.
    """
    version_orgunits = OrgUnit.objects.filter(version=version)
    # streamed: the rows of a large version don't all stay in memory
    parent_ids: dict[int, Optional[int]] = dict(
        version_orgunits.values_list("id", "parent_id").iterator(chunk_size=STREAM_CHUNK_SIZE)
    )
    # parents in another version keep their path
    outside_parent_ids = {parent_id for parent_id in parent_ids.values() if parent_id and parent_id not in parent_ids}
    paths: dict[Optional[int], str] = {
        orgunit_id: str(path)
        for orgunit_id, path in OrgUnit.objects.filter(id__in=outside_parent_ids).values_list("id", "path")
        if path is not None
    }

    def path_of(orgunit_id: int) -> str:
        ancestors_without_path = []
        while orgunit_id is not None and orgunit_id not in paths:
            ancestors_without_path.append(orgunit_id)
            if len(ancestors_without_path) > len(parent_ids):
                raise ValueError(f"Cycle in the parents of org unit {orgunit_id}")
            orgunit_id = parent_ids.get(orgunit_id)
        path = paths.get(orgunit_id, "")
        for ancestor_id in reversed(ancestors_without_path):
            path = f"{path}.{ancestor_id}" if path else str(ancestor_id)
            paths[ancestor_id] = path
        return path

    for orgunit_id in parent_ids:
        path_of(orgunit_id)
    changed_paths = (
        OrgUnit(id=orgunit_id, path=paths[orgunit_id])
        for orgunit_id, current_path in version_orgunits.values_list("id", "path").iterator(
            chunk_size=STREAM_CHUNK_SIZE
        )
        if current_path is None or paths[orgunit_id] != str(current_path)
    )
    bulk_update_in_batches(changed_paths, ["path"])

    for orgunit in orgunits:
        orgunit.path = paths[orgunit.id]


def get_ref(inst: Union[OrgUnit, Group]) -> str:
    """We make an artificial ref in case there is none so the gpkg can still refer existing record in iaso, even if
    they don't have a ref
    Before, we used the format "iaso#ID", but having a # creates some issues, so this will return "iaso:ID" instead
    """
    ref = inst.source_ref
    if not ref:
        return f"{NEW_INTERNAL_REF}{inst.pk}"
    if ref.startswith(OLD_INTERNAL_REF):
        return ref.replace(OLD_INTERNAL_REF, NEW_INTERNAL_REF)
    return ref


def validate_required_property(props: dict[str, str], property_name: str, orgunit_name: str = "") -> str:
    """Check if a required property exists and is not empty
    Args:
        props: Dictionary of properties
        property_name: Name of the property to check
        orgunit_name: Name of orgunit for error message (optional)
    Returns:
        The property value
    Raises:
        ValueError if:
        - property column doesn't exist in props
        - property value is None
        - property value is empty string
        - property value is only whitespace
    """
    if property_name not in props:
        raise ValueError(f"Column '{property_name}' is required but missing from GPKG")

    value = props[property_name]
    if value is None:
        raise ValueError(f"Column '{property_name}' cannot be null")

    if not isinstance(value, str):
        raise ValueError(f"Column '{property_name}' must be a string, got {type(value)}")

    if value.strip() == "":
        raise ValueError(f"Column '{property_name}' cannot be empty or blank")

    return value.strip()


def validate_property(props: dict[str, str], property_name: str, orgunit_name: str = "") -> Optional[str]:
    """Check if a property exists and validate it's not empty if present
    Args:
        props: Dictionary of properties
        property_name: Name of the property to check
        orgunit_name: Name of orgunit for error message (optional)
    Returns:
        The property value if present and non-empty, None if property doesn't exist or is empty
    """
    if property_name not in props:
        return None

    value = props[property_name]
    if value and value.strip() != "":  # Only return non-empty values
        return value
    return None


def get_import_account(
    source: DataSource, account: Optional[Account], user: Optional[User], task: Optional[Task]
) -> Account:
    """
    The account the import is made for: a data source can be used by several accounts of an organization.

    Given explicitly, or else the task's, or else the user's, or else the only account using the source.
    """
    if account is not None:
        return account
    if task is not None:
        return task.account
    profile = getattr(user, "iaso_profile", None) if user is not None else None
    if profile is not None:
        return profile.account
    accounts = list(Account.objects.filter(project__in=source.projects.all()).distinct())
    if len(accounts) != 1:
        raise ValueError(f"DataSource {source.id} is used by {len(accounts)} accounts: pass the account to import for")
    return accounts[0]


@transaction.atomic
def import_gpkg_file(filename, source_name, version_number, validation_status, description):
    source, created = DataSource.objects.get_or_create(name=source_name)
    if source.read_only:
        raise Exception("Source is marked read only")
    import_gpkg_file2(
        filename, source, version_number, validation_status, user=None, description=description, task=None
    )


@transaction.atomic
def import_gpkg_file2(
    filename,
    source: DataSource,
    version_number: Optional[int],
    validation_status,
    user: Optional[User],
    description,
    task: Optional[Task],
    account: Optional[Account] = None,
):
    if version_number is None:
        last_version = source.versions.all().order_by("number").last()
        version_number = last_version.number + 1 if last_version else 0
        if task:
            task.report_progress_and_stop_if_killed(progress_message=f"Creating source version {version_number}")
    version, created = SourceVersion.objects.get_or_create(
        number=version_number, data_source=source, defaults={"description": description}
    )
    if not source.default_version:
        if task:
            task.report_progress_and_stop_if_killed(
                progress_message=f"Setting source's default version to {version_number}"
            )
        source.default_version = version
        source.save()

    if not created:
        version.save()

    # Get all projects from the source
    source_projects = source.projects.all()
    if not source_projects.exists():
        raise ValueError("DataSource must have at least one project assigned")

    account = get_import_account(source, account, user, task)
    if not source_projects.filter(account=account).exists():
        raise ValueError(f"DataSource isn't used by any project of account {account.id}")
    if not account.default_version:  # type: ignore
        if task:
            task.report_progress_and_stop_if_killed(
                progress_message=f"Setting account's default version to {version_number}"
            )
        account.default_version = version  # type: ignore
        account.save()  # type: ignore

    # Create and update all the groups and put them in a dict indexed by ref
    # Do it in sqlite because Fiona is not great with Attributes table (without geom)
    if task:
        task.report_progress_and_stop_if_killed(progress_value=0, end_value=100, progress_message="Reading groups...")
    ref_group: dict[str, Group] = {get_ref(group): group for group in Group.objects.filter(source_version=version)}
    with sqlite3.connect(filename) as conn:
        cur = conn.cursor()
        rows = cur.execute("SELECT ref, name FROM groups")
        for ref, name in rows:
            if ref and ref.startswith(OLD_INTERNAL_REF):
                ref = ref.replace(OLD_INTERNAL_REF, NEW_INTERNAL_REF)
            # Log modification done on group
            old_group = deepcopy(ref_group.get(ref))
            # TODO: investigate type error on next line?
            group = create_or_update_group(ref_group.get(ref), ref, name, version)  # type: ignore
            ref_group[get_ref(group)] = group
            audit_models.log_modification(old_group, group, source=audit_models.GPKG_IMPORT, user=user)
    if task:
        task.report_progress_and_stop_if_killed(progress_value=20, progress_message=f"Found {len(ref_group)} groups.")

    # index all existing OrgUnit per ref
    if task:
        task.report_progress_and_stop_if_killed(progress_message="Retrieving existing OUs' references...")
    existing_orgunits = version.orgunit_set.all()  # Maybe add a only?
    ref_ou: dict[str, OrgUnit] = {}
    for ou in existing_orgunits:
        ref = get_ref(ou)
        ref_ou[ref] = ou
    if task:
        task.report_progress_and_stop_if_killed(
            progress_value=40, progress_message=f"Retrieved {len(existing_orgunits)} references."
        )

    # The child may be created before the parent, so we keep a list to update after creating them all
    to_update_with_parent: list[tuple[str, str]] = []
    modifications_to_log: list[tuple[Optional[OrgUnit], OrgUnit]] = []
    total_org_unit = 0

    group_ids_per_orgunit: dict[int, list[int]] = {}

    # Layer are OrgUnit's Type, sorted by depth so parents are usually created before their children
    layers_name = sorted(
        (name for name in fiona.listlayers(filename) if name.startswith("level-")),
        key=lambda name: int(name.split("-", maxsplit=2)[1]),
    )
    for layer_name in layers_name:
        if task:
            task.report_progress_and_stop_if_killed(
                progress_message=f"processing layer : {layer_name} total_org_unit : {total_org_unit}"
            )
        # GeoPackage driver only: GDAL would otherwise pick a driver from the file content
        colx = fiona.open(filename, mode="r", layer=layer_name, enabled_drivers=["GPKG"])

        _, depth, name = layer_name.split("-", maxsplit=2)

        # Create org unit type for all projects in the source (org units are shared across projects in the source)
        org_unit_type = get_or_create_org_unit_type_and_assign_project(name, account, list(source_projects), int(depth))

        # collect all the OrgUnit to create from this layer
        row: OrgUnitData
        for row in iter(colx):
            row["type"] = org_unit_type

            # Validate both required fields
            ref = validate_required_property(row["properties"], "ref")
            name = validate_required_property(row["properties"], "name")
            if ref and ref.startswith(OLD_INTERNAL_REF):
                ref = ref.replace(OLD_INTERNAL_REF, NEW_INTERNAL_REF)

            parent_ref = None
            if row["properties"].get("parent_ref"):  # Only validate if it has a non-empty value
                parent_ref = validate_property(row["properties"], "parent_ref")
                if parent_ref and parent_ref.startswith(OLD_INTERNAL_REF):
                    parent_ref = parent_ref.replace(OLD_INTERNAL_REF, NEW_INTERNAL_REF)

            existing_ou = ref_ou.get(ref)
            # set the parent right away if it's already there, the others are set after all are created
            orgunit = create_or_update_orgunit(
                existing_ou, row, version, validation_status, task, parent=ref_ou.get(parent_ref)
            )
            groups = get_groups(row["properties"], ref_group, orgunit)
            if groups is not None:
                group_ids_per_orgunit[orgunit.id] = [group.id for group in groups]

            if task and total_org_unit % 500 == 0:
                task.report_progress_and_stop_if_killed(
                    progress_message=f"processing layer : {layer_name} {orgunit.name} total_org_unit : {total_org_unit}"
                )

            ref = get_ref(orgunit)  # if ref was null in gpkg
            ref_ou[ref] = orgunit

            to_update_with_parent.append((ref, parent_ref))
            # we will log the modification after we set the parent
            if orgunit.location is not None or orgunit.geom is not None:
                modifications_to_log.append((existing_ou, orgunit))

            total_org_unit += 1
    if task:
        task.report_progress_and_stop_if_killed(
            progress_value=80,
            progress_message=f"processing parents : total_org_unit : {total_org_unit} to_update_with_parent : {len(to_update_with_parent)}",
        )
    to_save_with_parent = []
    for ref, parent_ref in to_update_with_parent:
        ou = ref_ou[ref]
        if parent_ref and parent_ref not in ref_ou:
            raise ValueError(f"Bad GPKG parent {parent_ref} for {ou} don't exist in input or SourceVersion")
        parent_ou = ref_ou[parent_ref] if parent_ref else None
        if ou.parent_id != (parent_ou.id if parent_ou else None):
            to_save_with_parent.append(ou)
        ou.parent = parent_ou
    if task:
        task.report_progress_and_stop_if_killed(
            progress_message=f"saving parents : {len(to_save_with_parent)} parents set after creation"
        )
    bulk_update_in_batches(to_save_with_parent, ["parent"])

    if task:
        task.report_progress_and_stop_if_killed(
            progress_message=f"saving groups of {len(group_ids_per_orgunit)} org units"
        )
    set_groups(group_ids_per_orgunit)

    if task:
        task.report_progress_and_stop_if_killed(progress_message="calculating paths")
    update_paths(version, list(ref_ou.values()))

    if task:
        task.report_progress_and_stop_if_killed(
            progress_message=f"storing log_modifications total_org_unit : {total_org_unit}"
        )
    # serialized geometries are big: save the modifications batch by batch, in smaller batches for shapes
    modifications, coordinates = [], 0
    for old_ou, new_ou in modifications_to_log:
        modifications.append(
            audit_models.log_modification(old_ou, new_ou, source=audit_models.GPKG_IMPORT, user=user, save=False)
        )
        for orgunit in (old_ou, new_ou):
            coordinates += orgunit.geom.num_coords if orgunit is not None and orgunit.geom else 1
        if len(modifications) == BATCH_SIZE or coordinates >= AUDIT_BATCH_MAX_COORDINATES:
            audit_models.Modification.objects.bulk_create(modifications)
            modifications, coordinates = [], 0
    audit_models.Modification.objects.bulk_create(modifications)
    return total_org_unit
