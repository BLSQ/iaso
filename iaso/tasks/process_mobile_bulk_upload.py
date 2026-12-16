"""
This task will process a .zip file containing a "bulk upload" from the mobile app.
Instead of uploading the new org units, instances and form submissions individually,
this .zip file contains all of these resources, hereby reducing the number of
API calls that need to be done by the mobile app.

This processing creates a record in the `APIImport` table for future reference,
and it's executed in a database transaction to avoid data loss.
"""

import json
import logging
import ntpath
import os
import time
import uuid
import zipfile

from collections import defaultdict
from copy import copy
from traceback import format_exc

from django.core.files import File
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from beanstalk_worker import task_decorator
from beanstalk_worker.throttle import Throttle
from hat.api.export_utils import timestamp_to_utc_datetime
from hat.api_import.models import APIImport
from hat.audit.models import BULK_UPLOAD, Modification, log_modification
from hat.sync.views import create_instance_file, process_instance_file
from iaso.api.instances.import_cache import InstanceImportCache
from iaso.api.instances.views import import_data as import_instances
from iaso.api.org_unit_change_requests.serializers import OrgUnitChangeRequestWriteSerializer
from iaso.api.org_units.utils import import_org_units
from iaso.api.stocks.utils import import_stock_ledger_items
from iaso.api.storage import import_storage_logs
from iaso.models import Entity, Form, Instance, OrgUnit, Project, Task
from iaso.plugins import is_trypelim_plugin_active


INSTANCES_JSON = "instances.json"
ORG_UNITS_JSON = "orgUnits.json"
STORAGE_LOGS_JSON = "storageLogs.json"
CHANGE_REQUESTS_JSON = "changeRequests.json"
STOCK_LEDGER_ITEMS_JSON = "stockLedgerItems.json"
# Audit rows are inserted in chunks: their past/new values hold each instance's whole json
MODIFICATIONS_BATCH_SIZE = 500

logger = logging.getLogger(__name__)


def log_progress(task: Task, progress: int, message: str) -> None:
    logger.info(message)
    task.report_progress_and_stop_if_killed(progress_value=progress, progress_message=message, end_value=100)


