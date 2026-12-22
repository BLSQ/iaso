"""Creating instances from their flat content: each one checked (envelope, then content through odk_cli, which
builds the XML as ODK Collect would), then all of them saved with the mobile app's code - or none if any is refused.

Validation never writes anything, not even to the storage: a refused batch leaves no trace but its audit."""

import uuid as uuid_module

from dataclasses import dataclass, field
from typing import Any, Optional

from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from hat.api_import.models import APIImport
from hat.audit.models import INSTANCE_API, Modification, log_modification
from hat.sync.views import create_instance_file, process_instance_file
from iaso.api.instances.import_cache import InstanceImportCache
from iaso.api.instances.v2.common import (
    Batch,
    InstanceError,
    attachments_sent,
    check_period,
    content_errors,
    find_org_unit,
    form_csvs,
    lock,
    org_unit_context,
    run_form,
    slot_conflict,
    slot_key,
    taken_slot,
    unknown_version,
)
from iaso.api.instances.views import import_data
from iaso.models import Entity, EntityType, Form, FormVersion, Instance, OrgUnit, Project
from iaso.odk.flat_content import INSTANCE_ID, FlatContent, same_text, to_xml_text
from iaso.odk.form_files import local_copy
from iaso.odk.instance_editor import new_instance
from iaso.utils.pii import get_allowed_fields


@dataclass
class PreparedInstance:
    """An instance checked and built, ready to save - or `unchanged`: already saved with the same content."""

    ref: str
    uuid: str
    form: Form
    form_version: FormVersion
    project: Project
    org_unit: OrgUnit
    period: Optional[str]
    source_created_at: Any
    location: Optional[dict]
    xml: bytes = b""
    #: the flat content sent: compared with an instance saved with its uuid
    content: dict = field(default_factory=dict)
    existing: Optional[Instance] = None
    #: (name, file): the name the answer gives it, the file's own may differ
    attachments: list[tuple[str, UploadedFile]] = field(default_factory=list)
    #: the content odk_cli made of it: known once built
    json: Optional[dict] = None
    #: (uuid, entity type id) of the entity it registers or follows
    entity: Optional[tuple[str, int]] = None
    #: False: the uuid was generated
    entity_uuid_sent: bool = False
    warnings: list[InstanceError] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "unchanged" if self.existing else "created"

    def as_mobile_instance_data(self) -> dict[str, Any]:
        """The metadata as the mobile app sends them to `POST /api/instances/` (`import_data`)."""
        data = {
            "id": self.uuid,
            "file": f"{self.uuid}.xml",
            "name": self.form.name,
            "formId": self.form.id,
            "orgUnitId": self.org_unit.id,
            "period": self.period,
            # what a phone's edit is compared with: the later one wins (`update_instance_file_if_needed`)
            "updated_at": int(timezone.now().timestamp()),
        }
        if self.entity:
            data["entityUuid"], data["entityTypeId"] = self.entity
        if self.source_created_at:
            data["created_at"] = int(self.source_created_at.timestamp())
        if self.location:
            data["accuracy"] = self.location.get("accuracy")
        return data

    @property
    def point(self) -> Optional[Point]:
        """Set on the instance after `import_data`, which takes a latitude or a longitude of 0 for no location (as the
        mobile app does)."""
        if not self.location:
            return None
        altitude = self.location.get("altitude") or 0
        return Point(x=self.location["longitude"], y=self.location["latitude"], z=altitude, srid=4326)


