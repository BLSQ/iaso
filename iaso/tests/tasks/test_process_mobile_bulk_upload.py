import datetime
import io
import json
import os
import uuid
import zipfile

from unittest import mock, skipIf

import pytz

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from beanstalk_worker.services import TestTaskService
from hat.api_import.models import APIImport
from hat.audit.models import BULK_UPLOAD, Modification
from iaso import models as m
from iaso.api.deduplication.entity_duplicate import merge_entities
from iaso.models.common import ValidationWorkflowArtefactStatus
from iaso.models.forms import CR_MODE_IF_REFERENCE_FORM
from iaso.models.instances import instance_file_upload_to, instance_upload_to
from iaso.models.stocks import StockImpacts
from iaso.plugins import is_trypelim_plugin_active
from iaso.tasks.process_mobile_bulk_upload import (
    get_directory_handlers,
    process_instance_attachments,
    process_mobile_bulk_upload,
)
from iaso.tests.utils.query_profiler import QueryProfiler


CATT_TABLET_DIR = "catt_one_test_with_image"
LABO_TABLET_DIR = "labo_update_registration_form"
DISASI_ONLY_TABLET_DIR = "disasi_only"

DISASI_MAKULO_REGISTRATION = "3f0ed68e-bfcf-4395-a2a5-a5821390ae1b"
DISASI_MAKULO_CATT = "a5362052-408f-44f8-8abc-2a520c01ea10"
PATRICE_AKAMBU_REGISTRATION = "90619ebe-4aa5-4eca-ae66-bf989bfb1539"
PATRICE_AKAMBU_CATT = "f55b0eff-b353-49ea-93b9-0257b6b807c4"

CORRECT_FILES_FOR_ZIP = [
    DISASI_MAKULO_REGISTRATION,
    DISASI_MAKULO_CATT,
    PATRICE_AKAMBU_REGISTRATION,
    PATRICE_AKAMBU_CATT,
    "instances.json",
    "orgUnits.json",
]
CORRECT_FILES_FOR_DISASI_ONLY_ZIP = [
    DISASI_MAKULO_REGISTRATION,
    DISASI_MAKULO_CATT,
    "instances.json",
    "orgUnits.json",
]

DEFAULT_CREATED_AT = datetime.datetime(2024, 4, 1, 0, 0, 5, tzinfo=pytz.UTC)
# When the scale zips' registrations were last updated on the device (their `updated_at`, 1712326150.005)
SCALE_REGISTRATION_UPDATED_AT = datetime.datetime(2024, 4, 5, 14, 9, 10, 5000, tzinfo=pytz.UTC)
DEFAULT_CREATED_AT_STR = "2024-04-01"
# A submission XML, for the zips built by the tests
SUBMISSION_XML = "iaso/fixtures/instance_form_1_1.xml"

DISASI_MAKULO_INSTANCE_FILE_NAME = (
    "a5362052-408f-44f8-8abc-2a520c01ea10/16_12_127775b2-06a2-4ae6-b2bd-cf64143a9dfe_2024-04-05_16-09-42.xml"
)
DISASI_MAKULO_INSTANCE_ATTACHMENT_NAME = "a5362052-408f-44f8-8abc-2a520c01ea10/1712326156339.webp"


def zip_fixture_dir(subdir=""):
    return f"iaso/tests/fixtures/mobile_bulk_uploads/{subdir}"


def add_to_zip(zipf, directory, subset):
    for root, _dirs, files in os.walk(directory):
        for file in files:
            file_path = os.path.join(root, file)
            relative_path = os.path.relpath(file_path, directory)
            dir_path = os.path.dirname(relative_path)
            if relative_path in subset or any(dir_path.startswith(path) for path in subset):
                zipf.write(file_path, relative_path)


def save_file_to_api_import(api_import, file_path):
    assert os.path.exists(file_path)
    with open(file_path, "rb") as f:
        api_import.file = File(f, name=os.path.basename(file_path))
        api_import.save()


def create_entity_with_registration(
    self,
    name,
    uuid,
    creation_timestamp=DEFAULT_CREATED_AT,
    deleted=False,
):
    entity = m.Entity.objects.create(
        name=name,
        uuid=uuid,
        entity_type=self.default_entity_type,
        account=m.Account.objects.first(),
    )
    if deleted:
        entity.deleted_at = timezone.now()

    with open("iaso/fixtures/instance_form_1_1.xml", "rb") as form_instance_file:
        instance = m.Instance.objects.create(
            uuid=uuid,
            entity=entity,
            form=self.form_registration,
            deleted=deleted,
            file=File(form_instance_file),
            json={"some": "thing"},
            source_created_at=creation_timestamp,
            source_updated_at=creation_timestamp,
        )
    entity.attributes = instance
    entity.save()

    return entity


def instance_state(instance_uuid):
    """
    What the tests check of the instance `instance_uuid`, as a dict (None if there is none): compared in one
    assertion, a failure shows every field that differs.
    """
    instance = m.Instance.objects.filter(uuid=instance_uuid).first()
    if instance is None:
        return None
    return {
        "id": instance.id,
        "entity": str(instance.entity.uuid) if instance.entity else None,
        "form": instance.form_id,
        "project": instance.project_id,
        "org unit": instance.org_unit_id,
        "created by": instance.created_by_id,
        "file": instance.file.name,
        "has data": instance.json is not None,
        "updated at": instance.source_updated_at,
        "validation status": instance.general_validation_status,
        "deleted": instance.deleted,
    }


def entity_state(entity_uuid):
    """What the tests check of the entity `entity_uuid` (even soft-deleted), as a dict - see `instance_state()`."""
    entity = m.Entity.objects_include_deleted.get(uuid=entity_uuid)
    return {
        "deleted": entity.deleted_at is not None,
        "merged to": str(entity.merged_to.uuid) if entity.merged_to else None,
        "reference instance": entity.attributes.uuid if entity.attributes else None,
        "instances": sorted(entity.instances.values_list("uuid", flat=True)),
    }