@task_decorator(
    task_name="process_mobile_bulk_upload",
    # Unlimited (global, per account and per user) until set on the Task throttles admin page
    throttle=Throttle(),
)
def process_mobile_bulk_upload(api_import_id, project_id, task=None):
    start_date = timezone.now()
    start_time = time.time()
    the_task: Task = task
    the_task.report_progress_and_stop_if_killed(
        progress_value=0,
        progress_message=_("Starting"),
        end_value=100,
    )
    api_import = APIImport.objects.get(id=api_import_id)
    user = api_import.user

    try:
        project = Project.objects.get(id=project_id)
        stats = {"new_org_units": 0, "new_instances": 0, "new_instance_files": 0, "new_change_requests": 0}
        created_objects_ids = defaultdict(list)

        with zipfile.ZipFile(api_import.file, "r") as zip_ref:
            with transaction.atomic():
                if ORG_UNITS_JSON in zip_ref.namelist():
                    log_progress(the_task, 0, "Importing OrgUnits")
                    org_units_data = read_json_file_from_zip(zip_ref, ORG_UNITS_JSON)
                    new_org_units = import_org_units(org_units_data, user, project.app_id)
                    if is_trypelim_plugin_active():
                        # Trypelim-specific
                        for ou in new_org_units:
                            if ou.location:
                                ou.validation_status = OrgUnit.VALIDATION_VALID
                                ou.save()
                    stats["new_org_units"] = len(new_org_units)
                else:
                    log_progress(the_task, 0, f"The file {ORG_UNITS_JSON} does not exist in the zip file.")

            with transaction.atomic():
                if INSTANCES_JSON in zip_ref.namelist():
                    log_progress(the_task, 20, "Processing forms and files")
                    instances_data = read_json_file_from_zip(zip_ref, INSTANCES_JSON)
                    # Shared with `import_instances`, which adds the instances it creates: below, both new and
                    # pre-existing instances are reused from it instead of being re-queried by uuid. Except for
                    # duplicated uuids: `import_data` returns (or skips) them without checking for duplicates, and
                    # `.get()` fails the import on duplicates instead of silently picking one.
                    cache = InstanceImportCache([d["id"] for d in instances_data])
                    import_instances(instances_data, user, project.app_id, api_import=api_import, cache=cache)
                    new_instance_files = []
                    dirs = get_directory_handlers(zip_ref)
                    # One INSERT per chunk of audit rows instead of one per instance
                    modifications = []

                    for instance_data in instances_data:
                        uuid = instance_data["id"]
                        instance = cache.instance(uuid) or Instance.objects.get(uuid=uuid)
                        original = copy(instance)
                        instance = process_instance_xml(instance, instance_data, zip_ref, user, cache.form_versions)
                        if instance is None:
                            continue
                        stats["new_instances"] += 1
                        if uuid in dirs:
                            new_instance_files += process_instance_attachments(zip_ref, dirs[uuid], instance)
                        created_objects_ids["instance"].append(instance.id)
                        modifications.append(
                            log_modification(v1=original, v2=instance, source=BULK_UPLOAD, user=user, save=False)
                        )
                    Modification.objects.bulk_create(modifications, batch_size=MODIFICATIONS_BATCH_SIZE)

                    duplicated_count = duplicate_instance_files(new_instance_files)
                    stats["new_instance_files"] = len(new_instance_files) + duplicated_count
                    if is_trypelim_plugin_active():
                        # Trypelim-specific
                        process_population_instances(instances_data)
                else:
                    log_progress(the_task, 20, f"The file {INSTANCES_JSON} does not exist in the zip file.")

            with transaction.atomic():
                if STORAGE_LOGS_JSON in zip_ref.namelist():
                    log_progress(the_task, 40, "Processing storage logs")
                    storage_logs_data = read_json_file_from_zip(zip_ref, STORAGE_LOGS_JSON)
                    import_storage_logs(storage_logs_data, user)

            with transaction.atomic():
                if STOCK_LEDGER_ITEMS_JSON in zip_ref.namelist():
                    log_progress(the_task, 60, "Processing stock ledger items")
                    stock_ledger_items_data = read_json_file_from_zip(zip_ref, STOCK_LEDGER_ITEMS_JSON)
                    import_stock_ledger_items(user, project.app_id, stock_ledger_items_data)

            with transaction.atomic():
                if CHANGE_REQUESTS_JSON in zip_ref.namelist():
                    log_progress(the_task, 80, "Processing change requests")
                    change_requests_data = read_json_file_from_zip(zip_ref, CHANGE_REQUESTS_JSON)
                    for change_request in change_requests_data:
                        serializer = OrgUnitChangeRequestWriteSerializer(data=change_request)
                        serializer.is_valid()
                        # TODO: Figure out how to handle permissions in bulk upload
                        # org_unit_to_change = serializer.validated_data["org_unit"]
                        # self.has_org_unit_permission(org_unit_to_change)
                        serializer.validated_data["created_by"] = user
                        serializer.save()
                        stats["new_change_requests"] += 1
    except Project.DoesNotExist as e:
        logger.exception(f"No Project found with id {project_id}! Rolling back import that failed:{e!s}")
        api_import.has_problem = True
        api_import.exception = format_exc()
        api_import.save()
        raise e
    except Exception as e:
        logger.exception("Exception! Rolling back import that failed: " + str(e))
        api_import.has_problem = True
        api_import.exception = format_exc()
        api_import.save()
        raise e

    api_import.has_problem = False
    api_import.exception = ""
    api_import.save()
    message = result_message(user, project, start_date, start_time, stats)

    if is_trypelim_plugin_active():
        from plugins.trypelim.import_export.bulk_upload import notify_coordinations, positive_instance_qs

        # Trypelim-specific
        # Trigger a task to notify relevant coordinations of confirmed cases
        if instance_ids := created_objects_ids["instance"]:
            confirmations = positive_instance_qs(Instance.objects).filter(id__in=instance_ids).only("id", "entity_id")

            novel_confirmation_ids = []
            for conf in confirmations:
                if not conf.entity_id:
                    novel_confirmation_ids.append(conf.id)
                    continue

                # Check if this entity has any prior positive confirmation
                # Keep in mind that the older submissions from patient history are often
                # re-uploaded by the mobile app along with the new submissions
                has_prior_conf = (
                    positive_instance_qs(Instance.objects)
                    .filter(entity_id=conf.entity_id)
                    .filter(created_at__lt=api_import.created_at)
                    .exists()
                )

                if not has_prior_conf:
                    novel_confirmation_ids.append(conf.id)

            logger.info(f"Bulk upload id={api_import_id} imported {len(novel_confirmation_ids)} confirmations.")
            if novel_confirmation_ids and user:
                notify_coordinations(user, novel_confirmation_ids)

            # Add confirmation stats to the task message
            message += f"Number of imported positive confirmation tests: {len(novel_confirmation_ids)}\n"

    the_task.report_success_with_result(message=message)