def prepare_instance(batch: Batch, ref: str, data: dict[str, Any]) -> tuple[Optional[PreparedInstance], list]:
    """`data`: the envelope as validated by `InstanceV2CreateSerializer`. The instance built, or the problems."""
    errors: list[InstanceError] = []
    user = batch.user
    if ref in batch.refs:
        # the results and the files (`<ref>/<name>`) are told apart by it
        return None, [InstanceError("INVALID", "ref", "Another instance of this request has this ref", answer=ref)]
    batch.refs.add(ref)

    form = batch.cached(
        ("form", data["form_id"]),
        lambda: Form.objects.filter_for_user_and_app_id(user).filter(id=data["form_id"]).first(),
    )
    if form is None:
        return None, [InstanceError("UNKNOWN_REFERENCE", "form_id", f"Unknown form {data['form_id']}")]

    project = _project(batch, form, data.get("project_id"), errors)
    batch.project = batch.project or project
    org_unit = find_org_unit(batch, form, project, data["org_unit_id"], errors)
    check_period(form, data.get("period"), errors)
    content = data["content"]
    form_version = _form_version(batch, form, content.get("_version"), errors)
    if form_version is None:
        return None, errors

    flat = FlatContent(form_version.get_or_save_form_descriptor())
    answers = flat.to_answers(content)
    errors += content_errors(answers.problems)
    # a repeat absent has no instance: `null` only removes one on PATCH
    errors += [InstanceError("INVALID", name, "Nothing to remove in a new instance") for name, _ in answers.removed]
    attachments = attachments_sent(batch, answers.attachments, errors, ref)
    instance_uuid = _uuid(batch, data.get("uuid"), answers.instance_id, errors)
    entity = _entity(batch, form, data.get("entity"), instance_uuid, errors)
    if form.single_per_period and org_unit is not None and data.get("period"):
        slot = (form.id, org_unit.id, data["period"])
        taken = taken_slot(form, org_unit.id, data["period"], exclude_uuid=instance_uuid)
        if slot in batch.slots:
            errors.append(InstanceError("CONFLICT", "period", "Another instance of this request has this slot"))
        elif taken:
            errors.append(slot_conflict(taken))
        batch.slots.add(slot)
    if errors or project is None or org_unit is None:
        return None, errors

    prepared = PreparedInstance(
        ref=ref,
        uuid=instance_uuid,
        form=form,
        form_version=form_version,
        project=project,
        org_unit=org_unit,
        period=data.get("period") or None,
        source_created_at=data.get("source_created_at"),
        location=data.get("location"),
        attachments=attachments,
        entity=entity,
        entity_uuid_sent=bool((data.get("entity") or {}).get("uuid")),
        content=content,
    )
    existing = _existing(batch, prepared, errors)
    if errors:
        return None, errors
    if existing and existing.form_version_id != form_version.id:
        # sent without `_version`, and the form has a new one since: only what is sent can be compared
        prepared.existing = existing
        return prepared, []

    prefilled = {INSTANCE_ID: f"uuid:{instance_uuid}", **org_unit_context(org_unit, flat.names())}
    run, errors = run_form(
        flat,
        answers.held_back,
        form,
        lambda: new_instance(
            local_copy(form_version.file),
            prefilled,
            answers.answers,
            batch.cached(("csvs", form.id), lambda: form_csvs(form)),
        ),
        batch.form_versions_cache,
    )
    if run is None:
        return None, errors
    prepared.xml = run.xml
    prepared.json = run.json
    prepared.warnings = run.warnings
    if existing:
        # built, it also shows what it has no more
        prepared.existing = _existing(batch, prepared, errors)
    return (None, errors) if errors else (prepared, [])


def recheck_under_lock(batch: Batch, prepared_instances: list[PreparedInstance]) -> dict[str, list[InstanceError]]:
    """In the saving transaction, before `save_instances`: each new uuid locked until the transaction ends, then
    checked again - a concurrent request (a client retrying too early) may have saved it since `prepare_instance`
    checked. The problems by ref; an instance saved meanwhile with the same content becomes `unchanged`."""
    new = [prepared for prepared in prepared_instances if not prepared.existing]
    uuids = sorted({prepared.uuid for prepared in new})
    if not uuids:
        return {}
    single = [prepared for prepared in new if prepared.form.single_per_period and prepared.period]
    lock(
        [f"instance_uuid:{instance_uuid}" for instance_uuid in uuids]
        + [slot_key(prepared.form.id, prepared.org_unit.id, prepared.period) for prepared in single]
    )
    taken = set(Instance.objects.filter(uuid__in=uuids).values_list("uuid", flat=True))
    problems: dict[str, list[InstanceError]] = {}
    for prepared in new:
        if prepared.uuid not in taken:
            continue
        errors: list[InstanceError] = []
        existing = _existing(batch, prepared, errors, fresh=True)
        if errors:
            problems[prepared.ref] = errors
        elif existing:
            prepared.existing = existing
    for prepared in single:
        if prepared.existing or prepared.ref in problems:
            continue
        taken_id = taken_slot(prepared.form, prepared.org_unit.id, prepared.period, exclude_uuid=prepared.uuid)
        if taken_id:
            problems[prepared.ref] = [slot_conflict(taken_id)]
    return problems


