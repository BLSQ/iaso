"""Save a submission posted by the ODK web-forms page (the equivalent of /api/enketo/submission)."""

from __future__ import annotations

import logging

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone
from lxml import etree  # type: ignore

from hat.audit.models import INSTANCE_API, log_modification
from hat.sync.views import create_instance_file
from iaso.enketo.enketo_xml import submission_xml_parser
from iaso.models import Form, Instance
from iaso.webforms.session import WebFormSession
from iaso.webforms.xml import with_instance_id


logger = logging.getLogger(__name__)

INSTANCE_FILE_FIELD = "xml_submission_file"


class SubmissionConflict(Exception):
    pass


def instance_uuid_from_xml(xml: bytes) -> str:
    root = etree.fromstring(xml, parser=submission_xml_parser())
    instance_ids = root.xpath(".//*[local-name() = 'meta']/*[local-name() = 'instanceID']/text()")
    return instance_ids[0].removeprefix("uuid:") if instance_ids else ""


def _convert_xml(instance: Instance, xml: bytes) -> None:
    instance.json = {}
    instance.get_and_save_json_of_xml(save=False, xml_content=xml)
    try:
        instance.convert_location_from_field(save=False)
        instance.convert_device(save=False)
        instance.convert_correlation(save=False)
    except ValueError:
        logger.exception("Could not convert the web-forms submission %s", instance.uuid)


def _replace_attachments(instance: Instance, files: dict[str, UploadedFile], xml_values: set[str]) -> None:
    """New attachments are added; previous ones no longer referenced by the XML are soft-deleted"""
    for file_name, file in files.items():
        create_instance_file(instance, file_name, file)
    instance.instancefile_set.exclude(name__in=xml_values).exclude(name__in=files.keys()).update(deleted=True)


def _xml_values(xml: bytes) -> set[str]:
    root = etree.fromstring(xml, parser=submission_xml_parser())
    return {text.strip() for text in root.itertext() if text.strip()}


@transaction.atomic
def save_submission(session: WebFormSession, xml_file: UploadedFile, files: dict[str, UploadedFile]) -> Instance:
    user: User | None = User.objects.filter(id=session.user_id).first() if session.user_id else None
    xml = xml_file.read()
    xml_file.seek(0)
    now = timezone.now()

    if session.is_edit:
        instance = Instance.non_deleted_objects.select_for_update().get(id=session.instance_id)
        original = Instance.objects.get(id=session.instance_id)
        if user:
            instance.last_modified_by = user
        instance.to_export = session.to_export
    else:
        # one create at a time per form, so two sends of the same submission (double click, network retry) or two
        # users on the same org unit and period can't both pass the checks below
        form = Form.objects.select_for_update().get(id=session.form_id)
        uuid = session.instance_uuid or instance_uuid_from_xml(xml)
        if uuid and Instance.objects.filter(uuid=uuid).exists():
            raise SubmissionConflict("This submission was already sent")
        if form.single_per_period and (
            Instance.non_deleted_objects.filter(form=form, org_unit_id=session.org_unit_id, period=session.period)
            .exclude(file="")
            .exists()
        ):
            raise SubmissionConflict("A submission already exists for this org unit and period")
        if session.instance_uuid:
            xml = with_instance_id(xml, uuid)
            xml_file = ContentFile(xml, name=f"{uuid}.xml")
        original = None
        instance = Instance(
            form=form,
            name=form.name,
            uuid=uuid,
            file_name=f"{uuid}.xml",
            org_unit_id=session.org_unit_id,
            period=session.period,
            project_id=session.project_id,
            created_by=user,
            last_modified_by=user,
            source_created_at=now,
            to_export=session.to_export,
        )

    instance.file = xml_file
    instance.source_updated_at = now
    instance.save()  # the file must be stored before the json conversion on S3
    _convert_xml(instance, xml)
    instance.save()
    _replace_attachments(instance, files, _xml_values(xml))
    log_modification(original, instance, source=INSTANCE_API, user=user)
    return instance