def read_json_file_from_zip(zip_ref, filename):
    with zip_ref.open(filename) as file:
        return json.load(file)


def get_directory_handlers(zip_ref):
    """
    Map each top-level directory of the zip (one per instance uuid) to the names of the files
    directly inside it. Built from a single pass over `namelist()`: listing each directory with
    `zipfile.Path.iterdir()` instead scans every entry of the zip, i.e. O(instances²) per upload.
    """
    result = {}
    for name in zip_ref.namelist():
        directory, separator, rest = name.partition("/")
        if not separator:  # top-level file, e.g. instances.json
            continue
        entry_names = result.setdefault(directory, [])
        if rest and "/" not in rest:  # skip the directory entry itself ("<uuid>/") and nested paths
            entry_names.append(name)
    return result


def process_instance_xml(instance: Instance, instance_data, zip_ref, user, form_versions_cache=None):
    uuid = instance.uuid
    filename = ntpath.basename(instance_data.get("file", None))
    logger.info(f"Processing instance {instance.uuid}")
    entry_name = os.path.join(uuid, filename)
    # Read once and reuse the bytes for both the storage upload and the xml -> json parsing, instead
    # of parsing a copy downloaded back from storage right after uploading it. As a `ContentFile`,
    # the file's size is also known upfront: `SizedFileField` doesn't have to decompress the whole
    # entry a first time just to measure it. Same name as the zip entry, as `File(zip_ext_file)`
    # had, so the stored path doesn't change.
    try:
        xml_content = zip_ref.read(entry_name)
    except KeyError:
        # Handle files referenced in the manifest but missing from the zip file.
        # refs: SLEEP-1634
        logger.error("File %s for instance %s missing from the zip archive", filename, uuid)
        if not instance.file or not instance.json:
            # Clean up the Instance and soft-delete the Entity referencing it as its attributes.
            try:
                entity = instance.attributes
                entity.attributes = None
                entity.deleted_at = timezone.now()
                entity.save()
            except Entity.DoesNotExist:
                pass

            instance.delete()
        return None

    file = ContentFile(xml_content, name=entry_name)
    if not instance.file or not instance.json:  # new instance
        instance = process_instance_file(
            instance, file, user, xml_content=xml_content, form_versions_cache=form_versions_cache
        )
    else:
        instance = update_instance_file_if_needed(
            instance,
            instance_data.get("updated_at", None),
            file,
            user,
            xml_content=xml_content,
            form_versions_cache=form_versions_cache,
        )

    return instance


def update_instance_file_if_needed(
    instance, incoming_updated_at, file, user, xml_content=None, form_versions_cache=None
):
    incoming_updated_at = incoming_updated_at and timestamp_to_utc_datetime(int(incoming_updated_at))
    if incoming_updated_at and incoming_updated_at > instance.source_updated_at:
        logger.info(
            "\tUpdating instance %s (from timestamp %s to %s)",
            instance.uuid,
            str(instance.source_updated_at),
            str(incoming_updated_at),
        )
        instance.file = file
        instance.last_modified_by = user
        instance.source_updated_at = incoming_updated_at
        instance.save()
        instance.get_and_save_json_of_xml(
            force=True, tries=8, xml_content=xml_content, form_versions_cache=form_versions_cache
        )
        update_merged_entity_ref_form_if_needed(
            instance, incoming_updated_at, file, user, xml_content=xml_content, form_versions_cache=form_versions_cache
        )
    else:
        logger.info(
            "\tSkipping instance %s (current timestamp %s, incoming %s)",
            instance.uuid,
            str(instance.source_updated_at),
            str(incoming_updated_at),
        )

    return instance


