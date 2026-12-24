"""Prepare the XML given to ODK web-forms: the form definition (create) and the existing submission (edit).

Enketo needed a per-submission form id and the Iaso instance id injected in the form; web-forms doesn't: the
signed session identifies the submission. Only the org unit "injectables" (current_ou_name, parent1_ou_id, ...)
and the form version are filled in.
"""

from __future__ import annotations

import re

from dataclasses import asdict, dataclass

from lxml import etree  # type: ignore

from iaso.enketo.enketo_xml import (
    ORG_UNIT_INJECTABLE_QUESTION_NAMES,
    build_substitutions,
    remove_constant_calculations_of_injectables,
    submission_xml_parser,
)
from iaso.models import Instance, OrgUnit
from iaso.utils.emoji import fix_emoji


def _parse(xml: bytes):
    return etree.fromstring(fix_emoji(xml.decode("utf-8")), parser=submission_xml_parser())


def _find_by_local_name(root, question_name: str):
    return root.xpath(f".//*[local-name() = '{question_name}']")


def _fill_injectables(data_root, org_unit: OrgUnit | None) -> None:
    if org_unit is None:
        return
    question_names = [name for name in ORG_UNIT_INJECTABLE_QUESTION_NAMES if _find_by_local_name(data_root, name)]
    # build_substitutions only reads instance.org_unit, an unsaved Instance is enough
    substitutions = build_substitutions(Instance(org_unit=org_unit), question_names)
    for xpath, value in substitutions.items():
        question_name = xpath.removeprefix(".//")
        _find_by_local_name(data_root, question_name)[0].text = str(value)


# ex:iaso.action.pick_ou(map='id:ou_id;name:ou_name',ou_type='ESS',limit_root='true')
# The prefix is the mobile app's (archivesBaseName: iaso, canevas, coda2bangladesh...): match on the suffix only
INTENT_PATTERN = re.compile(r"^(?:ex:)?(?P<action>[\w.]+)\s*(?:\((?P<parameters>.*)\))?\s*$", re.DOTALL)
INTENT_PARAMETER_PATTERN = re.compile(r"(\w+)\s*=\s*'([^']*)'")
PICK_ORG_UNIT_ACTION_SUFFIX = ".action.pick_ou"


@dataclass(frozen=True)
class OrgUnitPicker:
    """An intent group the mobile app fills with its org unit picker; the web-forms page shows its own picker"""

    ref: str  # /data/group/picker, without repeat positions
    action: str
    fields: dict  # what the picked org unit gives ("id", "name", "path") -> the child question that receives it
    ou_types: list
    excluded_ou_types: list

    def as_dict(self) -> dict:
        return asdict(self)


def _split_list(value: str) -> list:
    return [item.strip() for item in value.split(",") if item.strip()]


def parse_org_unit_picker(ref: str, intent: str) -> OrgUnitPicker | None:
    """None when the intent isn't an org unit picker (another external app)"""
    match = INTENT_PATTERN.match(intent.strip())
    if match is None or not match["action"].endswith(PICK_ORG_UNIT_ACTION_SUFFIX):
        return None
    parameters = dict(INTENT_PARAMETER_PATTERN.findall(match["parameters"] or ""))
    fields = dict(
        pair.split(":", 1) for pair in parameters.get("map", "").split(";") if ":" in pair and pair.split(":", 1)[1]
    )
    return OrgUnitPicker(
        ref=ref,
        action=match["action"],
        fields={key.strip(): question.strip() for key, question in fields.items()},
        ou_types=_split_list(parameters.get("ou_type", "")),
        excluded_ou_types=_split_list(parameters.get("filter_out_ou_types", "")),
    )


def descriptor_has_org_unit_picker(descriptor: dict | None) -> bool:
    """Whether a form descriptor (pyxform JSON, stored on the form version) has an org unit picker intent: no need
    to read the form XML"""
    if not descriptor:
        return False
    intent = descriptor.get("intent") or descriptor.get("control", {}).get("intent")
    if intent and parse_org_unit_picker("", intent):
        return True
    return any(descriptor_has_org_unit_picker(child) for child in descriptor.get("children", []))


def _body_elements_with(root, attribute: str):
    return root.xpath(f".//*[local-name() = 'body']//*[@{attribute}]")


def org_unit_pickers(root) -> list:
    pickers = [
        parse_org_unit_picker(group.get("ref", ""), group.get("intent"))
        for group in _body_elements_with(root, "intent")
    ]
    return [picker for picker in pickers if picker is not None]


def barcode_questions(root) -> list:
    """The barcode questions: web-forms shows them as text inputs, the page adds a scan button"""
    return [bind.get("nodeset") for bind in root.xpath(".//*[local-name() = 'bind'][@type = 'barcode']")]


def _make_picker_fields_writable(root, pickers: list) -> None:
    """web-forms renders read-only questions as notes nobody can fill: the fields the mobile app's picker fills lose
    `readonly`, the page fills them (and keeps them read-only in the browser)"""
    nodesets = {f"{picker.ref}/{question}" for picker in pickers for question in picker.fields.values()}
    for bind in root.xpath(".//*[local-name() = 'bind']"):
        if bind.get("nodeset") in nodesets:
            bind.attrib.pop("readonly", None)


@dataclass(frozen=True)
class PreparedForm:
    xml: str
    org_unit_pickers: list
    barcode_questions: list


def prepare_form_xml(form_xml: bytes, org_unit: OrgUnit | None) -> PreparedForm:
    """The form definition with the injectables as default values of its primary instance, and the questions the
    page handles itself (org unit pickers, barcodes)"""
    root = _parse(form_xml)
    pickers = org_unit_pickers(root)
    _make_picker_fields_writable(root, pickers)
    primary_instance_data = root.xpath(
        "./*[local-name() = 'head']/*[local-name() = 'model']/*[local-name() = 'instance'][not(@id)]/*"
    )[0]
    _fill_injectables(primary_instance_data, org_unit)
    remove_constant_calculations_of_injectables(root)
    return PreparedForm(
        xml=etree.tostring(root, encoding="UTF-8").decode("utf-8"),
        org_unit_pickers=pickers,
        barcode_questions=barcode_questions(root),
    )


def prefill_instance_xml(instance_xml: bytes, version_id: str, org_unit: OrgUnit | None) -> str:
    """The existing submission, migrated to the latest form version, with refreshed injectables"""
    root = _parse(instance_xml)
    root.attrib["version"] = str(version_id)
    _fill_injectables(root, org_unit)
    return etree.tostring(root, encoding="UTF-8").decode("utf-8")


def with_instance_id(submission_xml: bytes, instance_uuid: str) -> bytes:
    """The submission with meta/instanceID set to the uuid chosen before filling (the page's address)"""
    root = _parse(submission_xml)
    for instance_id in root.xpath(".//*[local-name() = 'meta']/*[local-name() = 'instanceID']"):
        instance_id.text = f"uuid:{instance_uuid}"
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True)
