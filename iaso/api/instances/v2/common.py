"""What creating and patching instances share: the problems as the API reports them, the request's caches and
files, the envelope's checks (org unit, period, one instance per slot), and running an instance through odk_cli."""

import logging
import math
import uuid as uuid_module

from collections import deque
from dataclasses import dataclass
from io import BytesIO
from types import SimpleNamespace
from typing import Any, Callable, Optional

from django.contrib.auth.models import User
from django.core.files.uploadedfile import UploadedFile
from django.db import connection

from iaso.enketo.enketo_xml import ORG_UNIT_INJECTABLE_QUESTION_NAMES, build_substitutions
from iaso.models import Form, Instance, OrgUnit, Project
from iaso.odk.flat_content import ContentProblem, FlatContent, HeldBack
from iaso.odk.form_files import local_copy
from iaso.odk.instance_editor import InstanceEditError, InstanceEditorBusy, InstanceEditorUnavailable
from iaso.periods import detect


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InstanceError:
    """One problem of an instance. `field`: where in the input (`org_unit_id`, `content.child[2].age`); `question`:
    the XForm path, for content problems found by odk_cli."""

    code: str
    field: Optional[str]
    message: str
    question: Optional[str] = None
    answer: Optional[str] = None
    expected: Optional[str] = None

    def as_json(self) -> dict[str, Any]:
        return {key: value for key, value in self.__dict__.items() if value is not None or key == "field"}


def unstorable_values(body: Any) -> dict[str, str]:
    """What is valid JSON but Postgres can't store: a NUL character, half a surrogate pair, a number too large for a
    float (`1e999`, read as infinity). The problem by path; a name at fault is reported on the object it's in."""
    problems = {}
    # a queue, not a recursion: the body may be nested deeper than Python's stack allows
    to_check = deque([("", body)])
    while to_check:
        path, value = to_check.popleft()
        if isinstance(value, str) and not _is_storable_text(value):
            problems[path] = "Null characters and lone surrogates are not allowed."
        elif isinstance(value, float) and not math.isfinite(value):
            problems[path] = "A valid number is required."
        elif isinstance(value, dict):
            for name, item in value.items():
                if _is_storable_text(name):
                    to_check.append((f"{path}.{name}" if path else name, item))
                else:
                    problems[path] = "Null characters and lone surrogates are not allowed in names."
        elif isinstance(value, list):
            for index, item in enumerate(value):
                # as the other errors: the serializer's on `instances.0`, the content's on `content.child[1]`
                to_check.append((f"{path}.{index}" if path == "instances" else f"{path}[{index + 1}]", item))
    return problems


def _is_storable_text(text: str) -> bool:
    return "\0" not in text and not any("\ud800" <= character <= "\udfff" for character in text)


class Batch:
    """What the instances of one request share: the user, lookups done once, the uuids and the attached files
    already used."""

    def __init__(self, user: User, files: Optional[dict[str, UploadedFile]] = None):
        self.user = user
        self.account = user.iaso_profile.account
        self.form_versions_cache: dict = {}
        self.uuids: set[str] = set()
        #: the instances with the uuids the request sends, looked up at once (`prefetch_instances`)
        self._instances_by_uuid: dict[str, list[Instance]] = {}
        #: the request's files, by part name: `<ref>/<answer>`, or the answer alone
        self.files = files or {}
        self.used_files: set[str] = set()
        self.refs: set[str] = set()
        #: (form id, org unit id, period) of this request's instances of `single_per_period` forms
        self.slots: set[tuple[int, int, str]] = set()
        #: the project of the first instance checked: the audit's app id
        self.project: Optional[Project] = None
        #: (uuid, entity type id) of the entities registered by this request's instances
        self.registered_entities: set[tuple[str, int]] = set()
        self._cache: dict = {}

    def cached(self, key: tuple, compute: Callable[[], Any]) -> Any:
        """A lookup done once per request: the instances of a batch mostly share a form, a project, a version."""
        if key not in self._cache:
            self._cache[key] = compute()
        return self._cache[key]

    def prefetch_instances(self, uuids: list[str]) -> None:
        """The instances with these uuids, in one query instead of one per instance."""
        uuids = {uuid for uuid in uuids if uuid}
        self._instances_by_uuid.update({uuid: [] for uuid in uuids})
        for instance in Instance.objects.filter(uuid__in=uuids).order_by("id"):
            self._instances_by_uuid[instance.uuid].append(instance)

    def new_uuid(self) -> str:
        """A uuid for an instance sent without any: no instance can have it yet, nothing to look up."""
        uuid = str(uuid_module.uuid4())
        self._instances_by_uuid[uuid] = []
        return uuid

    def instances_with_uuid(self, uuid: str) -> list[Instance]:
        """Oldest first. A uuid not prefetched is looked up: one made for an instance sent without any, or missed."""
        if uuid not in self._instances_by_uuid:
            self._instances_by_uuid[uuid] = list(Instance.objects.filter(uuid=uuid).order_by("id"))
        return self._instances_by_uuid[uuid]

    def unused_files(self) -> list[str]:
        return sorted(set(self.files) - self.used_files)


