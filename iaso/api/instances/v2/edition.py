"""Patching an instance: its envelope (org unit, period) and its content, a JSON Merge Patch (RFC 7396) on the flat
content - a name sent is set, `null` clears it, a name absent is untouched; a repeat's list gives its instances by
position, `{}` leaves one as it is, a longer list adds instances (an answer in each: `{}` adds none), `null` removes one (`null` for the whole repeat: all of
them), before the answers.

`content._version` moves the instance to another version of its form: the answers of questions that version doesn't
have are dropped (`DROPPED` warnings), the questions it adds are answered as any other.

The content goes through odk_cli `edit` (as Collect reopens an instance): what depends on the answers is computed
again, and the instance must be valid afterwards: a problem it already had on a question the patch doesn't answer
(saved before its form changed...) is reported in the warnings, any other one refuses it. The org unit context (`current_ou_name`...) is injected
again, as Enketo does on an edit."""

import logging

from copy import copy
from dataclasses import dataclass, field
from typing import Any, Optional

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from hat.audit.models import INSTANCE_API, log_modification
from hat.sync.views import create_instance_file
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
    read_file,
    run_form,
    slot_conflict,
    slot_key,
    taken_slot,
    unknown_version,
)
from iaso.api.instances.views import start_validation_workflow
from iaso.models import FormVersion, Instance, OrgUnit
from iaso.models.common import ValidationWorkflowArtefactStatus
from iaso.odk.flat_content import FlatContent, dropped_answers
from iaso.odk.form_files import local_copy
from iaso.odk.instance_editor import EditProblem, edit_instance
from iaso.odk.instance_xml import NoSuchElement, UnreadableSubmission, move_to_version, remove_repeat_instances


logger = logging.getLogger(__name__)


@dataclass
class PreparedPatch:
    instance: Instance
    org_unit: Optional[OrgUnit] = None
    period: Optional[str] = None
    period_changed: bool = False
    answers_changed: bool = False
    xml: Optional[bytes] = None
    #: the content once saved: what `dry_run` shows
    json: Optional[dict] = None
    #: the files sent for its binary answers, to attach
    attachments: list[tuple[str, UploadedFile]] = field(default_factory=list)
    warnings: list[InstanceError] = field(default_factory=list)

    @property
    def changes_nothing(self) -> bool:
        return self.org_unit is None and not self.period_changed and self.xml is None