def save_instances(
    prepared_instances: list[PreparedInstance],
    user: User,
    api_import: Optional[APIImport] = None,
    form_versions_cache: Optional[dict] = None,
) -> list[Instance]:
    """Saves the new instances as the mobile app's upload does (`import_data` then the XML), in the caller's
    transaction, linked to the request's `api_import`. The instances, in the order of `instances` (the existing one
    for an unchanged instance)."""
    new = [prepared for prepared in prepared_instances if not prepared.existing]
    cache = InstanceImportCache([prepared.uuid for prepared in new])
    for project in {prepared.project for prepared in new}:
        import_data(
            [prepared.as_mobile_instance_data() for prepared in new if prepared.project == project],
            user,
            project.app_id,
            api_import=api_import,
            cache=cache,
        )
    instances = []
    # one INSERT for the audit rows, as the mobile bulk upload does
    modifications = []
    for prepared in prepared_instances:
        if prepared.existing:
            instances.append(prepared.existing)
            continue
        instance = cache.instance(prepared.uuid)
        instance.location = prepared.point
        file = ContentFile(prepared.xml, name=f"{prepared.uuid}.xml")
        process_instance_file(instance, file, user, xml_content=prepared.xml, form_versions_cache=form_versions_cache)
        for name, attachment in prepared.attachments:
            create_instance_file(instance, name, attachment)
        modifications.append(log_modification(None, instance, INSTANCE_API, user=user, save=False))
        instances.append(instance)
    Modification.objects.bulk_create(modifications)
    return instances


def _project(batch: Batch, form: Form, project_id: Optional[int], errors: list) -> Optional[Project]:
    projects = batch.cached(
        ("projects", form.id),
        lambda: list(
            Project.objects.filter_on_user_projects(batch.user).filter(account=batch.account, forms=form).order_by("id")
        ),
    )
    if project_id is not None:
        project = next((project for project in projects if project.id == project_id), None)
        if project is None:
            errors.append(InstanceError("UNKNOWN_REFERENCE", "project_id", f"Form {form.id} isn't in this project"))
        return project
    if not projects:
        # the form is in none of the user's projects
        errors.append(InstanceError("UNKNOWN_REFERENCE", "form_id", f"Unknown form {form.id}"))
        return None
    candidates = projects[:2]
    if len(candidates) != 1:
        errors.append(
            InstanceError("INVALID", "project_id", f"Form {form.id} is in several projects: project_id is required")
        )
        return None
    return candidates[0]


def _form_version(batch: Batch, form: Form, version_id: Any, errors: list) -> Optional[FormVersion]:
    """The version `_version` names (a number is read as text, as on PATCH), the latest one without it."""
    if version_id is None:
        form_version = batch.cached(("latest_version", form.id), lambda: FormVersion.objects.latest_version(form))
        if form_version is None or not form_version.file:
            errors.append(InstanceError("INVALID", "form_id", f"Form {form.id} has no version to fill"))
            return None
        return form_version
    form_version = FormVersion.objects.find_for_form(form.id, str(version_id), batch.form_versions_cache)
    if form_version is None or not form_version.file:
        errors.append(unknown_version(version_id))
        return None
    return form_version


def sent_uuids(items: list[Any]) -> list[str]:
    """The uuids the instances of a request may have, as sent (`uuid`, `content.instanceID`), before checking them:
    to look their instances up at once."""
    uuids = []
    for item in items:
        if not isinstance(item, dict):
            continue
        content = item.get("content") if isinstance(item.get("content"), dict) else {}
        for value in (item.get("uuid"), content.get("instanceID")):
            if isinstance(value, str):
                uuids.append(value.removeprefix("uuid:"))
    return uuids