@dataclass(frozen=True)
class FormRun:
    """odk_cli's instance, checked: its XML, the content read from it, and the warnings (computed values sent that
    can't be compared)."""

    xml: bytes
    json: dict[str, Any]
    warnings: list[InstanceError]


def run_form(
    flat: FlatContent,
    held_back: list[HeldBack],
    form: Form,
    run: Callable[[], bytes],
    form_versions_cache: Optional[dict] = None,
) -> tuple[Optional[FormRun], list[InstanceError]]:
    """`run`: odk_cli on the answers (`new_instance` or `edit_instance`). Its refusal is the instance's errors; the
    computed values the client sent are compared with odk_cli's: refused when they differ, warnings when volatile."""
    try:
        xml = run()
    except InstanceEditError as refusal:
        return None, [
            InstanceError(p.code, flat.field_of(p.path), p.message, question=p.path, answer=p.answer)
            for p in refusal.problems
        ]
    computed = Instance(form=form).xml_file_to_json(BytesIO(xml), form_versions_cache)
    refused, ignored = flat.mismatches(held_back, computed)
    if refused:
        return None, content_errors(refused)
    return FormRun(xml=xml, json=computed, warnings=content_errors(ignored)), []


def not_checked(failure: InstanceEditorUnavailable) -> InstanceError:
    """odk_cli couldn't check the instance: a 400 all the same, as a 5xx makes a load balancer take the server for
    unhealthy. Logged as a warning, not an error: it would reach Sentry for every instance of a form odk_cli fails on."""
    if isinstance(failure, InstanceEditorBusy):
        logger.warning("Instance not checked: %s", failure)
        return InstanceError("NOT_CHECKED", None, "The server is busy: send it again later")
    logger.warning("Instance not checked: %s", failure)
    return InstanceError("NOT_CHECKED", None, "This instance can't be checked with this form")


def content_errors(problems: list[ContentProblem]) -> list[InstanceError]:
    return [InstanceError(p.code, p.field, p.message, answer=p.answer, expected=p.expected) for p in problems]


def unknown_version(version_id: Any) -> InstanceError:
    return InstanceError(
        "UNKNOWN_REFERENCE", "content._version", "No such version of this form", answer=str(version_id)
    )


def attachments_sent(
    batch: Batch, answered: list[tuple[str, str]], errors: list, ref: Optional[str] = None
) -> list[tuple[str, UploadedFile]]:
    """The files the binary answers name, (name, file): each one sent, and used by one answer only.

    A file's part is named `<ref>/<name>` - several instances of a request can each have their `photo.jpg` - or
    `<name>` alone, when no other instance has a file of that name."""
    attachments = []
    for field_name, file_name in answered:
        part = f"{ref}/{file_name}"
        if ref is None or part not in batch.files:
            part = file_name
        if part not in batch.files:
            errors.append(
                InstanceError(
                    "MISSING_ATTACHMENT",
                    field_name,
                    f"No file of this name in the request: a part named {ref}/{file_name} or {file_name}"
                    if ref is not None
                    else "No file of this name in the request",
                    answer=file_name,
                )
            )
        elif part in batch.used_files:
            errors.append(
                InstanceError("INVALID", field_name, "This file is already used by another answer", answer=file_name)
            )
        else:
            batch.used_files.add(part)
            attachments.append((file_name, batch.files[part]))
    return attachments