def prepare_patch(
    user: User, instance: Instance, data: dict[str, Any], files: Optional[dict[str, UploadedFile]] = None
) -> tuple[Optional[PreparedPatch], list]:
    """`data`: as validated by `InstanceV2PatchSerializer`; `files`: those sent with it, by name. The patch ready to
    save, or the problems."""
    errors: list[InstanceError] = []
    patch = PreparedPatch(instance=instance)
    form = instance.form

    if instance.deleted:
        return None, [InstanceError("INVALID", None, "This instance is deleted: it can't be changed")]
    if instance.general_validation_status == ValidationWorkflowArtefactStatus.APPROVED:
        # what was approved would change without anyone approving it: the mobile upload ignores such an edit too
        return None, [InstanceError("INVALID", None, "This instance is approved: it can't be changed")]

    expected = data.get("expected_updated_at")
    if expected is not None and expected != instance.updated_at:
        errors.append(
            InstanceError(
                "CONFLICT",
                "expected_updated_at",
                "The instance changed since: read it again",
                expected=_iso(instance),
            )
        )
        return None, errors

    if "org_unit_id" in data and data["org_unit_id"] != instance.org_unit_id:
        patch.org_unit = find_org_unit(Batch(user), form, instance.project, data["org_unit_id"], errors)
    if "period" in data:
        patch.period = data["period"] or None
        patch.period_changed = patch.period != instance.period
        check_period(form, patch.period, errors)

    if form.single_per_period and (patch.org_unit is not None or patch.period_changed) and not errors:
        org_unit_id = patch.org_unit.id if patch.org_unit else instance.org_unit_id
        period = patch.period if patch.period_changed else instance.period
        # an instance without org unit takes no slot
        if period and org_unit_id:
            lock([slot_key(form.id, org_unit_id, period)])
            # the slot it moves to: never its own
            taken = taken_slot(form, org_unit_id, period)
            if taken:
                errors.append(slot_conflict(taken, "period" if patch.period_changed else "org_unit_id"))

    content = data.get("content")
    batch = Batch(user, files or {})
    if content is None and patch.org_unit is None:
        errors += _unused_files(batch)
        return (None, errors) if errors else (patch, [])

    content = content or {}
    patch.answers_changed = bool(content)
    form_version = _form_version(instance, content.get("_version"), errors)
    if form_version is None:
        return None, errors
    moved = form_version != instance.form_version
    flat = FlatContent(form_version.get_or_save_form_descriptor())
    answers = flat.to_answers(content)
    errors += content_errors(answers.problems)
    if answers.instance_id is not None and answers.instance_id != f"uuid:{instance.uuid}":
        errors.append(
            InstanceError(
                "INVALID",
                "content.instanceID",
                "An instance's instanceID can't change",
                answer=answers.instance_id,
                expected=f"uuid:{instance.uuid}",
            )
        )
    patch.attachments = _attachments_of_patch(batch, instance, answers.attachments, errors)
    errors += _unused_files(batch)
    if errors:
        return None, errors

    if moved and answers.removed:
        return None, [
            InstanceError(
                "INVALID",
                answers.removed[0][0],
                "Move the instance to another form version and remove repeat instances in two PATCHes",
            )
        ]
    try:
        xml = read_file(instance.file)
    except (ValueError, FileNotFoundError) as error:
        # no file at all, or not in the storage any more
        logger.warning("Instance %s can't be edited: %s", instance.id, error)
        return None, [
            InstanceError("INVALID_SUBMISSION", None, "This instance's XML file is missing: it can't be edited")
        ]
    if answers.removed:
        try:
            xml = remove_repeat_instances(xml, [path for _, path in answers.removed])
        except NoSuchElement as missing:
            field_name = next(name for name, path in answers.removed if path == str(missing))
            return None, [InstanceError("INVALID", field_name, "No such repeat instance in this instance")]
        except UnreadableSubmission as error:
            return None, [_unreadable(instance, error)]
    xform = local_copy(form_version.file)
    if moved:
        with open(xform, "rb") as local:
            try:
                xml = move_to_version(xml, local.read(), form_version.version_id)
            except UnreadableSubmission as error:
                return None, [_unreadable(instance, error)]

    org_unit = patch.org_unit or instance.org_unit
    prefilled = org_unit_context(org_unit, flat.names()) if org_unit else {}
    # moved, what the version adds would pass for problems already there: the moved instance must be valid
    existing_problems: Optional[list[EditProblem]] = None if moved else []
    run, errors = run_form(
        flat,
        answers.held_back,
        form,
        lambda: edit_instance(xform, xml, answers.answers, form_csvs(form), prefilled, existing_problems),
    )
    if run is None:
        return None, errors
    if moved or patch.attachments or not flat.same_answers(instance.json, run.json):
        patch.xml = run.xml
        patch.json = run.json
    else:
        # the answers the instance has already: its content isn't written again
        patch.answers_changed = False
    patch.warnings = run.warnings
    patch.warnings += [
        InstanceError(
            p.code,
            flat.field_of(p.path),
            f"Already in the instance, left as it is: {p.message}",
            question=p.path,
            answer=p.answer,
        )
        for p in existing_problems or []
    ]
    if moved:
        patch.warnings += [
            InstanceError("DROPPED", name, "Not in this form version: the answer is dropped", answer=value)
            for name, value in dropped_answers(instance.json or {}, run.json)
        ]
    return patch, []


def _unreadable(instance: Instance, error: UnreadableSubmission) -> InstanceError:
    logger.warning("Instance %s can't be edited: %s", instance.id, error)
    return InstanceError("INVALID_SUBMISSION", None, f"This instance's XML can't be read: {error}")


def _attachments_of_patch(
    batch: Batch, instance: Instance, answered: list[tuple[str, str]], errors: list
) -> list[tuple[str, UploadedFile]]:
    """The files sent for the binary answers. An answer can name a file of the instance instead: one it has (as
    `GET` returns it); a file sent must have a name the instance's files don't, so a name never means two files."""
    if not answered:
        return []
    attached = set(instance.instancefile_set.filter(deleted=False).values_list("name", flat=True))
    new = []
    for field_name, file_name in answered:
        if file_name in batch.files and file_name in attached:
            batch.used_files.add(file_name)
            errors.append(
                InstanceError(
                    "CONFLICT",
                    field_name,
                    "The instance has a file of this name already: send this one under another name",
                    answer=file_name,
                )
            )
        elif file_name not in attached:
            new.append((field_name, file_name))
    return attachments_sent(batch, new, errors)