def _uuid(batch: Batch, sent: Optional[uuid_module.UUID], instance_id: Optional[str], errors: list) -> str:
    """The instance's uuid: sent, else the one of its `instanceID`, else a new one."""
    instance_uuid = str(sent) if sent else None
    if instance_id:
        expected = f"uuid:{instance_uuid}" if instance_uuid else None
        if instance_uuid and instance_id != expected:
            errors.append(
                InstanceError(
                    "INVALID", "content.instanceID", "Not the instance's uuid", answer=instance_id, expected=expected
                )
            )
        elif not instance_uuid:
            try:
                instance_uuid = str(uuid_module.UUID(instance_id.removeprefix("uuid:")))
            except ValueError:
                errors.append(InstanceError("INVALID", "content.instanceID", "Not a uuid", answer=instance_id))
    instance_uuid = instance_uuid or batch.new_uuid()
    if instance_uuid in batch.uuids:
        errors.append(InstanceError("INVALID", "uuid", "Used by another instance of this request"))
    batch.uuids.add(instance_uuid)
    return instance_uuid


def _entity(
    batch: Batch, form: Form, sent: Optional[dict], instance_uuid: str, errors: list
) -> Optional[tuple[str, int]]:
    """The entity an instance registers - its form is the entity type's reference form - or follows (any other
    form): checked against the form instead of trusted, as the mobile upload does (an unknown uuid there creates an
    entity whatever the form)."""
    if not sent:
        return None
    entity_type = EntityType.objects.filter(account=batch.account, id=sent["entity_type_id"]).first()
    if entity_type is None:
        errors.append(
            InstanceError("UNKNOWN_REFERENCE", "entity.entity_type_id", f"Unknown entity type {sent['entity_type_id']}")
        )
        return None
    entity_uuid = str(sent["uuid"]) if sent.get("uuid") else None
    key = (entity_uuid, entity_type.id)
    # by this very instance, sent again: compared with it in `_existing`
    if any(_is_of_entity(instance, *key) for instance in batch.instances_with_uuid(instance_uuid)):
        return key
    entities = (
        list(Entity.objects_include_deleted.filter(account=batch.account, entity_type=entity_type, uuid=entity_uuid))
        if entity_uuid
        else []
    )
    known = bool(entities) or key in batch.registered_entities
    if entity_type.reference_form_id == form.id:
        if known:
            errors.append(InstanceError("CONFLICT", "entity.uuid", "This entity is already registered"))
            return None
        key = (entity_uuid or str(uuid_module.uuid4()), entity_type.id)
        batch.registered_entities.add(key)
        return key
    if not known:
        errors.append(
            InstanceError(
                "UNKNOWN_REFERENCE",
                "entity.uuid",
                f"Form {form.id} isn't the registration form of {entity_type.name}: the entity must exist",
            )
        )
        return None
    if entities and all(_is_deleted(entity) for entity in entities):
        # `import_data` would save the instance as deleted
        errors.append(InstanceError("CONFLICT", "entity.uuid", "This entity is deleted: restore it first"))
        return None
    return key


def _is_deleted(entity: Entity) -> bool:
    """Merged into another one, it's that one's instances that go on."""
    while entity.deleted_at and entity.merged_to:
        entity = entity.merged_to
    return entity.deleted_at is not None


def _existing(batch: Batch, prepared: PreparedInstance, errors: list, fresh: bool = False) -> Optional[Instance]:
    """An instance sent again (a retry after a timeout) is `unchanged`; another one with its uuid is refused.
    `fresh`: read again, not from the request's lookups (under the lock, where a concurrent request may have saved it)."""
    if fresh:
        existing = list(Instance.objects.filter(uuid=prepared.uuid).order_by("id"))
    else:
        existing = batch.instances_with_uuid(prepared.uuid)
    if not existing:
        return None
    visible_ids = set(
        Instance.objects.filter_for_user(batch.user)
        .filter_on_user_projects(batch.user)
        .filter(id__in=[instance.id for instance in existing])
        .values_list("id", flat=True)
    )
    if any(instance.id not in visible_ids for instance in existing):
        # whether in another account or out of the user's org units: nothing tells which
        errors.append(InstanceError("UUID_NOT_AVAILABLE", "uuid", "This uuid can't be used"))
        return None
    instance = next((instance for instance in existing if not instance.deleted), existing[0])
    if instance.deleted:
        # "unchanged" would pass for saved
        message = f"Instance {instance.id} has this uuid and is deleted: restore it, or send another uuid"
        errors.append(InstanceError("CONFLICT", "uuid", message))
        return None
    # "unchanged" would confirm a guess of answers the user can't see: only said of what they sent themselves
    hidden = instance.created_by_id != batch.user.id and get_allowed_fields(instance.form, batch.user) is not None
    differences = [] if hidden else _differences(prepared, instance)
    if hidden or differences:
        other = f" with another {', '.join(differences)}" if differences else ""
        message = f"Instance {instance.id} has this uuid{other}: use PATCH to change it"
        errors.append(InstanceError("CONFLICT", "uuid", message))
        return None
    if prepared.entity and not prepared.entity_uuid_sent:
        # the one generated the first time
        prepared.entity = (str(instance.entity.uuid), prepared.entity[1])
    return instance