class ProcessMobileBulkUploadTest(TestCase):
    fixtures = ["user.yaml", "orgunit.yaml"]

    def setUp(self):
        self.user = User.objects.first()
        self.project = m.Project.objects.first()
        self.api_import = APIImport.objects.create(
            user=self.user,
            import_type="bulk",
            json_body={},
            app_version="1.2.3",
        )
        self.account = m.Account.objects.first()
        self.task = m.Task.objects.create(
            name="process_mobile_bulk_upload",
            launcher=self.user,
            account=self.account,
        )

        # Create 2 forms: Registration + CATT
        self.form_registration = m.Form.objects.create(id=1, name="Enregistrement", single_per_period=False)
        self.form_catt = m.Form.objects.create(id=2, name="CATT", single_per_period=False)

        self.default_entity_type = m.EntityType.objects.create(
            id=1, name="Participant", reference_form=self.form_registration
        )
        # From the orgunit.yaml fixture: an org unit without uuid, that submissions refer to by its id
        self.org_unit = m.OrgUnit.objects.get(name="LaLaland")

        # Removing all InMemoryFileNodes inside the storage to avoid name conflicts - some can be kept by previous test classes
        default_storage._root._children.clear()  # see InMemoryFileStorage in django/core/files/storage/memory.py

    def assertCorrelationIdFormat(self, instance):
        """`convert_correlation()` always sets a correlation_id (str(id) + random digit + mod-97
        checksum), regardless of whether the form configures a `correlation_field` -- assert on
        the deterministic parts only, since one digit is random.
        """
        self.assertTrue(str(instance.correlation_id).startswith(str(instance.id)))
        modulo = int(str(instance.correlation_id)[-2:])
        base = int(str(instance.correlation_id)[0:-2])
        self.assertEqual(base % 97, modulo)

    def _create_zip_file(self):
        # Create the zip file: we create it on the fly to be able to clearly
        # see the contents in our repo. We then mock the file download method
        # to return the filepath to this zip.
        zip_path = f"/tmp/{CATT_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(CATT_TABLET_DIR), CORRECT_FILES_FOR_ZIP)
        save_file_to_api_import(self.api_import, zip_path)

    def _create_zip_file_at_scale(
        self,
        num_patients=25,
        registration_uuids=None,
        with_followups=True,
        api_import=None,
        registrations_updated_at=SCALE_REGISTRATION_UPDATED_AT,
    ):
        """
        `num_patients` distinct *new* patients, each with exactly one registration + one CATT
        follow-up - the realistic shape of a large bulk sync from one facility: broad (many
        distinct entities), not deep (a few entities repeated many times, which would be a
        rarer "lots of follow-ups for the same patient" case). Same org unit and same 2 forms/
        versions throughout, reusing the base fixture's registration/CATT xml content as
        byte templates under fresh uuids.

        `registration_uuids`: the registrations' uuids (one patient each), instead of `num_patients` fresh ones, e.g.
        to send registrations already uploaded by a previous zip again. `with_followups=False` leaves the CATT
        follow-ups out. The zip is saved to `api_import` (`self.api_import` by default). `registrations_updated_at`: the
        registrations' `updated_at`, e.g. later than when they were first sent, as when an entity workflow updated them.
        Returns the registrations' uuids.
        """
        base_dir = zip_fixture_dir(CATT_TABLET_DIR)
        with open(
            os.path.join(
                base_dir,
                DISASI_MAKULO_REGISTRATION,
                "20_56_bd75c228-ee48-4df6-9226-d6360d0e6b6c_2024-04-05_16-08-56.xml",
            ),
            "rb",
        ) as f:
            registration_xml_bytes = f.read()
        with open(
            os.path.join(
                base_dir, DISASI_MAKULO_CATT, "16_12_127775b2-06a2-4ae6-b2bd-cf64143a9dfe_2024-04-05_16-09-42.xml"
            ),
            "rb",
        ) as f:
            catt_xml_bytes = f.read()

        with open(os.path.join(base_dir, "instances.json")) as f:
            base_instances_data = json.load(f)
        with open(os.path.join(base_dir, "orgUnits.json")) as f:
            org_units_data = json.load(f)

        org_unit_uuid = base_instances_data[0]["orgUnitId"]

        zip_path = f"/tmp/{CATT_TABLET_DIR}_at_scale.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("orgUnits.json", json.dumps(org_units_data))

            new_instances = []
            if registration_uuids is None:
                registration_uuids = [str(uuid.uuid4()) for _ in range(num_patients)]
            for registration_uuid in registration_uuids:
                # Matches the base fixture's convention: entityUuid == the registration
                # instance's own uuid.
                catt_uuid = str(uuid.uuid4())

                reg_file_name = f"registration_{registration_uuid}.xml"
                catt_file_name = f"followup_{catt_uuid}.xml"
                zipf.writestr(f"{registration_uuid}/{reg_file_name}", registration_xml_bytes)

                new_instances.append(
                    {
                        "id": registration_uuid,
                        "created_at": 1.712326150005e9,
                        "updated_at": registrations_updated_at.timestamp(),
                        "file": f"/storage/emulated/0/Android/data/org.bluesquare/files/Documents/instances/{registration_uuid}/{reg_file_name}",
                        "name": "Enregistrement",
                        "formId": "1",
                        "orgUnitId": org_unit_uuid,
                        "entityUuid": registration_uuid,
                        "entityTypeId": "1",
                        "latitude": 50.6429429,
                        "longitude": 4.6004524,
                        "altitude": 128.3,
                        "accuracy": 14.929,
                    }
                )
                if not with_followups:
                    continue
                zipf.writestr(f"{catt_uuid}/{catt_file_name}", catt_xml_bytes)
                new_instances.append(
                    {
                        "id": catt_uuid,
                        "created_at": 1.71232618245e9,
                        "updated_at": 1.71232618245e9,
                        "file": f"/storage/emulated/0/Android/data/org.bluesquare/files/Documents/instances/{catt_uuid}/{catt_file_name}",
                        "name": "CATT",
                        "formId": "2",
                        "orgUnitId": org_unit_uuid,
                        "entityUuid": registration_uuid,
                        "entityTypeId": "1",
                        "latitude": 50.6429501,
                        "longitude": 4.6004282,
                        "altitude": 128.3,
                        "accuracy": 12.74,
                    }
                )

            zipf.writestr("instances.json", json.dumps(new_instances))

        save_file_to_api_import(api_import or self.api_import, zip_path)
        return registration_uuids

    @skipIf(is_trypelim_plugin_active(), "Trypelim: new org units with a location are validated")
    def test_success(self):
        self._create_zip_file()

        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.count(), 0)
        self.assertEqual(m.InstanceFile.objects.count(), 0)

        with QueryProfiler() as profiler:
            process_mobile_bulk_upload(
                api_import_id=self.api_import.id,
                project_id=self.project.id,
                task=self.task,
                _immediate=True,
            )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # Storage (S3) operations: the zip is the only file read, and each file is uploaded once under its
        # full `upload_to` path - one XML per instance + the single attachment, as its duplicate points to
        # the same stored file instead of uploading it again. The XML paths are longer than Django's
        # default `max_length` of 100, which used to truncate them and append a random suffix.
        with open(os.path.join(zip_fixture_dir(CATT_TABLET_DIR), "instances.json")) as f:
            instances_data = json.load(f)
        expected_xml_names = [
            instance_upload_to(
                m.Instance.objects.get(uuid=data["id"]), os.path.join(data["id"], os.path.basename(data["file"]))
            )
            for data in instances_data
        ]
        self.assertTrue(all(len(name) > 100 for name in expected_xml_names))
        disasi_image = m.InstanceFile.objects.get(instance__uuid=DISASI_MAKULO_CATT)
        expected_attachment_name = instance_file_upload_to(disasi_image, DISASI_MAKULO_INSTANCE_ATTACHMENT_NAME)
        # `exists()`: the in-memory storage checks each name is available before saving it
        profiler.assertStorageCalls(
            {"_open": [self.api_import.file.name], "_save": [*expected_xml_names, expected_attachment_name]},
            exclude=["exists"],
        )
        self.assertCountEqual([i.file.name for i in m.Instance.objects.all()], expected_xml_names)
        self.assertEqual(
            list(m.InstanceFile.objects.values_list("file", flat=True)),
            [expected_attachment_name, expected_attachment_name],
        )

        # Org unit was created
        ou = m.OrgUnit.objects.get(name="New Org Unit")
        self.assertIsNotNone(ou)
        self.assertEqual(ou.validation_status, m.OrgUnit.VALIDATION_NEW)
        self.assertEqual(int(ou.source_created_at.timestamp()), 1712326429)

        # Instances (Submissions) + Entity were created
        self.assertEqual(m.Entity.objects.count(), 2)
        ent_disasi = m.Entity.objects.get(uuid=DISASI_MAKULO_REGISTRATION)
        entity_patrice = m.Entity.objects.get(uuid=PATRICE_AKAMBU_REGISTRATION)
        self.assertEqual(m.Instance.objects.count(), 4)
        self.assertEqual(m.InstanceFile.objects.count(), 2)

        # Entity 1: Disasi Makulo
        reg_instance = m.Instance.objects.get(uuid=DISASI_MAKULO_REGISTRATION)
        self.assertEqual(reg_instance.json.get("_full_name"), "Disasi Makulo")
        self.assertEqual(reg_instance.entity, ent_disasi)
        # The registration form is the entity type's reference form, so the entity's
        # `attributes` should point back to this instance.
        self.assertEqual(ent_disasi.attributes, reg_instance)
        self.assertEqual(reg_instance.api_import, self.api_import)
        self.assertEqual(reg_instance.app_version, "1.2.3")
        self.assertEqual(reg_instance.instancefile_set.count(), 0)
        # `location`/`accuracy` here come from the direct payload assignment in `import_data()`
        # (latitude/longitude/altitude/accuracy in instances.json) -- form_registration has no
        # `location_field` configured, so `convert_location_from_field()` is a no-op for it.
        self.assertAlmostEqual(reg_instance.location.y, 50.6429429)  # latitude
        self.assertAlmostEqual(reg_instance.location.x, 4.6004524)  # longitude
        self.assertAlmostEqual(float(reg_instance.accuracy), 14.929, places=2)
        # `convert_correlation()` (called via `process_instance_file()` for new instances) always
        # assigns a correlation_id, even though neither form configures a `correlation_field`.
        self.assertCorrelationIdFormat(reg_instance)
        # No `deviceid`-like field in this fixture's XML, so `convert_device()` has nothing to
        # convert and leaves this unset.
        self.assertIsNone(reg_instance.device)

        catt_instance = m.Instance.objects.get(uuid=DISASI_MAKULO_CATT)
        self.assertEqual(catt_instance.json.get("result"), "positive")
        self.assertEqual(catt_instance.entity, ent_disasi)
        self.assertEqual(catt_instance.api_import, self.api_import)
        self.assertEqual(catt_instance.app_version, "1.2.3")
        self.assertEqual(catt_instance.instancefile_set.count(), 1)
        image = catt_instance.instancefile_set.first()
        self.assertEqual(image.name, "1712326156339.webp")
        self.assertAlmostEqual(catt_instance.location.y, 50.6429501)  # latitude
        self.assertAlmostEqual(catt_instance.location.x, 4.6004282)  # longitude
        self.assertAlmostEqual(float(catt_instance.accuracy), 12.74, places=2)
        self.assertCorrelationIdFormat(catt_instance)
        self.assertIsNone(catt_instance.device)

        # Checking if files are uploaded to the correct location
        self.assertEqual(catt_instance.file.name, instance_upload_to(catt_instance, DISASI_MAKULO_INSTANCE_FILE_NAME))
        self.assertEqual(image.file.name, instance_file_upload_to(image, DISASI_MAKULO_INSTANCE_ATTACHMENT_NAME))

        # Entity 2: Patrice Akambu
        reg_instance = m.Instance.objects.get(uuid=PATRICE_AKAMBU_REGISTRATION)
        self.assertEqual(reg_instance.json.get("_full_name"), "Patrice Akambu")
        self.assertEqual(reg_instance.entity, entity_patrice)
        self.assertEqual(entity_patrice.attributes, reg_instance)
        self.assertEqual(reg_instance.instancefile_set.count(), 0)
        self.assertAlmostEqual(reg_instance.location.y, 50.6429429)  # latitude
        self.assertAlmostEqual(reg_instance.location.x, 4.6004524)  # longitude
        self.assertAlmostEqual(float(reg_instance.accuracy), 14.929, places=2)
        self.assertCorrelationIdFormat(reg_instance)
        self.assertIsNone(reg_instance.device)

        catt_instance = m.Instance.objects.get(uuid=PATRICE_AKAMBU_CATT)
        self.assertEqual(catt_instance.json.get("result"), "positive")
        self.assertEqual(catt_instance.entity, entity_patrice)
        self.assertEqual(catt_instance.instancefile_set.count(), 1)
        # image from Disasi's CATT was duplicated to this test
        image = catt_instance.instancefile_set.first()
        self.assertEqual(image.name, "1712326156339.webp")
        self.assertAlmostEqual(catt_instance.location.y, 50.6429501)  # latitude
        self.assertAlmostEqual(catt_instance.location.x, 4.6004282)  # longitude
        self.assertAlmostEqual(float(catt_instance.accuracy), 12.74, places=2)
        self.assertCorrelationIdFormat(catt_instance)
        self.assertIsNone(catt_instance.device)

        # `duplicate_instance_files()`: both CATT instances share the same json["serie_id"]
        # in their submitted XML, so the single uploaded attachment gets duplicated onto
        # the other instance rather than each instance only keeping its own file (or none).
        self.assertEqual(m.InstanceFile.objects.filter(name="1712326156339.webp").count(), 2)

    def test_long_attachment_name_is_not_truncated(self):
        """
        Attachment paths longer than Django's default `max_length` of 100 used to be truncated
        with a random suffix appended: they're now stored on S3 under their full `upload_to` path.
        """
        long_attachment_name = f"{'patient_photo_' * 6}1712326156339.webp"
        zip_path = f"/tmp/{CATT_TABLET_DIR}_long_attachment_name.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(CATT_TABLET_DIR), CORRECT_FILES_FOR_ZIP)
        with zipfile.ZipFile(zip_path, "r") as zipf:
            entries = {name: zipf.read(name) for name in zipf.namelist()}
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            for name, content in entries.items():
                zipf.writestr(name.replace("1712326156339.webp", long_attachment_name), content)
        save_file_to_api_import(self.api_import, zip_path)

        with QueryProfiler() as profiler:
            process_mobile_bulk_upload(
                api_import_id=self.api_import.id,
                project_id=self.project.id,
                task=self.task,
                _immediate=True,
            )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        image = m.InstanceFile.objects.get(instance__uuid=DISASI_MAKULO_CATT)
        self.assertEqual(image.name, long_attachment_name)
        expected_name = instance_file_upload_to(image, f"{DISASI_MAKULO_CATT}/{long_attachment_name}")
        self.assertGreater(len(expected_name), 100)
        self.assertEqual(image.file.name, expected_name)
        # Uploaded once, under that exact key - its duplicate on Patrice's CATT points to the same file.
        self.assertEqual(profiler.storage_names("_save", suffix=".webp"), [expected_name])
        self.assertEqual(
            list(m.InstanceFile.objects.values_list("file", flat=True)),
            [expected_name, expected_name],
        )
        with image.file.open("rb") as f:
            self.assertEqual(f.read(), entries[f"{DISASI_MAKULO_CATT}/1712326156339.webp"])

    def test_device_converted_from_configured_device_field_during_bulk_upload(self):
        """`convert_device()` should actually assign a Device when the form's device_field
        (or the default "deviceid") matches a field present in the submitted XML.

        None of the CATT/registration fixture XMLs have a `deviceid` field, so `test_success`
        only characterizes the no-op case. Point `form_catt.device_field` at `serie_id` (a field
        both CATT instances' XML already carries, with the same shared value) to exercise the
        actual assignment branch without needing a new fixture.
        """
        self.form_catt.device_field = "serie_id"
        self.form_catt.save()

        self._create_zip_file()
        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        serie_id = "ad893d6d-355f-4ffe-a575-cea6bbe5914f"
        self.assertEqual(m.Device.objects.count(), 1)
        device = m.Device.objects.get(installation_id=serie_id)

        for instance_uuid in (DISASI_MAKULO_CATT, PATRICE_AKAMBU_CATT):
            catt_instance = m.Instance.objects.get(uuid=instance_uuid)
            self.assertEqual(catt_instance.device, device)

        # form_registration still has no device_field override: untouched.
        for instance_uuid in (DISASI_MAKULO_REGISTRATION, PATRICE_AKAMBU_REGISTRATION):
            reg_instance = m.Instance.objects.get(uuid=instance_uuid)
            self.assertIsNone(reg_instance.device)

    def test_change_request_created_via_bulk_upload(self):
        """CR_MODE_IF_REFERENCE_FORM should create an OrgUnitChangeRequest per instance,
        mirroring test_change_request_on_new_reference_form.py::test_instance_insertion
        but driven through the mobile bulk-upload Celery task rather than POST /api/instances/.
        """
        self.form_registration.change_request_mode = CR_MODE_IF_REFERENCE_FORM
        self.form_registration.save()
        # The org unit created by the zip (org_unit_type_id=5) must recognize form_registration
        # as one of its reference forms for the change-request branch to fire.
        m.OrgUnitType.objects.filter(id=5).first().reference_forms.add(self.form_registration)

        self._create_zip_file()

        self.assertEqual(m.OrgUnitChangeRequest.objects_include_deleted.count(), 0)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        # One change request per registration-form instance (Disasi Makulo + Patrice Akambu).
        self.assertEqual(m.OrgUnitChangeRequest.objects_include_deleted.count(), 2)
        reg_instance = m.Instance.objects.get(uuid=DISASI_MAKULO_REGISTRATION)
        change_request = m.OrgUnitChangeRequest.objects_include_deleted.get(new_reference_instances=reg_instance)
        self.assertEqual(change_request.org_unit, reg_instance.org_unit)
        self.assertEqual(change_request.requested_fields, ["new_reference_instances"])
        self.assertEqual(list(change_request.new_reference_instances.all()), [reg_instance])

    def test_validation_workflow_triggered_via_bulk_upload(self):
        """A form with a validation_workflow should trigger ValidationWorkflowEngine.start()
        for instances created through the mobile bulk-upload Celery task, mirroring
        test_validation_workflow.py::test_trigger_validation_workflow.
        """
        validation_workflow = m.ValidationWorkflow.objects.create(name="validation-workflow", account=self.account)
        validation_workflow.form_set.add(self.form_registration)
        m.ValidationNodeTemplate.objects.create(name="First node", workflow=validation_workflow)

        self._create_zip_file()

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        for reg_uuid in (DISASI_MAKULO_REGISTRATION, PATRICE_AKAMBU_REGISTRATION):
            reg_instance = m.Instance.objects.get(uuid=reg_uuid)
            self.assertEqual(reg_instance.general_validation_status, ValidationWorkflowArtefactStatus.PENDING)

        # The CATT form has no validation_workflow: its instances should be untouched.
        for catt_uuid in (DISASI_MAKULO_CATT, PATRICE_AKAMBU_CATT):
            catt_instance = m.Instance.objects.get(uuid=catt_uuid)
            self.assertEqual(catt_instance.validationnode_set.count(), 0)

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the notifications and the auto-validation add queries")
    def test_form_version_query_count_baseline(self):
        """
        Baseline for the FormVersion/Form N+1 investigation (see IA perf investigation notes):
        the zip contains 4 instances for 2 distinct entities, sharing only 2 distinct (form,
        version) pairs and 1 org unit - a well-optimized import should hit `iaso_orgunit`/
        `iaso_form`/`iaso_entitytype` O(distinct org units/forms/entity types) via import_data()'s
        batch caching, not O(instances). Same for `iaso_formversion`: `xml_file_to_json` looks up
        each distinct (form, version) pair once per batch, via the bulk upload's shared
        `form_versions_cache`.
        """
        m.FormVersion.objects.create(form=self.form_registration, version_id="2024032701")
        m.FormVersion.objects.create(form=self.form_catt, version_id="2024031801")

        self._create_zip_file()

        with QueryProfiler(
            trace_tables=[
                "iaso_formversion",
                "iaso_form",
                "iaso_orgunit",
                "iaso_entity",
                "iaso_entitytype",
                "iaso_instance",
                "audit_modification",
            ]
        ) as profiler:
            process_mobile_bulk_upload(
                api_import_id=self.api_import.id,
                project_id=self.project.id,
                task=self.task,
                _immediate=True,
            )

        # Org unit was created (from the zip's orgUnits.json, not pre-existing - see orgunit.yaml
        # fixture in setUp, which seeds unrelated org units under different UUIDs).
        self.assertIsNotNone(m.OrgUnit.objects.get(name="New Org Unit"))
        self.assertEqual(m.Instance.objects.count(), 4)
        self.assertEqual(m.Entity.objects.count(), 2)
        # Unlike test_success, this test creates matching FormVersion rows above, which changes
        # xml_file_to_json's json-field filtering (it restricts to the form version's declared
        # fields) and in turn whether the attachment-duplication path in duplicate_instance_files
        # (keyed on a "serie_id" json field) fires - hence 1 here instead of test_success's 2.
        self.assertEqual(m.InstanceFile.objects.count(), 1)

        # `iaso_form`: a single batch prefetch in import_data(), whose Form objects are then shared
        # by every instance of the batch (so the later `instance.form` accesses in import_data(),
        # xml_file_to_json and the conversions don't re-query it). `iaso_entitytype`: 1 query per
        # distinct entity type, whose reference form import_data() caches for the batch.
        # `iaso_orgunit`: 5 to import orgUnits.json, then 1 per distinct org unit, which import_data()
        # caches for the batch. `iaso_entity`: the batch's entities looked up once (1), then for each
        # new entity, its creation (1) and its reference instance set (1). `iaso_formversion`: 1 query per distinct (form, version) pair (2
        # here), from `xml_file_to_json` via the batch's `form_versions_cache` -
        # `get_and_save_json_of_xml` reuses the FormVersion it already found there instead of
        # looking it up again via `resolve_form_version()`. `iaso_instance`: 5/instance -
        # `import_data()`'s get_or_create (2) + final save (1), then
        # `process_instance_file()`'s file-persisting save (1, required before
        # `get_and_save_json_of_xml()` can fetch the file back on S3 storage) + one merged save (1,
        # covers json/form_version and the location/device/correlation conversions together) -
        # down from 8/instance, since the previous separate uuid re-fetch and the previous 3rd
        # save are both gone, then 6/instance, since import_data() reuses
        # `process_mobile_bulk_upload()`'s pre-existing uuids lookup (1 per batch) instead of its own
        # per-instance dedup filter. `iaso_instance` scales 1:1 with the batch (5 per instance) - a
        # regression would push it to a multiple of the bound below, not a small overshoot.
        # `audit_modification`: a single bulk INSERT for the whole batch, instead of 1 per instance. The rest (`iaso_task`/`iaso_tasklog`/`iaso_project`/
        # `vector_control_apiimport`/`auth_user`/`iaso_profile`/`iaso_account`/`iaso_datasource`/
        # `iaso_instancefile`) are fixed per-run bookkeeping overhead, unrelated to instance count -
        # bounded at their exact observed value so a new query pattern on any of them still gets
        # caught. `django_content_type` is excluded rather than bounded: it's a one-time framework
        # cache warm that only fires the very first time `ContentType` is touched in the whole test
        # process, so it's 0 here but can be 1 if this test runs in isolation instead of as part of
        # the full suite - excluded from the total below too, for the same reason.
        with profiler.report_on_failure(
            "mobile_bulk_upload_form_version.md", title="Mobile bulk upload — FormVersion/Form query report"
        ):
            profiler.assertLessEqualQueryCount(
                {
                    "iaso_orgunit": 6,
                    "iaso_form": 1,
                    "iaso_entity": 5,
                    "iaso_formversion": 2,
                    "iaso_instance": 23,
                    "audit_modification": 1,
                    "iaso_entitytype": 1,
                    "iaso_task": 7,
                    "iaso_tasklog": 4,
                    "iaso_project": 3,
                    "vector_control_apiimport": 2,
                    "auth_user": 2,
                    "iaso_profile": 2,
                    "iaso_account": 2,
                    "iaso_datasource": 1,
                    "iaso_instancefile": 1,
                },
                exclude=["django_content_type"],
            )
            self.assertLessEqual(profiler.total_queries(exclude=["django_content_type"]), 83)
            # S3 round trips: the zip download, then 1 upload per instance XML + 1 for the attachment (its duplicate
            # reuses the stored file), each preceded by an `exists()` HEAD as `AWS_S3_FILE_OVERWRITE = False`. It was 9
            # `exists()` when the 128-char XML paths were over Django's default `max_length` of 100, each also checking
            # its truncated name.
            profiler.assertStorageCounts({"_open": 1, "exists": 5, "_save": 5})

        # form_version is no longer resolved on every save() - make sure the bulk upload path
        # still sets it on every instance it creates.
        expected_versions = {self.form_registration.id: "2024032701", self.form_catt.id: "2024031801"}
        for instance in m.Instance.objects.select_related("form_version"):
            self.assertEqual(instance.form_version.version_id, expected_versions[instance.form_id])

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the notifications and the auto-validation add queries")
    def test_form_version_query_count_at_scale(self):
        """
        Same investigation as test_form_version_query_count_baseline, but with 25 distinct new
        patients, each with one registration + one CATT follow-up (50 instances total) - broad
        (many entities), not deep (a few entities repeated many times), which is the more
        realistic shape of a large bulk sync. Same org unit and 2 forms/versions throughout.
        Exaggerates the per-instance query cost, to make any regression (or future caching win)
        obvious.
        """
        m.FormVersion.objects.create(form=self.form_registration, version_id="2024032701")
        m.FormVersion.objects.create(form=self.form_catt, version_id="2024031801")

        self._create_zip_file_at_scale(num_patients=25)

        with QueryProfiler(
            trace_tables=[
                "iaso_formversion",
                "iaso_form",
                "iaso_orgunit",
                "iaso_entity",
                "iaso_entitytype",
                "iaso_instance",
                "audit_modification",
            ]
        ) as profiler:
            process_mobile_bulk_upload(
                api_import_id=self.api_import.id,
                project_id=self.project.id,
                task=self.task,
                _immediate=True,
            )

        self.assertIsNotNone(m.OrgUnit.objects.get(name="New Org Unit"))
        self.assertEqual(m.Instance.objects.count(), 50)
        self.assertEqual(m.Entity.objects.count(), 25)

        # Same per-instance import_data() lookups as the baseline test (see comment there), at
        # 12.5x the instance count (50 vs 4): `iaso_entity` scales with the new entities only (1 + 2 x 25),
        # `iaso_orgunit` stays at the baseline's 6 (a single org unit).
        # `iaso_form`/`iaso_entitytype` stay at 1 query per distinct form/entity type, as in the baseline. `iaso_formversion`: same 2 distinct (form, version) pairs as the baseline, so still 2.
        # `iaso_instance`: 5/instance as the baseline test (see comment there), at scale: 250, + 1 per batch.
        # `audit_modification`: still a single bulk INSERT at scale. The rest is the same fixed
        # per-run bookkeeping overhead as the baseline test (see comment there), still O(1) rather
        # than scaling with the 12.5x larger batch - this zip has no attachments so
        # `iaso_instancefile` never fires, unlike the baseline test.
        with profiler.report_on_failure(
            "mobile_bulk_upload_at_scale.md", title="Mobile bulk upload at scale — FormVersion/Form query report"
        ):
            profiler.assertLessEqualQueryCount(
                {
                    "iaso_orgunit": 6,
                    "iaso_form": 1,
                    "iaso_entity": 51,
                    "iaso_formversion": 2,
                    "iaso_instance": 252,
                    "audit_modification": 1,
                    "iaso_entitytype": 1,
                    "iaso_task": 7,
                    "iaso_tasklog": 4,
                    "iaso_project": 3,
                    "vector_control_apiimport": 2,
                    "auth_user": 1,
                    "iaso_profile": 1,
                    "iaso_account": 1,
                    "iaso_datasource": 1,
                },
                exclude=["django_content_type"],
            )
            self.assertLessEqual(profiler.total_queries(exclude=["django_content_type"]), 446)
            # S3 round trips: the zip download, then 1 upload per instance XML (no attachment in this zip), each
            # preceded by an `exists()` HEAD as `AWS_S3_FILE_OVERWRITE = False` makes it look for an available name -
            # 100 when the XML paths were over the field's `max_length`, each also checking its truncated name.
            profiler.assertStorageCounts({"_open": 1, "exists": 50, "_save": 50})

    def test_audit_trail_at_scale(self):
        """
        More new instances (520) than `MODIFICATIONS_BATCH_SIZE`: still one audit row each, bulk inserted in 2 chunks,
        with the instance as created by `import_data()` (no file nor json yet) as past value, and the fully processed
        instance as new value.
        """
        # Setup: 260 patients, each with a registration and a follow-up
        m.FormVersion.objects.create(form=self.form_registration, version_id="2024032701")
        m.FormVersion.objects.create(form=self.form_catt, version_id="2024031801")
        self._create_zip_file_at_scale(num_patients=260)

        # Exercise
        with QueryProfiler(trace_tables=["audit_modification"]) as profiler:
            process_mobile_bulk_upload(
                api_import_id=self.api_import.id,
                project_id=self.project.id,
                task=self.task,
                _immediate=True,
            )

        # Assert
        instances = m.Instance.objects.all()
        self.assertEqual(instances.count(), 520)
        content_type = ContentType.objects.get_for_model(m.Instance)
        modifications = Modification.objects.filter(source=BULK_UPLOAD)
        self.assertEqual(modifications.count(), 520)
        self.assertEqual(
            sorted(modifications.values_list("object_id", flat=True)),
            sorted(str(instance_id) for instance_id in instances.values_list("id", flat=True)),
        )
        self.assertEqual(set(modifications.values_list("content_type", flat=True)), {content_type.id})
        self.assertEqual(set(modifications.values_list("user", flat=True)), {self.user.id})

        for instance in [instances.order_by("id").first(), instances.order_by("id").last()]:
            modification = modifications.get(object_id=instance.id)
            self.assertIsNotNone(modification.created_at)
            past, new = modification.past_value[0], modification.new_value[0]
            self.assertEqual(
                {
                    "past": {"pk": past["pk"], **{k: past["fields"][k] for k in ["uuid", "file", "json"]}},
                    "new": {"pk": new["pk"], **{k: new["fields"][k] for k in ["file", "json", "form_version"]}},
                },
                {
                    # As created by `import_data()`: no file nor data yet
                    "past": {"pk": instance.id, "uuid": instance.uuid, "file": "", "json": None},
                    "new": {
                        "pk": instance.id,
                        "file": instance.file.name,
                        "json": instance.json,
                        "form_version": instance.form_version_id,
                    },
                },
            )
        # One INSERT per chunk of `MODIFICATIONS_BATCH_SIZE` audit rows
        self.assertEqual(profiler.table_counts()["audit_modification"], 2)

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the coordination notifications query the instances again")
    def test_campaign_registrations_then_followups_query_count(self):
        """
        A campaign: a first zip registers 25 patients, then a second zip sends the same 25 registrations again, updated
        a day later (as an entity workflow would), along with a new CATT follow-up for each - half of its instances
        already exist. The existing registrations are updated in place.
        """
        m.FormVersion.objects.create(form=self.form_registration, version_id="2024032701")
        m.FormVersion.objects.create(form=self.form_catt, version_id="2024031801")
        registration_uuids = self._create_zip_file_at_scale(num_patients=25, with_followups=False)
        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )
        registrations = {instance.uuid: (instance.id, instance.file.name) for instance in m.Instance.objects.all()}
        self.assertEqual(set(registrations), set(registration_uuids))

        followups_import = APIImport.objects.create(
            user=self.user, import_type="bulk", json_body={}, app_version="1.2.3"
        )
        self._create_zip_file_at_scale(
            registration_uuids=registration_uuids,
            api_import=followups_import,
            registrations_updated_at=SCALE_REGISTRATION_UPDATED_AT + datetime.timedelta(days=1),
        )
        followups_task = m.Task.objects.create(
            name="process_mobile_bulk_upload", launcher=self.user, account=self.account
        )
        with QueryProfiler(trace_tables=["iaso_instance"]) as profiler:
            process_mobile_bulk_upload(
                api_import_id=followups_import.id, project_id=self.project.id, task=followups_task, _immediate=True
            )

        # The batch's instances (`InstanceImportCache`) and file names lookups (2), then 5 per new follow-up (see
        # test_form_version_query_count_baseline) and 2 per updated registration (its saves, with the new file then with
        # its json): the registrations are found in the batch's instances. It was 277: 3 more per existing registration
        # and 1 more per new follow-up, each looked up by uuid on its own.
        self.assertEqual(profiler.table_counts()["iaso_instance"], 2 + 25 * 5 + 25 * 2)
        # Entities: the batch's looked up once (1), the registrations' coming with them (read when updating them). It
        # was 50: each follow-up's patient looked up on its own, each updated registration's entity loaded on its own.
        self.assertEqual(profiler.table_counts()["iaso_entity"], 1)

        self.assertEqual(m.Instance.objects.count(), 50)
        self.assertEqual(m.Entity.objects.count(), 25)
        for registration_uuid in registration_uuids:
            entity = m.Entity.objects.get(uuid=registration_uuid)
            registration_id, registration_file = registrations[registration_uuid]
            self.assertEqual(entity.attributes_id, registration_id)
            # Updated in place: same instance, with the new upload's file and timestamp
            self.assertNotEqual(entity.attributes.file.name, registration_file)
            self.assertEqual(entity.attributes.source_updated_at.date().isoformat(), "2024-04-06")
            self.assertEqual(
                sorted(entity.instances.values_list("form_id", flat=True)),
                [self.form_registration.id, self.form_catt.id],
            )

    def test_failed_validation_workflow_start_is_not_saved(self):
        """
        Re-sent (and updated) registrations whose validation workflow fails to start: `ValidationWorkflowEngine.start()`
        sets them as PENDING before failing, and its savepoint rolls that back in the database: the rolled back status
        must not be saved when they're updated later in the import.
        """
        registration_uuids = self._create_zip_file_at_scale(num_patients=2, with_followups=False)
        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )
        m.Instance.objects.update(general_validation_status=ValidationWorkflowArtefactStatus.REJECTED)
        # 2 starting nodes: `get_starting_node()` fails, after the instance was set as PENDING
        workflow = m.ValidationWorkflow.objects.create(name="Broken workflow", account=self.account)
        m.ValidationNodeTemplate.objects.create(name="Start 1", workflow=workflow)
        m.ValidationNodeTemplate.objects.create(name="Start 2", workflow=workflow)
        self.form_registration.validation_workflow = workflow
        self.form_registration.save()

        resend_import = APIImport.objects.create(user=self.user, import_type="bulk", json_body={}, app_version="1.2.3")
        self._create_zip_file_at_scale(
            registration_uuids=registration_uuids,
            with_followups=False,
            api_import=resend_import,
            registrations_updated_at=SCALE_REGISTRATION_UPDATED_AT + datetime.timedelta(days=1),
        )
        resend_task = m.Task.objects.create(name="process_mobile_bulk_upload", launcher=self.user, account=self.account)
        process_mobile_bulk_upload(
            api_import_id=resend_import.id, project_id=self.project.id, task=resend_task, _immediate=True
        )

        for registration in m.Instance.objects.filter(uuid__in=registration_uuids):
            self.assertEqual(registration.source_updated_at.date().isoformat(), "2024-04-06")
            self.assertEqual(registration.general_validation_status, ValidationWorkflowArtefactStatus.REJECTED)

    def _submission(self, instance_uuid, form, entity_uuid, updated_at=DEFAULT_CREATED_AT):
        """One entry of a zip's instances.json, as the mobile app sends it. Its XML is `<instance uuid>.xml`."""
        return {
            "id": instance_uuid,
            "created_at": int(DEFAULT_CREATED_AT.timestamp()),
            "updated_at": int(updated_at.timestamp()),
            "file": f"/storage/emulated/0/odk/instances/{instance_uuid}.xml",
            "name": form.name,
            "formId": str(form.id),
            "orgUnitId": str(self.org_unit.id),
            "entityUuid": str(entity_uuid),
            "entityTypeId": str(self.default_entity_type.id),
        }

    def _prepare_upload(self, submissions, without_xml=(), stock_ledger_items=None):
        """
        A new bulk upload (`APIImport` and its `Task`) of a zip with `submissions`, each with its XML except the ones
        whose uuid is in `without_xml`, and the `stock_ledger_items` given.
        """
        with open(SUBMISSION_XML, "rb") as xml_file:
            xml_content = xml_file.read()
        zip_path = "/tmp/bulk_upload_submissions.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(submissions))
            if stock_ledger_items is not None:
                zipf.writestr("stockLedgerItems.json", json.dumps(stock_ledger_items))
            for submission in submissions:
                if submission["id"] not in without_xml:
                    zipf.writestr(f"{submission['id']}/{os.path.basename(submission['file'])}", xml_content)
        api_import = APIImport.objects.create(user=self.user, import_type="bulk", json_body={}, app_version="1.2.3")
        save_file_to_api_import(api_import, zip_path)
        task = m.Task.objects.create(name="process_mobile_bulk_upload", launcher=self.user, account=self.account)
        return api_import, task

    def _process(self, upload, project_id=None):
        api_import, task = upload
        process_mobile_bulk_upload(
            api_import_id=api_import.id, project_id=project_id or self.project.id, task=task, _immediate=True
        )

    def _create_registration_zip(self, entity_uuid, instance_uuid):
        """A zip with a single new registration (its own uuid) for the entity `entity_uuid`."""
        zip_path = "/tmp/bulk_upload_new_registration.zip"
        file_name = f"registration_{instance_uuid}.xml"
        instances_data = [
            {
                "id": instance_uuid,
                "created_at": int(DEFAULT_CREATED_AT.timestamp()),
                "updated_at": int(DEFAULT_CREATED_AT.timestamp()),
                "file": f"/storage/test/{file_name}",
                "name": "Enregistrement",
                "formId": str(self.form_registration.id),
                "orgUnitId": "1",
                "entityUuid": str(entity_uuid),
                "entityTypeId": str(self.default_entity_type.id),
            },
        ]
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(instances_data))
            with open("iaso/fixtures/instance_form_1_1.xml", "rb") as xml_file:
                zipf.writestr(f"{instance_uuid}/{file_name}", xml_file.read())
        save_file_to_api_import(self.api_import, zip_path)

    def test_new_reference_instance_for_existing_entity(self):
        """
        A new registration (its own uuid) for an entity that already has one: it becomes the entity's reference
        instance (`attributes`), the previous one is kept.
        """
        # Setup: a patient with a registration, then a zip with a new registration for them
        patient = create_entity_with_registration(self, name="Patient", uuid=str(uuid.uuid4()))
        previous_registration_uuid = patient.attributes.uuid
        new_registration_uuid = str(uuid.uuid4())
        self._create_registration_zip(patient.uuid, new_registration_uuid)

        # Exercise
        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )

        # Assert
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.assertEqual(
            entity_state(patient.uuid),
            {
                "deleted": False,
                "merged to": None,
                "reference instance": new_registration_uuid,
                "instances": sorted([previous_registration_uuid, new_registration_uuid]),
            },
        )
        self.assertFalse(instance_state(previous_registration_uuid)["deleted"])

    def test_new_reference_instance_for_merged_entity(self):
        """
        A new registration (its own uuid) for an entity soft-deleted by a merge: it's attached to, and becomes the
        reference instance (`attributes`) of, the entity it was merged into. The merged one is left as is.
        """
        # Setup: patients A and B merged into C, then a zip with a new registration for A
        ent_a = create_entity_with_registration(self, name="Patient A", uuid=str(uuid.uuid4()))
        ent_b = create_entity_with_registration(self, name="Patient B", uuid=str(uuid.uuid4()))
        ent_c = merge_entities(ent_a, ent_b, {}, self.user)
        merged_a = entity_state(ent_a.uuid)
        self.assertEqual((merged_a["deleted"], merged_a["merged to"]), (True, str(ent_c.uuid)))
        ent_c_instances = entity_state(ent_c.uuid)["instances"]
        new_registration_uuid = str(uuid.uuid4())
        self._create_registration_zip(ent_a.uuid, new_registration_uuid)

        # Exercise
        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )

        # Assert
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.assertEqual(
            entity_state(ent_c.uuid),
            {
                "deleted": False,
                "merged to": None,
                "reference instance": new_registration_uuid,
                "instances": sorted([*ent_c_instances, new_registration_uuid]),
            },
        )
        self.assertFalse(instance_state(new_registration_uuid)["deleted"])
        self.assertEqual(entity_state(ent_a.uuid), merged_a)

    def test_org_unit_already_exists(self):
        self._create_zip_file()

        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.count(), 0)
        self.assertEqual(m.InstanceFile.objects.count(), 0)

        # create the same org unit as in the fixture
        existing_org_unit = m.OrgUnit.objects.create(
            uuid="9dcb6991-c72c-416d-ba38-4556c62b400f",
            name="New Org Unit",
            org_unit_type_id=5,
            parent_id=4,
            version_id=2,
        )
        orginal_updated_at = existing_org_unit.updated_at

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check that task ran without errors
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # The org unit wasn't modified
        ou = m.OrgUnit.objects.get(name="New Org Unit")
        self.assertIsNotNone(ou)
        self.assertEqual(ou.updated_at, orginal_updated_at)

    @skipIf(is_trypelim_plugin_active(), "Trypelim: new org units with a location are validated")
    def test_success_when_user_is_none(self):
        self.api_import.user = None
        self.api_import.save()
        self.task.launcher = None
        self.task.save()

        self._create_zip_file()

        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.count(), 0)
        self.assertEqual(m.InstanceFile.objects.count(), 0)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # Org unit was created
        ou = m.OrgUnit.objects.get(name="New Org Unit")
        self.assertIsNotNone(ou)
        self.assertEqual(ou.validation_status, m.OrgUnit.VALIDATION_NEW)

        # Instances (Submissions) + Entity were created
        self.assertEqual(m.Entity.objects.count(), 2)
        ent_disasi = m.Entity.objects.get(uuid=DISASI_MAKULO_REGISTRATION)
        entity_patrice = m.Entity.objects.get(uuid=PATRICE_AKAMBU_REGISTRATION)
        self.assertEqual(m.Instance.objects.count(), 4)
        self.assertEqual(m.InstanceFile.objects.count(), 2)

        # Entity 1: Disasi Makulo
        reg_instance = m.Instance.objects.get(uuid=DISASI_MAKULO_REGISTRATION)
        self.assertEqual(reg_instance.json.get("_full_name"), "Disasi Makulo")
        self.assertEqual(reg_instance.entity, ent_disasi)
        self.assertEqual(reg_instance.instancefile_set.count(), 0)

        catt_instance = m.Instance.objects.get(uuid=DISASI_MAKULO_CATT)
        self.assertEqual(catt_instance.json.get("result"), "positive")
        self.assertEqual(catt_instance.entity, ent_disasi)
        self.assertEqual(catt_instance.instancefile_set.count(), 1)
        image = catt_instance.instancefile_set.first()
        self.assertEqual(image.name, "1712326156339.webp")

        # Entity 2: Patrice Akambu
        reg_instance = m.Instance.objects.get(uuid=PATRICE_AKAMBU_REGISTRATION)
        self.assertEqual(reg_instance.json.get("_full_name"), "Patrice Akambu")
        self.assertEqual(reg_instance.entity, entity_patrice)
        self.assertEqual(reg_instance.instancefile_set.count(), 0)

        catt_instance = m.Instance.objects.get(uuid=PATRICE_AKAMBU_CATT)
        self.assertEqual(catt_instance.json.get("result"), "positive")
        self.assertEqual(catt_instance.entity, entity_patrice)
        self.assertEqual(catt_instance.instancefile_set.count(), 1)
        # image from Disasi's CATT was duplicated to this test
        image = catt_instance.instancefile_set.first()
        self.assertEqual(image.name, "1712326156339.webp")

    def test_success_when_user_is_none_and_task_is_not_immediate(self):
        self.api_import.user = None
        self.api_import.save()

        self.task.delete()

        self._create_zip_file()

        task = process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            _immediate=False,
        )

        self.assertEqual(m.Task.objects.filter(status="QUEUED").count(), 1)
        task_service = TestTaskService()
        task_service.run_all()
        self.assertEqual(m.Task.objects.filter(status="QUEUED").count(), 0)

        task.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")
        self.assertEqual(task.created_by, None)
        self.assertEqual(task.account, self.account)

    def test_fail_in_the_middle_of_import(self):
        # Org unit doesn't exist. The job will fail, then verify that
        # nothing was created.
        INCORRECT_FILES_FOR_ZIP = ["instances.json"]
        zip_path = f"/tmp/{CATT_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(
                zipf,
                zip_fixture_dir(CATT_TABLET_DIR),
                INCORRECT_FILES_FOR_ZIP,
            )
        save_file_to_api_import(self.api_import, zip_path)

        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.count(), 0)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.ERRORED)

        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertTrue(self.api_import.has_problem)

        # Nothing was created
        self.assertFalse(m.OrgUnit.objects.filter(name="New Org Unit").exists())
        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.count(), 0)
        self.assertEqual(m.InstanceFile.objects.count(), 0)

    # SLEEP-1448: Update an existing registration form (with a different file path
    # on the already created instance)
    def test_reference_form_update(self):
        # Do an import with the CATT tablet first to already create Disasi Makulo

        self._create_zip_file()

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        instance_disasi = m.Instance.objects.get(uuid=DISASI_MAKULO_REGISTRATION)
        instance_patrice = m.Instance.objects.get(uuid=PATRICE_AKAMBU_REGISTRATION)
        self.assertEqual(instance_disasi.source_updated_at.date().isoformat(), "2024-04-05")
        self.assertEqual(instance_disasi.json["is_confirmed_positive"], "0")
        self.assertEqual(instance_patrice.source_updated_at.date().isoformat(), "2024-04-05")
        self.assertEqual(instance_patrice.json["is_confirmed_positive"], "0")

        # Now import with the LABO tablet to update Disasi Makulo.
        # Also contains Patrice Akambu, but with the same updated_at timestamp.
        task_2 = m.Task.objects.create(
            name="process_mobile_bulk_upload",
            launcher=self.user,
            account=m.Account.objects.first(),
        )
        api_import = APIImport.objects.create(
            user=self.user,
            import_type="bulk",
            json_body={"file": LABO_TABLET_DIR},
        )

        labo_zip_path = f"/tmp/{LABO_TABLET_DIR}.zip"
        with zipfile.ZipFile(labo_zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(LABO_TABLET_DIR), CORRECT_FILES_FOR_ZIP)
        save_file_to_api_import(api_import, labo_zip_path)

        process_mobile_bulk_upload(
            api_import_id=api_import.id,
            project_id=self.project.id,
            task=task_2,
            _immediate=True,
        )

        # check Task status and result
        task_2.refresh_from_db()
        self.assertEqual(task_2.status, m.SUCCESS)

        self.assertEqual(APIImport.objects.count(), 2)
        api_import = APIImport.objects.last()
        self.assertEqual(api_import.import_type, "bulk")
        self.assertFalse(api_import.has_problem)

        # Verify that only Disasi was changed
        instance_disasi.refresh_from_db()
        instance_patrice.refresh_from_db()
        self.assertEqual(instance_disasi.source_updated_at.date().isoformat(), "2024-04-17")
        self.assertEqual(instance_disasi.json["is_confirmed_positive"], "1")
        self.assertEqual(instance_patrice.source_updated_at.date().isoformat(), "2024-04-05")
        self.assertEqual(instance_patrice.json["is_confirmed_positive"], "0")

        # Bug with extra .xml files of other form submissions being in the same
        # folder. Make sure they are not processed.
        self.assertEqual(instance_disasi.instancefile_set.count(), 0)

        # Verify we leave an audit trail of the update (one per bulk import pass)
        content_type = ContentType.objects.get_by_natural_key("iaso", "instance")
        modifications = Modification.objects.filter(
            object_id=instance_disasi.id,
            content_type=content_type,
            source=BULK_UPLOAD,
        )
        self.assertEqual(len(modifications), 2)
        modif = modifications.order_by("created_at").last()
        self.assertEqual(modif.past_value[0]["fields"]["source_updated_at"].split("T")[0], "2024-04-05")
        self.assertEqual(modif.new_value[0]["fields"]["source_updated_at"].split("T")[0], "2024-04-17")

    def test_xml_is_parsed_from_the_zip_not_read_back_from_storage(self):
        """
        Each submission's XML is uploaded to storage but parsed from the bytes already read from the
        zip, never downloaded back from storage (on S3, a full extra HTTP round-trip per instance) -
        for new instances (CATT tablet) as for updated ones (LABO tablet updates Disasi Makulo).
        The zips themselves are the only files the task reads from storage.
        """
        storage = m.Instance._meta.get_field("file").storage
        self._create_zip_file()
        labo_task = m.Task.objects.create(
            name="process_mobile_bulk_upload", launcher=self.user, account=m.Account.objects.first()
        )
        labo_api_import = APIImport.objects.create(
            user=self.user, import_type="bulk", json_body={"file": LABO_TABLET_DIR}
        )
        labo_zip_path = f"/tmp/{LABO_TABLET_DIR}.zip"
        with zipfile.ZipFile(labo_zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(LABO_TABLET_DIR), CORRECT_FILES_FOR_ZIP)
        save_file_to_api_import(labo_api_import, labo_zip_path)

        with mock.patch.object(storage, "open", wraps=storage.open) as storage_open:
            for api_import, task in [(self.api_import, self.task), (labo_api_import, labo_task)]:
                process_mobile_bulk_upload(
                    api_import_id=api_import.id, project_id=self.project.id, task=task, _immediate=True
                )
                task.refresh_from_db()
                self.assertEqual(task.status, m.SUCCESS)

        opened_names = [call.args[0] for call in storage_open.call_args_list]
        self.assertEqual(opened_names, [self.api_import.file.name, labo_api_import.file.name])

        # Parsed from the right content - Disasi Makulo was updated by the LABO tablet ...
        instance_disasi = m.Instance.objects.get(uuid=DISASI_MAKULO_REGISTRATION)
        self.assertEqual(instance_disasi.source_updated_at.date().isoformat(), "2024-04-17")
        self.assertEqual(instance_disasi.json["is_confirmed_positive"], "1")
        # ... and the stored file is those same bytes, with its size recorded.
        with zipfile.ZipFile(labo_zip_path) as zipf:
            [disasi_data] = [d for d in json.load(zipf.open("instances.json")) if d["id"] == DISASI_MAKULO_REGISTRATION]
            expected_xml = zipf.read(f"{DISASI_MAKULO_REGISTRATION}/{os.path.basename(disasi_data['file'])}")
        with instance_disasi.file.open("rb") as f:
            self.assertEqual(f.read(), expected_xml)
        self.assertEqual(instance_disasi.file_size, len(expected_xml))

    def test_soft_deleted_entity(self):
        # Create soft-deleted entity Disasi with only registration form
        ent_disasi = create_entity_with_registration(
            self,
            name="Disasi",
            uuid=DISASI_MAKULO_REGISTRATION,
            deleted=True,
        )
        reg_disasi = ent_disasi.attributes

        self._create_zip_file()

        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.exclude(deleted=True).count(), 0)
        self.assertEqual(m.Instance.objects.filter(deleted=True).count(), 1)
        self.assertEqual(m.InstanceFile.objects.count(), 0)
        self.assertEqual(reg_disasi.source_updated_at.date().isoformat(), DEFAULT_CREATED_AT_STR)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # Patrice entity was created, new CATT form is added as deleted to Disasi
        self.assertEqual(m.Entity.objects_only_deleted.count(), 1)
        self.assertEqual(m.Entity.objects.count(), 1)
        self.assertEqual(m.Instance.objects.exclude(deleted=True).count(), 2)
        self.assertEqual(m.Instance.objects.filter(deleted=True).count(), 2)
        self.assertEqual(m.InstanceFile.objects.count(), 2)

        # Entity 1: Disasi Makulo stays soft-deleted, registration is updated
        # and CATT form is added
        reg_disasi.refresh_from_db()
        self.assertEqual(reg_disasi.source_updated_at.date().isoformat(), "2024-04-05")
        catt_instance = m.Instance.objects.get(uuid=DISASI_MAKULO_CATT)
        self.assertTrue(catt_instance.deleted)

        # Entity 2: Patrice Akambu is created as before, make sure the image is
        # duplicated as should be
        catt_instance = m.Instance.objects.get(uuid=PATRICE_AKAMBU_CATT)
        image = catt_instance.instancefile_set.first()
        self.assertEqual(image.name, "1712326156339.webp")

    def test_merged_entity(self):
        # Setup: Create entity Disasi (with uuid as in bulk upload), along with a
        # duplicate, then merge them.
        ent_disasi_A = create_entity_with_registration(self, name="Disasi A", uuid=DISASI_MAKULO_REGISTRATION)
        ent_disasi_B = create_entity_with_registration(self, name="Disasi B", uuid=uuid.uuid4())

        ent_disasi_C = merge_entities(ent_disasi_A, ent_disasi_B, {}, self.user)
        ent_disasi_C.name = "Disasi C"
        ent_disasi_C.save()
        self.assertEqual(m.Instance.objects.count(), 3)

        # Only add data for Disasi to avoid confusion
        zip_path = f"/tmp/{DISASI_ONLY_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(DISASI_ONLY_TABLET_DIR), CORRECT_FILES_FOR_DISASI_ONLY_ZIP)
        save_file_to_api_import(self.api_import, zip_path)

        for ent in [ent_disasi_A, ent_disasi_B, ent_disasi_C]:
            self.assertEqual(ent.attributes.source_updated_at.date().isoformat(), DEFAULT_CREATED_AT_STR)

        storage = m.Instance._meta.get_field("file").storage
        with mock.patch.object(storage, "open", wraps=storage.open) as storage_open:
            process_mobile_bulk_upload(
                api_import_id=self.api_import.id,
                project_id=self.project.id,
                task=self.task,
                _immediate=True,
            )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # Disasi A and B have no changes
        # Disasi C has reg form updated + new CATT form (not deleted)
        self.assertEqual(m.Instance.objects.count(), 4)
        ent_disasi_A.refresh_from_db()
        ent_disasi_B.refresh_from_db()
        ent_disasi_C.refresh_from_db()

        self.assertEqual(ent_disasi_A.instances.count(), 1)
        self.assertEqual(ent_disasi_A.attributes.source_updated_at.date().isoformat(), "2024-04-05")

        self.assertEqual(ent_disasi_B.instances.count(), 1)
        self.assertEqual(ent_disasi_B.attributes.source_updated_at.date().isoformat(), DEFAULT_CREATED_AT_STR)

        self.assertEqual(ent_disasi_C.instances.count(), 2)
        reg_disasi_C = ent_disasi_C.attributes
        self.assertEqual(reg_disasi_C.source_updated_at.date().isoformat(), "2024-04-05")
        catt_disasi_C = ent_disasi_C.instances.get(form=self.form_catt)
        self.assertEqual(catt_disasi_C.uuid, DISASI_MAKULO_CATT)
        self.assertFalse(catt_disasi_C.deleted)

        # Both the uploaded instance and the merged entity's registration get the full incoming
        # XML - the same in-memory file is saved twice - and are parsed from the zip's bytes, not
        # read back from storage: the zip is the only file the task reads from storage.
        self.assertEqual([call.args[0] for call in storage_open.call_args_list], [self.api_import.file.name])
        with zipfile.ZipFile(zip_path) as zipf:
            [disasi_data] = [d for d in json.load(zipf.open("instances.json")) if d["id"] == DISASI_MAKULO_REGISTRATION]
            expected_xml = zipf.read(f"{DISASI_MAKULO_REGISTRATION}/{os.path.basename(disasi_data['file'])}")
        for reg in [ent_disasi_A.attributes, reg_disasi_C]:
            with reg.file.open("rb") as f:
                self.assertEqual(f.read(), expected_xml)
            self.assertEqual(reg.file_size, len(expected_xml))
            self.assertEqual(reg.json["_full_name"], "Disasi Makulo")

        # Audit trail is logged on the uploaded instance (soft-deleted merged source)
        content_type = ContentType.objects.get_by_natural_key("iaso", "instance")
        reg_disasi_A = ent_disasi_A.attributes
        modifications = Modification.objects.filter(
            object_id=reg_disasi_A.id,
            content_type=content_type,
            source=BULK_UPLOAD,
        )
        self.assertEqual(len(modifications), 1)
        modif = modifications[0]
        self.assertEqual(modif.past_value[0]["fields"]["source_updated_at"].split("T")[0], DEFAULT_CREATED_AT_STR)
        self.assertEqual(modif.new_value[0]["fields"]["source_updated_at"].split("T")[0], "2024-04-05")

    def test_double_merged_entity(self):
        """
        When we merge a merged entity, we should still receive the data on the
        correct (final) entity.
        """
        # Setup: Create entity Disasi (with uuid as in bulk upload), along with two
        # duplicates. Merge Disasi with the first duplicate, then merge that one with
        # with the second.
        # A --
        #     X-- Merged 1 --
        # B --                X-- Merged 2
        # C ------------------
        # Now when we receive data for A, it should end up on Merged 2.
        ent_disasi_A = create_entity_with_registration(self, name="Disasi A", uuid=DISASI_MAKULO_REGISTRATION)
        ent_disasi_B = create_entity_with_registration(self, name="Disasi B", uuid=uuid.uuid4())
        ent_disasi_C = create_entity_with_registration(self, name="Disasi C", uuid=uuid.uuid4())

        ent_disasi_merged_1 = merge_entities(ent_disasi_A, ent_disasi_B, {}, self.user)
        ent_disasi_merged_1.name = "Disasi Merged 1"
        ent_disasi_merged_1.save()

        # Override the file, had some issues with the generated one and calling the
        # merge_entities again in the test.
        attrs = ent_disasi_merged_1.attributes
        with open("iaso/fixtures/instance_form_1_1.xml", "rb") as f:
            attrs.file = File(f)
            attrs.save()
        ent_disasi_merged_2 = merge_entities(ent_disasi_merged_1, ent_disasi_C, {}, self.user)
        ent_disasi_merged_2.name = "Disasi Merged 2"
        ent_disasi_merged_2.save()

        self.assertEqual(m.Instance.objects.count(), 5)

        # Only add data for Disasi to avoid confusion
        zip_path = f"/tmp/{DISASI_ONLY_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(DISASI_ONLY_TABLET_DIR), CORRECT_FILES_FOR_DISASI_ONLY_ZIP)
        save_file_to_api_import(self.api_import, zip_path)

        all_entities = [ent_disasi_A, ent_disasi_B, ent_disasi_C, ent_disasi_merged_1, ent_disasi_merged_2]
        for ent in all_entities:
            self.assertEqual(ent.attributes.source_updated_at.date().isoformat(), DEFAULT_CREATED_AT_STR)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # Disasi A, B, C and Merged 1 have no changes
        # Disasi Merged 2 has reg form updated + new CATT form (not deleted)
        self.assertEqual(m.Instance.objects.count(), 6)

        for ent in all_entities:
            ent.refresh_from_db()

        self.assertEqual(ent_disasi_A.instances.count(), 1)
        self.assertEqual(ent_disasi_A.attributes.source_updated_at.date().isoformat(), "2024-04-05")

        for ent in [ent_disasi_B, ent_disasi_C, ent_disasi_merged_1]:
            self.assertEqual(ent.instances.count(), 1)
            self.assertEqual(ent.attributes.source_updated_at.date().isoformat(), DEFAULT_CREATED_AT_STR)

        self.assertEqual(ent_disasi_merged_2.instances.count(), 2)
        reg_disasi_merged_2 = ent_disasi_merged_2.attributes
        self.assertEqual(reg_disasi_merged_2.source_updated_at.date().isoformat(), "2024-04-05")
        catt_disasi_merged_2 = ent_disasi_merged_2.instances.get(form=self.form_catt)
        self.assertEqual(catt_disasi_merged_2.uuid, DISASI_MAKULO_CATT)
        self.assertFalse(catt_disasi_merged_2.deleted)

        # Audit trail is logged on the uploaded instance (soft-deleted merged source)
        content_type = ContentType.objects.get_by_natural_key("iaso", "instance")
        reg_disasi_A = ent_disasi_A.attributes
        modifications = Modification.objects.filter(
            object_id=reg_disasi_A.id,
            content_type=content_type,
            source=BULK_UPLOAD,
        )
        self.assertEqual(len(modifications), 1)
        modif = modifications[0]
        self.assertEqual(modif.past_value[0]["fields"]["source_updated_at"].split("T")[0], DEFAULT_CREATED_AT_STR)
        self.assertEqual(modif.new_value[0]["fields"]["source_updated_at"].split("T")[0], "2024-04-05")

    # WC2-580: Don't break on duplicate uuid if they're soft deleted
    # Scenarios:
    # - 1 active, 1 deleted -> take the active one
    # - 0 active, 1 delete -> covered by test_soft_deleted_entity
    # - 0 active, 2 deleted -> take the most "correc" deleted one
    # - More than 1 active, n deleted -> take an active one, log Sentry exception
    def test_duplicate_uuids_1_active_1_deleted(self):
        # Create active + soft-deleted entity Disasi with same uuid
        ent_active = create_entity_with_registration(self, name="Disasi Active", uuid=DISASI_MAKULO_REGISTRATION)
        # create it with a different uuid to avoid clash on instance uuid
        ent_deleted = create_entity_with_registration(self, name="Disasi Deleted", uuid=uuid.uuid4(), deleted=True)
        # then set it to same uuid as active entity
        ent_deleted.uuid = DISASI_MAKULO_REGISTRATION
        ent_deleted.save()

        # Only add data for Disasi to avoid confusion
        zip_path = f"/tmp/{DISASI_ONLY_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(DISASI_ONLY_TABLET_DIR), CORRECT_FILES_FOR_DISASI_ONLY_ZIP)
        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.api_import.refresh_from_db()
        self.assertFalse(self.api_import.has_problem)

        # Active entity was updated, deleted one stays the same
        self.assertEqual(ent_active.instances.count(), 2)
        self.assertEqual(ent_deleted.instances.count(), 1)

    def test_duplicate_uuids_0_active_2_deleted(self):
        # Create two soft-deleted entities Disasi with same uuid.
        # Make the 1st one the more "correct" one.
        ent1 = create_entity_with_registration(self, name="Disasi 1", uuid=DISASI_MAKULO_REGISTRATION, deleted=True)
        ent2 = create_entity_with_registration(self, name="Disasi 2", uuid=uuid.uuid4(), deleted=True)
        ent2.uuid = DISASI_MAKULO_REGISTRATION
        ent2.save()
        attrs = ent2.attributes
        attrs.file = ""
        attrs.save()

        # Only add data for Disasi to avoid confusion
        zip_path = f"/tmp/{DISASI_ONLY_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(DISASI_ONLY_TABLET_DIR), CORRECT_FILES_FOR_DISASI_ONLY_ZIP)
        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.api_import.refresh_from_db()
        self.assertFalse(self.api_import.has_problem)

        # New instance was added to the more correct, second entity
        self.assertEqual(ent1.instances.count(), 2)
        self.assertEqual(ent2.instances.count(), 1)

    @mock.patch("iaso.api.instances.views.logger")
    def test_duplicate_uuids_multiple_active(self, mock_logger):
        # Create two active Disasi with same uuid
        ent1 = create_entity_with_registration(self, name="Disasi 1", uuid=DISASI_MAKULO_REGISTRATION)
        ent2 = create_entity_with_registration(self, name="Disasi 2", uuid=uuid.uuid4())
        ent2.uuid = DISASI_MAKULO_REGISTRATION
        ent2.save()

        # Only add data for Disasi to avoid confusion
        zip_path = f"/tmp/{DISASI_ONLY_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(DISASI_ONLY_TABLET_DIR), CORRECT_FILES_FOR_DISASI_ONLY_ZIP)
        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )

        # The job passes without error
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.api_import.refresh_from_db()
        self.assertFalse(self.api_import.has_problem)

        # One of the 2 entities was updated, we get notified with a Sentry
        self.assertEqual(ent1.instances.count() + ent2.instances.count(), 3)
        err_msg = f"Multiple non-deleted entities for UUID {ent1.uuid}, entity_type_id {self.default_entity_type.id}"
        mock_logger.error.assert_called_once_with(err_msg)

    def test_duplicate_instance_uuids_fail_the_import(self):
        # Two existing instances with the same uuid as one in the zip: the import fails
        # (MultipleObjectsReturned) rather than silently updating one of them.
        ent1 = create_entity_with_registration(self, name="Disasi 1", uuid=DISASI_MAKULO_REGISTRATION)
        ent2 = create_entity_with_registration(self, name="Disasi 2", uuid=uuid.uuid4())
        m.Instance.objects.filter(id=ent2.attributes_id).update(uuid=DISASI_MAKULO_REGISTRATION)

        zip_path = f"/tmp/{DISASI_ONLY_TABLET_DIR}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(DISASI_ONLY_TABLET_DIR), CORRECT_FILES_FOR_DISASI_ONLY_ZIP)
        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id, project_id=self.project.id, task=self.task, _immediate=True
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.ERRORED)
        self.api_import.refresh_from_db()
        self.assertTrue(self.api_import.has_problem)
        self.assertIn("MultipleObjectsReturned", self.api_import.exception)

        # The instances transaction was rolled back
        self.assertEqual(ent1.instances.count() + ent2.instances.count(), 2)

    def test_storage_logs(self):
        entity_uuid = "5475bfcf-5a3f-4170-9d88-245d89352362"
        files_for_zip = [
            "instances.json",
            "storageLogs.json",
            entity_uuid,  # the folder with XML submission
        ]
        zip_path = f"/tmp/{entity_uuid}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir("storage_logs"), files_for_zip)
        save_file_to_api_import(self.api_import, zip_path)

        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.count(), 0)
        self.assertEqual(m.StorageDevice.objects.count(), 0)
        self.assertEqual(m.StorageLogEntry.objects.count(), 0)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # Instances (Submissions) + Entity were created
        self.assertEqual(m.Entity.objects.count(), 1)
        entity = m.Entity.objects.get(uuid=entity_uuid)
        self.assertEqual(m.Instance.objects.count(), 1)
        instance = m.Instance.objects.get(uuid=entity_uuid)

        # Storage logs
        self.assertEqual(m.StorageDevice.objects.count(), 1)
        self.assertEqual(m.StorageLogEntry.objects.count(), 2)
        storage_device = m.StorageDevice.objects.first()
        self.assertEqual(storage_device.type, "NFC")
        self.assertEqual(storage_device.org_unit_id, 1)
        self.assertEqual(storage_device.entity, entity)

        reset_log = m.StorageLogEntry.objects.get(operation_type="RESET")
        self.assertEqual(reset_log.org_unit_id, 1)
        self.assertIsNone(reset_log.entity)

        write_log = m.StorageLogEntry.objects.get(operation_type="WRITE_PROFILE")
        self.assertEqual(write_log.org_unit_id, 1)
        self.assertEqual(write_log.entity, entity)
        self.assertEqual(list(write_log.instances.all()), [instance])

    def test_change_requests(self):
        zip_path = "/tmp/change_request.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            add_to_zip(zipf, zip_fixture_dir(), ["changeRequests.json"])
        save_file_to_api_import(self.api_import, zip_path)

        self.assertEqual(m.OrgUnitChangeRequest.objects_include_deleted.count(), 0)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)
        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        self.assertEqual(m.OrgUnitChangeRequest.objects_include_deleted.count(), 1)
        ou_change_req = m.OrgUnitChangeRequest.objects_include_deleted.first()
        self.assertEqual(ou_change_req.old_name, "LaLaland")
        self.assertEqual(ou_change_req.new_name, "LaLaland Edited")
        self.assertEqual(ou_change_req.org_unit_id, 1)
        self.assertEqual(ou_change_req.created_by, self.user)

    def test_instance_without_entity_creation(self):
        zip_path = "/tmp/instance_without_entity.zip"

        # Create instances.json without entity references
        instance_timestamp = datetime.datetime(2024, 4, 5, 14, 9, 10, tzinfo=pytz.UTC)
        instances_data = [
            {
                "id": "standalone-instance-uuid-1234",
                "created_at": int(instance_timestamp.timestamp() * 1000),
                "updated_at": int(instance_timestamp.timestamp() * 1000),
                "file": "/storage/test/standalone_instance.xml",
                "name": "Enregistrement",
                "formId": "1",
                "orgUnitId": "1",
            }
        ]

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(instances_data))

            with open("iaso/fixtures/instance_form_1_1.xml", "rb") as xml_file:
                zipf.writestr("standalone-instance-uuid-1234/standalone_instance.xml", xml_file.read())

        save_file_to_api_import(self.api_import, zip_path)

        self.assertEqual(m.Entity.objects.count(), 0)
        self.assertEqual(m.Instance.objects.count(), 0)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # check Task status and result
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.api_import.refresh_from_db()
        self.assertEqual(self.api_import.import_type, "bulk")
        self.assertFalse(self.api_import.has_problem)

        # No entities should be created since no entityUuid/entityTypeId provided
        self.assertEqual(m.Entity.objects.count(), 0)

        # But instance should be created without entity reference
        self.assertEqual(m.Instance.objects.count(), 1)
        instance = m.Instance.objects.first()
        self.assertEqual(instance.uuid, "standalone-instance-uuid-1234")
        self.assertIsNone(instance.entity)

    def test_instance_without_entity_update_scenario(self):
        zip_path = "/tmp/instance_without_entity_update.zip"

        # First create an instance without entity in the database directly
        with open("iaso/fixtures/instance_form_1_1.xml", "rb") as form_instance_file:
            instance = m.Instance.objects.create(
                uuid="no-entity-instance-uuid",
                entity=None,  # No entity reference
                form=self.form_registration,
                file=File(form_instance_file),
                json={"some": "data"},
                source_created_at=DEFAULT_CREATED_AT,
                source_updated_at=DEFAULT_CREATED_AT,
            )

        self.assertEqual(m.Instance.objects.count(), 1)
        self.assertIsNone(instance.entity)

        # Now create a bulk upload that tries to update this instance
        # initial_timestamp = datetime.datetime(2024, 4, 5, 14, 9, 10, tzinfo=pytz.UTC)
        updated_timestamp = datetime.datetime(2024, 4, 5, 14, 9, 20, tzinfo=pytz.UTC)
        updated_instances_data = [
            {
                "id": "no-entity-instance-uuid",
                "created_at": int(DEFAULT_CREATED_AT.timestamp() * 1000),
                "updated_at": int(updated_timestamp.timestamp() * 1000),  # Newer timestamp to trigger update
                "file": "/storage/test/no_entity_instance_updated.xml",
                "name": "Enregistrement",
                "formId": "1",
                "orgUnitId": "1",
            }
        ]

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(updated_instances_data))
            with open("iaso/fixtures/instance_form_1_1.xml", "rb") as xml_file:
                zipf.writestr("no-entity-instance-uuid/no_entity_instance_updated.xml", xml_file.read())

        save_file_to_api_import(self.api_import, zip_path)

        # This should work without AttributeError after our fix
        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        # Verify the task succeeded
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        # Still only one instance, but it should be updated
        self.assertEqual(m.Instance.objects.count(), 1)
        instance.refresh_from_db()
        self.assertIsNone(instance.entity)  # Still no entity

        # Verify the instance was actually updated with the newer timestamp
        self.assertEqual(instance.source_updated_at, updated_timestamp)
        self.assertEqual(instance.last_modified_by, self.user)

    def test_bulk_upload_duplicate_file_name_collision(self):
        """
        Test edge case where 2 instances reference the same file name in the zip upload.
        refs: SLEEP-1634
        """

        zip_path = "/tmp/bulk_upload_duplicate_file_name_collision.zip"

        instances_data = [
            {
                "id": "11111111-2222-3333-4444-555555555555",
                "created_at": int(DEFAULT_CREATED_AT.timestamp()),
                "updated_at": int(DEFAULT_CREATED_AT.timestamp()),
                "file": "/storage/test/same_name.xml",
                "name": "Enregistrement",
                "formId": str(self.form_registration.id),
                "orgUnitId": "1",
                "entityUuid": "11111111-2222-3333-4444-555555555555",
                "entityTypeId": str(self.default_entity_type.id),
            },
            {
                "id": "77777777-8888-9999-aaaa-bbbbbbbbbbbb",
                "created_at": int(DEFAULT_CREATED_AT.timestamp()),
                "updated_at": int(DEFAULT_CREATED_AT.timestamp()),
                "file": "/storage/test/same_name.xml",  # Same file name!
                "name": "Enregistrement",
                "formId": str(self.form_registration.id),
                "orgUnitId": "1",
                "entityUuid": "77777777-8888-9999-aaaa-bbbbbbbbbbbb",
                "entityTypeId": str(self.default_entity_type.id),
            },
        ]

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(instances_data))
            with open("iaso/fixtures/instance_form_1_1.xml", "rb") as xml_file:
                xml_content = xml_file.read()
                zipf.writestr("11111111-2222-3333-4444-555555555555/same_name.xml", xml_content)
                zipf.writestr("77777777-8888-9999-aaaa-bbbbbbbbbbbb/same_name.xml", xml_content)

        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.assertEqual(m.Instance.objects.count(), 2)
        instance1 = m.Instance.objects.get(uuid="11111111-2222-3333-4444-555555555555")
        instance2 = m.Instance.objects.get(uuid="77777777-8888-9999-aaaa-bbbbbbbbbbbb")

        self.assertEqual(m.Entity.objects.count(), 2)
        entity1 = m.Entity.objects.get(uuid="11111111-2222-3333-4444-555555555555")
        entity2 = m.Entity.objects.get(uuid="77777777-8888-9999-aaaa-bbbbbbbbbbbb")

        self.assertEqual(instance1.file_name, "same_name.xml")
        self.assertEqual(instance2.file_name, "same_name_dup_77777777-8888-9999-aaaa-bbbbbbbbbbbb.xml")

        self.assertEqual(entity1.attributes, instance1)
        self.assertEqual(entity2.attributes, instance2)

        # Verify physical files are attached to both
        self.assertTrue(instance1.file)
        self.assertTrue(instance2.file)

    def test_bulk_upload_file_name_collision_with_previous_upload(self):
        """
        Same as test_bulk_upload_duplicate_file_name_collision, but the file name is already used by
        an instance from a previous upload rather than by another instance of the same zip.
        refs: SLEEP-1634
        """
        previous_instance = m.Instance.objects.create(
            file_name="same_name.xml", uuid="11111111-2222-3333-4444-555555555555", project=self.project
        )

        zip_path = "/tmp/bulk_upload_file_name_collision_with_previous_upload.zip"
        uuid = "77777777-8888-9999-aaaa-bbbbbbbbbbbb"
        instances_data = [
            {
                "id": uuid,
                "created_at": int(DEFAULT_CREATED_AT.timestamp()),
                "updated_at": int(DEFAULT_CREATED_AT.timestamp()),
                "file": "/storage/test/same_name.xml",
                "name": "Enregistrement",
                "formId": str(self.form_registration.id),
                "orgUnitId": "1",
                "entityUuid": uuid,
                "entityTypeId": str(self.default_entity_type.id),
            },
        ]

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(instances_data))
            with open("iaso/fixtures/instance_form_1_1.xml", "rb") as xml_file:
                zipf.writestr(f"{uuid}/same_name.xml", xml_file.read())

        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.assertEqual(m.Instance.objects.count(), 2)
        previous_instance.refresh_from_db()
        self.assertEqual(previous_instance.file_name, "same_name.xml")
        new_instance = m.Instance.objects.get(uuid=uuid)
        self.assertEqual(new_instance.file_name, f"same_name_dup_{uuid}.xml")
        self.assertEqual(m.Entity.objects.get(uuid=uuid).attributes, new_instance)

    def test_bulk_upload_missing_file_key_error(self):
        """
        Test when an instance's XML file is missing from the zip archive
        refs: SLEEP-1634
        """
        zip_path = "/tmp/bulk_upload_missing_file_key_error.zip"

        instances_data = [
            {
                "id": "11111111-2222-3333-4444-555555555555",
                "created_at": int(DEFAULT_CREATED_AT.timestamp()),
                "updated_at": int(DEFAULT_CREATED_AT.timestamp()),
                "file": "/storage/test/valid_instance.xml",
                "name": "Enregistrement",
                "formId": str(self.form_registration.id),
                "orgUnitId": "1",
                "entityUuid": "11111111-2222-3333-4444-555555555555",
                "entityTypeId": str(self.default_entity_type.id),
            },
            {
                "id": "88888888-9999-aaaa-bbbb-cccccccccccc",
                "created_at": int(DEFAULT_CREATED_AT.timestamp()),
                "updated_at": int(DEFAULT_CREATED_AT.timestamp()),
                "file": "/storage/test/missing_instance.xml",
                "name": "Enregistrement",
                "formId": str(self.form_registration.id),
                "orgUnitId": "1",
                "entityUuid": "88888888-9999-aaaa-bbbb-cccccccccccc",
                "entityTypeId": str(self.default_entity_type.id),
            },
        ]

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(instances_data))
            with open("iaso/fixtures/instance_form_1_1.xml", "rb") as xml_file:
                xml_content = xml_file.read()
                # Only write the first (valid) file, do not write the missing_instance.xml file
                zipf.writestr("11111111-2222-3333-4444-555555555555/valid_instance.xml", xml_content)

        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.assertTrue(m.Instance.objects.filter(uuid="11111111-2222-3333-4444-555555555555").exists())
        instance1 = m.Instance.objects.get(uuid="11111111-2222-3333-4444-555555555555")
        self.assertTrue(instance1.file)

        self.assertTrue(m.Entity.objects.filter(uuid="11111111-2222-3333-4444-555555555555").exists())
        entity1 = m.Entity.objects.get(uuid="11111111-2222-3333-4444-555555555555")
        self.assertEqual(entity1.attributes, instance1)
        self.assertIsNone(entity1.deleted_at)

        # The faulty instance should have been deleted
        self.assertFalse(m.Instance.objects.filter(uuid="88888888-9999-aaaa-bbbb-cccccccccccc").exists())

        # The faulty entity should have been soft-deleted
        self.assertTrue(m.Entity.objects_include_deleted.filter(uuid="88888888-9999-aaaa-bbbb-cccccccccccc").exists())
        entity2 = m.Entity.objects_include_deleted.get(uuid="88888888-9999-aaaa-bbbb-cccccccccccc")
        self.assertIsNotNone(entity2.deleted_at)
        self.assertIsNone(entity2.attributes)

    def test_bulk_upload_missing_file_soft_deleted_entity(self):
        """
        Checks that the bulk upload deletes a new instance (without file/json) whose XML is missing from
        the zip archive, even when an already soft-deleted Entity (e.g. after a merge or a deletion) still
        references it as `attributes`, and that it detaches that Entity first.
        The default `Entity.objects` manager hides soft-deleted entities, but the PROTECT foreign key
        still applies to them, so they must be detached before deleting the instance.
        refs: SLEEP-1634
        """
        instance_uuid = "99999999-aaaa-bbbb-cccc-dddddddddddd"
        entity = m.Entity.objects.create(
            name="Soft-deleted participant",
            uuid=instance_uuid,
            entity_type=self.default_entity_type,
            account=m.Account.objects.first(),
            deleted_at=datetime.datetime.now(pytz.UTC),
        )
        instance = m.Instance.objects.create(
            uuid=instance_uuid,
            entity=entity,
            form=self.form_registration,
            source_created_at=DEFAULT_CREATED_AT,
            source_updated_at=DEFAULT_CREATED_AT,
        )
        entity.attributes = instance
        entity.save()
        self.assertFalse(m.Entity.objects.filter(attributes=instance).exists())

        zip_path = "/tmp/bulk_upload_missing_file_soft_deleted_entity.zip"
        instances_data = [
            {
                "id": instance_uuid,
                "created_at": int(DEFAULT_CREATED_AT.timestamp()),
                "updated_at": int(DEFAULT_CREATED_AT.timestamp()),
                "file": "/storage/test/missing_instance.xml",
                "name": "Enregistrement",
                "formId": str(self.form_registration.id),
                "orgUnitId": "1",
                "entityUuid": instance_uuid,
                "entityTypeId": str(self.default_entity_type.id),
            },
        ]
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("instances.json", json.dumps(instances_data))

        save_file_to_api_import(self.api_import, zip_path)

        process_mobile_bulk_upload(
            api_import_id=self.api_import.id,
            project_id=self.project.id,
            task=self.task,
            _immediate=True,
        )

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.SUCCESS)

        self.assertFalse(m.Instance.objects.filter(uuid=instance_uuid).exists())

        entity.refresh_from_db()
        self.assertIsNotNone(entity.deleted_at)
        self.assertIsNone(entity.attributes)

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the coordination notifications query the instances again")
    def test_submission_already_received_by_one_by_one_upload(self):
        """
        A project uses either one-by-one uploads (POST /api/instances/ then POST /sync/form_upload/) or zips. While it
        moves from the former to the latter, a device can have sent a submission's XML alone (its POST /api/instances/
        having failed), then send that submission again in a zip. The instance, found by its file name, is completed by
        the zip instead of duplicated.
        """
        # Setup: the XML alone, as an instance without uuid, entity nor data (no form to parse it with)
        registration_uuid = str(uuid.uuid4())
        with open(SUBMISSION_XML, "rb") as xml_file:
            xml_upload = SimpleUploadedFile(f"{registration_uuid}.xml", xml_file.read())
        self.client.post("/sync/form_upload/", {"xml_submission_file": xml_upload})
        received_alone = m.Instance.objects.get(file_name=f"{registration_uuid}.xml")
        self.assertEqual((received_alone.uuid, received_alone.entity, received_alone.json), (None, None, None))
        upload = self._prepare_upload(
            [self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid)]
        )

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert: the same instance, completed with the zip's metadata, and data parsed from its XML (stored again, in
        # the account's folder). Its entity is created, with it as reference instance.
        self.assertEqual(m.Instance.objects.count(), 1)
        account_folder = f"{self.account.short_sanitized_name}_{self.account.id}"
        self.assertEqual(
            instance_state(registration_uuid),
            {
                "id": received_alone.id,
                "entity": registration_uuid,
                "form": self.form_registration.id,
                "project": self.project.id,
                "org unit": self.org_unit.id,
                "created by": self.user.id,
                "file": f"{account_folder}/instances/{timezone.now():%Y_%m}/{registration_uuid}/{registration_uuid}.xml",
                "has data": True,
                "updated at": DEFAULT_CREATED_AT,
                "validation status": "",
                "deleted": False,
            },
        )
        self.assertEqual(
            entity_state(registration_uuid),
            {
                "deleted": False,
                "merged to": None,
                "reference instance": registration_uuid,
                "instances": [registration_uuid],
            },
        )
        # Queries: the batch's instances (`InstanceImportCache`) and file names lookups (2), found by its file name (1),
        # saved by `import_data()` (1), then twice with its XML and data (2). S3: the zip, then the XML stored again.
        self.assertEqual(profiler.table_counts()["iaso_instance"], 6)
        profiler.assertStorageCounts({"_open": 1, "exists": 1, "_save": 1})

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the coordination notifications query the instances again")
    def test_approved_instance_sent_again(self):
        """
        An instance already approved, sent again with newer data (e.g. edited on the device): this documents the current
        behaviour - it's updated with the new data, and stays approved, without its validation workflow being restarted.
        """
        # Setup: a registration, approved since, then sent again a day later
        registration_uuid = str(uuid.uuid4())
        submission = self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid)
        self._process(self._prepare_upload([submission]))
        m.Instance.objects.filter(uuid=registration_uuid).update(
            general_validation_status=ValidationWorkflowArtefactStatus.APPROVED
        )
        approved = instance_state(registration_uuid)
        a_day_later = DEFAULT_CREATED_AT + datetime.timedelta(days=1)
        upload = self._prepare_upload(
            [self._submission(registration_uuid, self.form_registration, registration_uuid, updated_at=a_day_later)]
        )

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert: updated in place with the new XML (stored next to the previous one), still approved
        updated = instance_state(registration_uuid)
        self.assertNotEqual(updated["file"], approved["file"])
        self.assertEqual(updated, {**approved, "file": updated["file"], "updated at": a_day_later})
        # Queries: the batch's instances (`InstanceImportCache`) and file names lookups (2) - where `import_data()` (which
        # leaves it out, as approved) and the task find it - then saved twice with its new XML and data (2). S3: the zip,
        # then the new XML: its name is taken by the previous one, so a 2nd HEAD for the name it's stored under.
        self.assertEqual(profiler.table_counts()["iaso_instance"], 4)
        profiler.assertStorageCounts({"_open": 1, "exists": 2, "_save": 1})

    def test_existing_instance_sent_again_without_its_xml(self):
        """
        An instance already received, sent again in a zip that lacks its XML: it's kept as it was, with its entity.
        Unlike a new instance whose XML is missing, which is deleted (see test_bulk_upload_missing_file_key_error).
        """
        # Setup: a registration received with its XML, then sent again (updated) without it
        registration_uuid = str(uuid.uuid4())
        self._process(
            self._prepare_upload(
                [self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid)]
            )
        )
        received = instance_state(registration_uuid)
        patient = entity_state(registration_uuid)
        a_day_later = DEFAULT_CREATED_AT + datetime.timedelta(days=1)
        upload = self._prepare_upload(
            [self._submission(registration_uuid, self.form_registration, registration_uuid, updated_at=a_day_later)],
            without_xml=[registration_uuid],
        )

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert: nothing changed
        self.assertEqual(instance_state(registration_uuid), received)
        self.assertEqual(entity_state(registration_uuid), patient)
        # Queries: the batch's instances (`InstanceImportCache`) and file names lookups (2) - where it's found - and
        # nothing else. S3: only the zip, nothing stored.
        self.assertEqual(profiler.table_counts()["iaso_instance"], 2)
        profiler.assertStorageCounts({"_open": 1})

    def test_new_followup_without_its_xml(self):
        """
        A new follow-up for a known patient, in a zip that lacks its XML: the follow-up is deleted, the patient's
        entity and registration are left untouched (it isn't the entity's reference instance).
        """
        # Setup: a patient registered, then a follow-up without its XML
        registration_uuid = str(uuid.uuid4())
        self._process(
            self._prepare_upload(
                [self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid)]
            )
        )
        registration = instance_state(registration_uuid)
        patient = entity_state(registration_uuid)
        followup_uuid = str(uuid.uuid4())
        upload = self._prepare_upload(
            [self._submission(followup_uuid, self.form_catt, entity_uuid=registration_uuid)],
            without_xml=[followup_uuid],
        )

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert: no follow-up, the rest unchanged
        self.assertIsNone(instance_state(followup_uuid))
        self.assertEqual(instance_state(registration_uuid), registration)
        self.assertEqual(entity_state(registration_uuid), patient)
        # Queries: the batch's instances (`InstanceImportCache`) and file names lookups (2), created by `import_data()`
        # (2) and saved (1), then deleted (1). S3: only the zip, nothing stored.
        self.assertEqual(profiler.table_counts()["iaso_instance"], 6)
        profiler.assertStorageCounts({"_open": 1})

    def _sku(self):
        """A stock keeping unit of the project, as the mobile app gets them."""
        sku = m.StockKeepingUnit.objects.create(
            name="Vaccine", short_name="VAC", account=self.user.iaso_profile.account
        )
        sku.projects.add(self.project)
        return sku

    def _stock_ledger_item(self, sku, submission_uuid, value, impact=StockImpacts.ADD):
        """One entry of a zip's stockLedgerItems.json: a stock movement recorded by the submission `submission_uuid`."""
        return {
            "id": str(uuid.uuid4()),
            "sku": sku.id,
            "org_unit": self.org_unit.id,
            "submission_id": submission_uuid,
            "question": "quantity",
            "value": value,
            "impact": impact,
        }

    def _stock_state(self, sku):
        """The stock of `sku` in `self.org_unit`: its ledger (sorted by value) and computed balance."""
        stock_item = m.StockItem.objects.filter(org_unit=self.org_unit, sku=sku).first()
        return {
            "ledger": sorted(
                m.StockLedgerItem.objects.filter(org_unit=self.org_unit, sku=sku).values_list(
                    "submission__uuid", "impact", "value", "created_by"
                ),
                key=lambda item: item[2],
            ),
            "balance": stock_item.value if stock_item else None,
        }

    def test_stock_ledger_items(self):
        """
        Stock movements recorded by submissions of the same zip: imported once the submissions are, each referring to
        its submission, and the org unit's stock balance computed.
        """
        # Setup: a registration and its follow-up, recording 10 vaccines received then 3 used
        sku = self._sku()
        registration_uuid, followup_uuid = str(uuid.uuid4()), str(uuid.uuid4())
        upload = self._prepare_upload(
            [
                self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid),
                self._submission(followup_uuid, self.form_catt, entity_uuid=registration_uuid),
            ],
            stock_ledger_items=[
                self._stock_ledger_item(sku, registration_uuid, 10),
                self._stock_ledger_item(sku, followup_uuid, 3, impact=StockImpacts.SUBTRACT),
            ],
        )

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert
        api_import, task = upload
        task.refresh_from_db()
        self.assertEqual(task.status, m.SUCCESS)
        self.assertEqual(
            self._stock_state(sku),
            {
                "ledger": [
                    (followup_uuid, StockImpacts.SUBTRACT, 3, self.user.id),
                    (registration_uuid, StockImpacts.ADD, 10, self.user.id),
                ],
                "balance": 7,
            },
        )
        # Queries, for each movement: is it already imported (1), saved - its `save()` checks again (2), then the
        # balance computed from the ledger: last reset, then sum (2)
        self.assertEqual(profiler.table_counts()["iaso_stockledgeritem"], 2 * 5)

    def test_stock_ledger_item_sent_again(self):
        """A stock movement already imported, sent again in another zip: it's skipped, the balance doesn't change."""
        # Setup: 10 vaccines received, imported, then the same zip sent again
        sku = self._sku()
        registration_uuid = str(uuid.uuid4())
        submissions = [self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid)]
        stock_ledger_items = [self._stock_ledger_item(sku, registration_uuid, 10)]
        self._process(self._prepare_upload(submissions, stock_ledger_items=stock_ledger_items))
        imported = self._stock_state(sku)
        upload = self._prepare_upload(submissions, stock_ledger_items=stock_ledger_items)

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert
        api_import, task = upload
        task.refresh_from_db()
        self.assertEqual(task.status, m.SUCCESS)
        self.assertEqual(self._stock_state(sku), imported)
        self.assertEqual(imported["balance"], 10)
        # Queries: is it already imported (1) - yes, skipped
        self.assertEqual(profiler.table_counts()["iaso_stockledgeritem"], 1)

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the coordination notifications query the instances again")
    def test_updated_followup_of_merged_entity(self):
        """
        A follow-up of a patient since merged into another, updated on a device that still has the merged patient: the
        follow-up is updated, the active patient's registration isn't (the follow-up isn't the reference instance).
        """
        # Setup: patient A registered with a follow-up, merged with B into C, then A's follow-up updated a day later
        registration_uuid, followup_uuid = str(uuid.uuid4()), str(uuid.uuid4())
        followup = self._submission(followup_uuid, self.form_catt, entity_uuid=registration_uuid)
        self._process(
            self._prepare_upload(
                [self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid), followup]
            )
        )
        ent_b = create_entity_with_registration(self, name="Patient B", uuid=str(uuid.uuid4()))
        ent_c = merge_entities(m.Entity.objects.get(uuid=registration_uuid), ent_b, {}, self.user)
        active_registration_uuid = entity_state(ent_c.uuid)["reference instance"]
        active_registration = instance_state(active_registration_uuid)
        received_followup = instance_state(followup_uuid)
        a_day_later = DEFAULT_CREATED_AT + datetime.timedelta(days=1)
        upload = self._prepare_upload([{**followup, "updated_at": int(a_day_later.timestamp())}])

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert: the follow-up updated, C's registration unchanged
        updated_followup = instance_state(followup_uuid)
        self.assertEqual(
            updated_followup, {**received_followup, "file": updated_followup["file"], "updated at": a_day_later}
        )
        self.assertEqual(instance_state(active_registration_uuid), active_registration)
        # Queries: the batch's instances (`InstanceImportCache`) and file names lookups (2) - where it's found - saved
        # twice with its new XML and data (2), then the merged patient's reference instance loaded, to see it's not this
        # follow-up (1). S3: the zip, then the new XML (its name is taken: a 2nd HEAD).
        self.assertEqual(profiler.table_counts()["iaso_instance"], 5)
        profiler.assertStorageCounts({"_open": 1, "exists": 2, "_save": 1})

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the coordination notifications query the instances again")
    def test_older_registration_update_of_merged_entity(self):
        """
        A registration of a patient since merged into another, updated on a device that still has the merged patient,
        but less recently than the active patient's registration: it's updated, the active patient's registration is
        kept (the most recent data wins).
        """
        # Setup: patient A merged with B into C, C's registration edited on the 5th, then A's registration updated on
        # the 2nd
        registration_uuid = str(uuid.uuid4())
        registration = self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid)
        self._process(self._prepare_upload([registration]))
        ent_b = create_entity_with_registration(self, name="Patient B", uuid=str(uuid.uuid4()))
        ent_c = merge_entities(m.Entity.objects.get(uuid=registration_uuid), ent_b, {}, self.user)
        active_registration_uuid = entity_state(ent_c.uuid)["reference instance"]
        m.Instance.objects.filter(uuid=active_registration_uuid).update(
            source_updated_at=DEFAULT_CREATED_AT + datetime.timedelta(days=4)
        )
        active_registration = instance_state(active_registration_uuid)
        merged_registration = instance_state(registration_uuid)
        a_day_later = DEFAULT_CREATED_AT + datetime.timedelta(days=1)
        upload = self._prepare_upload([{**registration, "updated_at": int(a_day_later.timestamp())}])

        # Exercise
        with QueryProfiler() as profiler:
            self._process(upload)

        # Assert: A's registration updated, C's kept
        updated = instance_state(registration_uuid)
        self.assertEqual(updated, {**merged_registration, "file": updated["file"], "updated at": a_day_later})
        self.assertEqual(instance_state(active_registration_uuid), active_registration)
        # Queries: as in test_updated_followup_of_merged_entity (5), plus the active patient's registration loaded, to
        # compare their dates (1). S3: the zip, then the new XML (its name is taken: a 2nd HEAD).
        self.assertEqual(profiler.table_counts()["iaso_instance"], 6)
        profiler.assertStorageCounts({"_open": 1, "exists": 2, "_save": 1})

    def test_unknown_project(self):
        """
        A bulk upload for a project that doesn't exist: the task fails and the import is flagged, nothing is imported.
        """
        # Setup
        registration_uuid = str(uuid.uuid4())
        api_import, task = self._prepare_upload(
            [self._submission(registration_uuid, self.form_registration, entity_uuid=registration_uuid)]
        )
        unknown_project_id = m.Project.objects.order_by("-id").first().id + 1

        # Exercise
        with QueryProfiler() as profiler:
            self._process((api_import, task), project_id=unknown_project_id)

        # Assert
        task.refresh_from_db()
        api_import.refresh_from_db()
        self.assertEqual((task.status, api_import.has_problem), (m.ERRORED, True))
        self.assertIn("Project matching query does not exist", api_import.exception)
        self.assertEqual(
            {"instances": m.Instance.objects.count(), "entities": m.Entity.objects.count()},
            {"instances": 0, "entities": 0},
        )
        # Stopped before reading the zip
        self.assertEqual(profiler.table_counts()["iaso_instance"], 0)
        profiler.assertStorageCounts({})