def _unused_files(batch: Batch) -> list[InstanceError]:
    # a typo in an answer mustn't lose a file silently
    return [InstanceError("INVALID", name, "Not the answer of any question") for name in batch.unused_files()]


def _form_version(instance: Instance, version_id: Any, errors: list) -> Optional[FormVersion]:
    """The version the patched instance is of: its own, or the one `_version` moves it to."""
    if version_id is None or str(version_id) == getattr(instance.form_version, "version_id", None):
        form_version = instance.form_version
        if form_version is None or not form_version.file:
            errors.append(InstanceError("INVALID", "content", "This instance's form version can't be edited"))
            return None
        return form_version
    form_version = FormVersion.objects.find_for_form(instance.form_id, str(version_id))
    if form_version is None or not form_version.file:
        errors.append(unknown_version(version_id))
        return None
    return form_version


def preview_patch(patch: PreparedPatch) -> Instance:
    """The instance as `save_patch` would save it, nothing saved."""
    instance = copy(patch.instance)
    if patch.org_unit is not None:
        instance.org_unit = patch.org_unit
    if patch.period_changed:
        instance.period = patch.period
    if patch.json is not None:
        instance.json = patch.json
        _follow_location_question(instance, patch.instance.json)
    return instance


def save_patch(patch: PreparedPatch, user: User) -> Instance:
    """In the caller's transaction, the instance locked (`select_for_update`). A new XML file: the previous one stays
    in the storage, as after an Enketo edit. Nothing is saved, nor logged, when nothing changes."""
    instance = patch.instance
    if patch.changes_nothing:
        return instance
    original = copy(instance)
    if patch.org_unit is not None:
        if original.is_reference_instance:
            # the reference instance of its former org unit no more
            original.unflag_reference_instance(original.org_unit)
            original.org_unit.save()
        instance.org_unit = patch.org_unit
    if patch.period_changed:
        instance.period = patch.period
    if patch.xml is not None:
        instance.file = ContentFile(patch.xml, name=f"{instance.uuid or instance.id}.xml")
        instance.get_and_save_json_of_xml(force=True, save=False, xml_content=patch.xml)
        _follow_location_question(instance, original.json)
        _delete_unnamed_files(instance, original.json)
    if patch.answers_changed:
        # as an Enketo edit: an older edit still on a phone doesn't overwrite this one, and phones download it. Not for
        # the org unit or the period alone: answers waiting on a phone would be lost, for a change they don't touch
        instance.source_updated_at = timezone.now()
    instance.last_modified_by = user
    instance.save()
    for name, attachment in patch.attachments:
        create_instance_file(instance, name, attachment)
    if patch.answers_changed:
        # as when a phone sends an instance again: what was validated or rejected isn't what it says any more
        start_validation_workflow(instance, user)
    log_modification(original, instance, INSTANCE_API, user=user)
    return instance


def _follow_location_question(instance: Instance, json_before: Optional[dict]) -> None:
    """The instance is where its form's location question says, nowhere once this answer is cleared. Not answered
    before either, the location comes from elsewhere (the phone's GPS, `location` in the `POST`): kept."""
    location_field = instance.form.location_field
    if not instance.json.get(location_field):
        if (json_before or {}).get(location_field):
            instance.location = None
            instance.accuracy = None
        return
    try:
        instance.convert_location_from_field(save=False)
    except ValueError as error:
        # as on upload (`process_instance_file`): a location question that can't be read isn't the edit's fault
        logger.exception(error)


def _delete_unnamed_files(instance: Instance, json_before: Optional[dict]) -> None:
    """The files an answer named and none does any more - replaced, cleared, of a repeat removed - are marked deleted,
    as after an Enketo edit. A file no answer named before either isn't the edit's to delete."""
    unnamed = _texts(json_before) - _texts(instance.json)
    if unnamed:
        instance.instancefile_set.filter(name__in=unnamed, deleted=False).update(
            deleted=True, updated_at=timezone.now()
        )


def _texts(content: Any) -> set[str]:
    """Every text of a flat content, the repeats' included."""
    if isinstance(content, dict):
        content = list(content.values())
    if isinstance(content, list):
        return {text for item in content for text in _texts(item)}
    return {content} if isinstance(content, str) and content else set()


def _iso(instance: Instance) -> str:
    return instance.updated_at.isoformat()