def _differences(prepared: PreparedInstance, instance: Instance) -> list[str]:
    """The fields sent with another value than the instance has. An optional one not sent isn't compared."""
    same = {
        "form_id": prepared.form.id == instance.form_id,
        "project_id": prepared.project.id == instance.project_id,
        "org_unit_id": prepared.org_unit.id == instance.org_unit_id,
        "period": prepared.period == (instance.period or None),
        "source_created_at": _same_source_created_at(prepared, instance),
        "location": _same_location(prepared, instance),
        "entity": _same_entity(prepared, instance),
        "content": _same_version(prepared, instance)
        and _same_content(prepared.content, instance.json or {})
        and not (prepared.json is not None and _has_more_answers(instance.json or {}, prepared.json)),
    }
    return [name for name, is_same in same.items() if not is_same]


def _same_source_created_at(prepared: PreparedInstance, instance: Instance) -> bool:
    if not prepared.source_created_at:
        return True
    stored = instance.source_created_at
    # saved to the second (`as_mobile_instance_data`)
    return stored is not None and int(stored.timestamp()) == int(prepared.source_created_at.timestamp())


def _same_location(prepared: PreparedInstance, instance: Instance) -> bool:
    if prepared.point is None or (instance.json or {}).get(prepared.form.location_field):
        # not sent, or replaced by the answer to the form's location question
        return True
    if instance.location is None or instance.location.coords != prepared.point.coords:
        return False
    return instance.accuracy == prepared.location.get("accuracy")


def _same_entity(prepared: PreparedInstance, instance: Instance) -> bool:
    if not prepared.entity:
        return True
    entity_uuid, entity_type_id = prepared.entity
    if not prepared.entity_uuid_sent:
        return instance.entity is not None and instance.entity.entity_type_id == entity_type_id
    return _is_of_entity(instance, entity_uuid, entity_type_id)


def _is_of_entity(instance: Instance, entity_uuid: Optional[str], entity_type_id: int) -> bool:
    """Whether it's this entity's, or the one's it was merged into (where `import_data` puts its instances)."""
    if instance.entity is None or entity_uuid is None:
        return False
    entity = Entity.objects_include_deleted.filter(
        account_id=instance.entity.account_id, entity_type_id=entity_type_id, uuid=entity_uuid
    ).first()
    while entity is not None and entity.id != instance.entity_id:
        entity = entity.merged_to if entity.deleted_at else None
    return entity is not None


def _same_version(prepared: PreparedInstance, instance: Instance) -> bool:
    if prepared.content.get("_version") is None or instance.form_version_id is None:
        return True
    return prepared.form_version.id == instance.form_version_id


def _same_content(sent: dict, stored: dict) -> bool:
    """Every value sent equals the stored one (as `mismatches` compares them); values not sent are ignored."""
    for name, value in sent.items():
        if name == "_version":
            continue
        stored_value = stored.get(name)
        if _is_repeat(value):
            if not isinstance(stored_value, list) or len(stored_value) < len(value):
                return False
            if not all(_same_content(item, stored_item) for item, stored_item in zip(value, stored_value)):
                return False
            continue
        try:
            if not same_text(to_xml_text(value), to_xml_text(stored_value)):
                return False
        except ValueError:
            return False
    return True


def _has_more_answers(stored: dict, built: dict) -> bool:
    """Whether the instance has answers, or repeat instances, that the content sent doesn't give. Compared once built:
    what the form fills in itself (defaults, calculations) is then in both, whatever its value (`now()`...)."""
    for name, value in stored.items():
        built_value = built.get(name)
        if _is_repeat(value):
            built_items = built_value if _is_repeat(built_value) else []
            if len(value) > len(built_items) or any(map(_has_more_answers, value, built_items)):
                return True
        elif value not in (None, "", []) and built_value in (None, "", []):
            return True
    return False


def _is_repeat(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(item, dict) for item in value)