def in_memory_zip(entries):
    """`entries`: {zip entry name: bytes}, written in the given order - a name ending with "/" is a directory entry."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipf:
        for name, content in entries.items():
            zipf.writestr(name, content)
    return zipfile.ZipFile(buffer)


class GetDirectoryHandlersTest(SimpleTestCase):
    def test_maps_each_top_level_directory_to_its_files_in_zip_order(self):
        zip_ref = in_memory_zip(
            {
                "instances.json": b"[]",
                "orgUnits.json": b"[]",
                "uuid-1/": b"",
                "uuid-1/form.xml": b"<x/>",
                "uuid-1/photo.webp": b"img",
                "uuid-1/scan.pdf": b"pdf",
                "uuid-2/": b"",
                "uuid-2/form.xml": b"<x/>",
            }
        )

        self.assertEqual(
            get_directory_handlers(zip_ref),
            {
                "uuid-1": ["uuid-1/form.xml", "uuid-1/photo.webp", "uuid-1/scan.pdf"],
                "uuid-2": ["uuid-2/form.xml"],
            },
        )

    def test_directory_without_explicit_directory_entry(self):
        # Zips aren't required to contain "<uuid>/" entries (the mobile app writes them, other
        # zip tools may not) - the directory is then only implied by its files' paths.
        zip_ref = in_memory_zip({"uuid-1/form.xml": b"<x/>", "uuid-1/photo.webp": b"img"})

        self.assertEqual(get_directory_handlers(zip_ref), {"uuid-1": ["uuid-1/form.xml", "uuid-1/photo.webp"]})

    def test_empty_directory_is_still_listed(self):
        zip_ref = in_memory_zip({"uuid-1/": b""})

        self.assertEqual(get_directory_handlers(zip_ref), {"uuid-1": []})

    def test_nested_paths_are_ignored(self):
        # Only direct children of "<uuid>/" are attachments - like `zipfile.Path.iterdir()` used to list.
        zip_ref = in_memory_zip({"uuid-1/form.xml": b"<x/>", "uuid-1/nested/": b"", "uuid-1/nested/photo.webp": b"img"})

        self.assertEqual(get_directory_handlers(zip_ref), {"uuid-1": ["uuid-1/form.xml"]})

    def test_no_directories(self):
        zip_ref = in_memory_zip({"instances.json": b"[]", "orgUnits.json": b"[]"})

        self.assertEqual(get_directory_handlers(zip_ref), {})

    def test_reads_the_zip_index_once_regardless_of_instance_count(self):
        # Regression guard: listing each instance's directory with `zipfile.Path.iterdir()` scanned
        # every entry of the zip per instance (O(instances²) - ~16s for a 5000-instance zip).
        zip_ref = in_memory_zip({f"uuid-{i}/form.xml": b"<x/>" for i in range(100)})

        with mock.patch.object(zip_ref, "namelist", wraps=zip_ref.namelist) as namelist:
            handlers = get_directory_handlers(zip_ref)

        self.assertEqual(len(handlers), 100)
        namelist.assert_called_once()


class ProcessInstanceAttachmentsTest(TestCase):
    def test_creates_an_instance_file_per_non_xml_file(self):
        instance = m.Instance.objects.create(file_name="form.xml")
        zip_ref = in_memory_zip(
            {
                "uuid-1/": b"",
                "uuid-1/form.xml": b"<x/>",
                "uuid-1/photo.webp": b"img-content",
                "uuid-1/scan.pdf": b"pdf-content",
                "uuid-2/other.webp": b"not-mine",
            }
        )

        instance_files = process_instance_attachments(zip_ref, get_directory_handlers(zip_ref)["uuid-1"], instance)

        self.assertEqual([instance_file.name for instance_file in instance_files], ["photo.webp", "scan.pdf"])
        self.assertEqual(
            sorted(m.InstanceFile.objects.filter(instance=instance).values_list("name", flat=True)),
            ["photo.webp", "scan.pdf"],
        )
        contents = {}
        for instance_file in instance_files:
            with instance_file.file.open("rb") as f:
                contents[instance_file.name] = f.read()
        self.assertEqual(contents, {"photo.webp": b"img-content", "scan.pdf": b"pdf-content"})

    def test_no_attachments(self):
        instance = m.Instance.objects.create(file_name="form.xml")
        zip_ref = in_memory_zip({"uuid-1/": b"", "uuid-1/form.xml": b"<x/>"})

        self.assertEqual(process_instance_attachments(zip_ref, get_directory_handlers(zip_ref)["uuid-1"], instance), [])
        self.assertFalse(m.InstanceFile.objects.filter(instance=instance).exists())