def find_org_unit(
    batch: Batch, form: Form, project: Optional[Project], org_unit_id: int, errors: list
) -> Optional[OrgUnit]:
    # once per request: its instances are mostly for a few org units
    org_unit = batch.cached(
        ("org_unit", getattr(project, "id", None), org_unit_id),
        lambda: OrgUnit.objects.filter_for_user_and_project(batch.user, project)
        .filter(id=org_unit_id)
        .select_related("org_unit_type", "parent")
        .first(),
    )
    if org_unit is None:
        errors.append(InstanceError("UNKNOWN_REFERENCE", "org_unit_id", f"Unknown org unit {org_unit_id}"))
        return None
    form_type_ids = batch.cached(
        ("org_unit_types", form.id), lambda: set(form.org_unit_types.values_list("id", flat=True))
    )
    if org_unit.org_unit_type_id not in form_type_ids:
        errors.append(InstanceError("INVALID", "org_unit_id", f"Form {form.id} isn't filled for this org unit's type"))
    return org_unit


def check_period(form: Form, period: Optional[str], errors: list) -> None:
    if not form.period_type:
        if period:
            errors.append(InstanceError("INVALID", "period", f"Form {form.id} has no period"))
        return
    if not period:
        errors.append(InstanceError("INVALID", "period", f"Form {form.id} needs a {form.period_type} period"))
        return
    try:
        period_type = detect(period)
    except ValueError:
        period_type = None
    if period_type != form.period_type:
        errors.append(InstanceError("INVALID", "period", f"Not a {form.period_type} period", answer=period))


def lock(keys: list[str]) -> None:
    """Transaction-scoped advisory locks, in a fixed order: two requests locking the same keys can't wait on each
    other."""
    if not keys:
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(key)) FROM unnest(%s::text[]) AS key ORDER BY key",
            [sorted(set(keys))],
        )


def slot_key(form_id: int, org_unit_id: int, period: str) -> str:
    return f"instance_slot:{form_id}:{org_unit_id}:{period}"


def taken_slot(form: Form, org_unit_id: int, period: str, exclude_uuid: Optional[str] = None) -> Optional[int]:
    """The instance of a `single_per_period` form (one per org unit and period) already in this slot, if any."""
    others = Instance.objects.filter(form=form, org_unit_id=org_unit_id, period=period).exclude(deleted=True)
    if exclude_uuid:
        others = others.exclude(uuid=exclude_uuid)
    return others.order_by("id").values_list("id", flat=True).first()


def slot_conflict(instance_id: int, field_name: str = "period") -> InstanceError:
    return InstanceError(
        "CONFLICT",
        field_name,
        f"Instance {instance_id} has this org unit and period, the form takes one per period: use PATCH to change it",
    )


def org_unit_context(org_unit: OrgUnit, form_names: set) -> dict[str, str]:
    """The org unit context Enketo injects (`current_ou_name`, `parent1_ou_id`...), for the questions the form has."""
    names = [name for name in ORG_UNIT_INJECTABLE_QUESTION_NAMES if name in form_names]
    if not names:
        return {}
    substitutions = build_substitutions(SimpleNamespace(org_unit=org_unit), names)
    return {key.removeprefix(".//"): "" if value is None else str(value) for key, value in substitutions.items()}


def form_csvs(form: Form) -> dict[str, str]:
    """The paths of local copies of the form's CSV attachments, for `pulldata()`: by the name it takes, the file's
    without `.csv` (`pulldata('districts', ...)` reads `districts.csv`, as in Collect)."""
    return {
        attachment.name[: -len(".csv")]: local_copy(attachment.file)
        for attachment in form.attachments.filter(name__iendswith=".csv").order_by("id")
    }


def read_file(file) -> bytes:
    file.open("rb")
    try:
        return file.read()
    finally:
        file.close()