def update_merged_entity_ref_form_if_needed(
    instance, incoming_updated_at, file, user, xml_content=None, form_versions_cache=None
):
    """
    If the form being updated is attached to an entity that's soft deleted because
    of a merge, then we also update the ref form on the "final" merged entity
    IF the incoming timestamp is more recent.
    """
    entity = instance.entity

    if entity is None:
        return

    is_soft_deleted_merged_entity = entity.deleted_at and entity.merged_to
    if not is_soft_deleted_merged_entity:
        return

    active_entity = entity.merged_to
    while active_entity.deleted_at and active_entity.merged_to:
        active_entity = active_entity.merged_to

    if entity.attributes == instance and incoming_updated_at > active_entity.attributes.source_updated_at:
        instance_to_update = active_entity.attributes
        logger.info(
            "\tUpdating instance %s (from timestamp %s to %s) (merged entity)",
            instance_to_update.uuid,
            str(instance_to_update.source_updated_at),
            str(incoming_updated_at),
        )
        instance_to_update.file = file
        instance_to_update.last_modified_by = user
        instance_to_update.source_updated_at = incoming_updated_at
        instance_to_update.save()
        instance_to_update.get_and_save_json_of_xml(
            force=True, tries=8, xml_content=xml_content, form_versions_cache=form_versions_cache
        )


# Create form attachments for all non-XML files in the form's directory
def process_instance_attachments(zip_ref, entry_names, instance):
    instance_files = []
    for entry_name in entry_names:
        file_name = entry_name.rpartition("/")[2]
        if not file_name.endswith(".xml"):
            with zip_ref.open(entry_name, "r") as f:
                logger.info(f"\tProcessing attachment {file_name}")
                fi = create_instance_file(instance, file_name, File(f))
                instance_files.append(fi)

    return instance_files


# Trypelim-specific
def duplicate_instance_files(new_instance_files):
    count = 0
    for instance_file in new_instance_files:
        if instance_file.instance.json.get("serie_id"):
            serie_id = instance_file.instance.json["serie_id"]
            for i in Instance.objects.filter(json__contains={"serie_id": serie_id}).exclude(
                id=instance_file.instance_id,
            ):
                instance_file.pk = None  # trick to duplicate model
                instance_file.instance = i
                instance_file.save()
                logger.info(f"\tDuplicated attachment {instance_file.name}")
                count += 1

    return count


# Trypelim-specific
# For all the new "Population" form instances: update the extra_fields on the
# org unit for the **newest** population form instance.
def process_population_instances(instances_data):
    from plugins.trypelim.common.form_utils import get_population_form, get_population_instances

    try:
        pop_form = get_population_form()
    except Form.DoesNotExist:
        return
    for instance_metadata in instances_data:
        if instance_metadata["formId"] == str(pop_form.id):
            org_unit_id = instance_metadata["orgUnitId"]
            if is_uuid(org_unit_id):
                org_unit = OrgUnit.objects.get(uuid=org_unit_id)
            else:
                org_unit = OrgUnit.objects.get(pk=org_unit_id)

            newest_population_instance = (
                get_population_instances().filter(org_unit=org_unit).order_by("-source_created_at").first()
            )
            if newest_population_instance:
                new_pop = int(newest_population_instance.json["population"])
                org_unit.set_extra_fields({"population": new_pop})
                logger.info(f"\tSet population on {org_unit.name} ({org_unit.id}) to {new_pop}")
            else:
                logger.warning(f"No population form instance found for org unit {org_unit_id}")


def is_uuid(string):
    try:
        uuid.UUID(string)
    except ValueError:
        return False
    return True


def result_message(user, project, start_date, start_time, stats):
    if user:
        msg = f"Mobile bulk import successful for user {user.username} and project {project.name}."
    else:
        msg = f"Mobile bulk import successful for project {project.name}."

    msg += f"""
Started: {start_date!s}, time spent: {time.time() - start_time} sec

Number of imported org units: {stats["new_org_units"]}
Number of imported form submissions: {stats["new_instances"]}
Number of imported submission attachments: {stats["new_instance_files"]}
Number of imported org unit change requests: {stats["new_change_requests"]}
"""

    return msg
