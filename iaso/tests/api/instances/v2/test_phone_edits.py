import datetime

from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework import status

from iaso import models as m
from iaso.tasks.process_mobile_bulk_upload import update_instance_file_if_needed
from iaso.tests.api.instances.v2.fixtures import URL, InstancesV2TestCase, requires_odk_cli


HOUR = datetime.timedelta(hours=1)


@requires_odk_cli
class InstancesV2PhoneEditsTestCase(InstancesV2TestCase):
    """An instance written with the API and edited on a phone, which synchronises later: the later edit wins."""

    def setUp(self):
        super().setUp()
        self.instance = self.create()
        with self.instance.file.open("rb") as file:
            self.phone_xml = file.read().replace(b"<population>3<", b"<population>7<")

    def saved_two_hours_ago(self):
        m.Instance.objects.filter(id=self.instance.id).update(source_updated_at=timezone.now() - 2 * HOUR)
        self.instance.refresh_from_db()

    def patch(self, body):
        response = self.client.patch(f"{URL}{self.instance.id}/", body, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.instance.refresh_from_db()

    def synchronise_phone_edit(self, edited_at):
        """The phone's edit (7 people), as the bulk upload saves it."""
        update_instance_file_if_needed(
            self.instance,
            edited_at.timestamp(),
            ContentFile(self.phone_xml, name="phone.xml"),
            self.user,
            xml_content=self.phone_xml,
        )
        self.instance.refresh_from_db()

    def assertPopulation(self, expected, message):
        self.assertEqual(self.instance.json["population"], expected, message)

    def test_created_then_edited_on_a_phone(self):
        self.assertAlmostEqual(self.instance.source_updated_at, timezone.now(), delta=datetime.timedelta(minutes=1))

        self.synchronise_phone_edit(timezone.now() - HOUR)
        self.assertPopulation("3", "older than the instance: ignored")

        self.synchronise_phone_edit(timezone.now() + HOUR)
        self.assertPopulation("7", "newer: applied")

    def test_patched_answers_against_a_phone_edit(self):
        self.saved_two_hours_ago()
        self.patch({"content": {"population": 5}})

        self.synchronise_phone_edit(timezone.now() - HOUR)
        self.assertPopulation("5", "made before the PATCH: ignored")

        self.synchronise_phone_edit(timezone.now() + HOUR)
        self.assertPopulation("7", "made after the PATCH: applied")

    def test_org_unit_or_period_alone_keeps_the_answers_of_the_phone(self):
        for body in ({"org_unit_id": self.brussels.id}, {"period": "202612"}, {"period": "202610", "content": {}}):
            with self.subTest(body=body):
                self.saved_two_hours_ago()
                before = self.instance.source_updated_at
                self.patch(body)
                self.assertEqual(self.instance.source_updated_at, before)

        self.synchronise_phone_edit(timezone.now() - HOUR)
        self.assertPopulation("7", "made before the PATCH, on answers it didn't change: applied")
        self.assertEqual((self.instance.org_unit, self.instance.period), (self.brussels, "202610"))
