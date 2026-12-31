import uuid

from unittest import mock

from django.db import connection, connections
from django.test.utils import CaptureQueriesContext
from rest_framework import status

from iaso.api.instances.v2.common import lock, slot_key, taken_slot
from iaso.api.instances.v2.creation import save_instances
from iaso.tests.api.instances.v2.fixtures import URL, InstancesV2TestCase, requires_odk_cli


class InstancesV2LocksTestCase(InstancesV2TestCase):
    """What two concurrent requests would both do is locked, from the check to the save: seen from another connection,
    as the other request's."""

    def setUp(self):
        super().setUp()
        self.other_connection = connections["default"].copy()
        self.addCleanup(self.other_connection.close)

    def is_locked(self, key):
        with self.other_connection.cursor() as cursor:
            # released at once: its own transaction (autocommit)
            cursor.execute("SELECT pg_try_advisory_xact_lock(hashtext(%s))", [key])
            return not cursor.fetchone()[0]

    def test_lock(self):
        self.assertFalse(self.is_locked("a"))

        with CaptureQueriesContext(connection) as queries:
            lock(["b", "a", "b"])

        self.assertEqual([self.is_locked(key) for key in "abc"], [True, True, False])
        self.assertIn("ARRAY['a','b']", queries[0]["sql"].replace(", ", ","), "always in the same order: no deadlock")

    @requires_odk_cli
    def test_post_locks_the_uuids_and_the_slots(self):
        self.form.single_per_period = True
        self.form.save()
        uuids = [str(uuid.uuid4()), str(uuid.uuid4())]
        keys = [f"instance_uuid:{instance_uuid}" for instance_uuid in uuids]
        keys += [slot_key(self.form.id, self.antwerp.id, period) for period in ("202611", "202612")]
        locked = []

        def save(*args, **kwargs):
            locked.extend(self.is_locked(key) for key in keys)
            return save_instances(*args, **kwargs)

        with mock.patch("iaso.api.instances.v2.views.save_instances", side_effect=save):
            response = self.post(
                self.payload(ref="a", uuid=uuids[0]), self.payload(ref="b", uuid=uuids[1], period="202612")
            )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(locked, [True] * 4, keys)

    @requires_odk_cli
    def test_patch_locks_the_slot_before_checking_it(self):
        self.form.single_per_period = True
        self.form.save()
        instance = self.create()
        locked = []

        def check(form, org_unit_id, period):
            locked.append(self.is_locked(slot_key(form.id, org_unit_id, period)))
            return taken_slot(form, org_unit_id, period)

        with mock.patch("iaso.api.instances.v2.edition.taken_slot", side_effect=check):
            response = self.client.patch(f"{URL}{instance.id}/", {"period": "202612"}, format="json")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(locked, [True])

    @requires_odk_cli
    def test_patch_locks_the_instance_it_reads(self):
        instance = self.create()

        with CaptureQueriesContext(connection) as queries:
            self.assertJSONResponse(
                self.client.patch(f"{URL}{instance.id}/", {"period": "202612"}, format="json"), status.HTTP_200_OK
            )

        locking = [query["sql"] for query in queries if 'FOR UPDATE OF "iaso_instance"' in query["sql"]]
        self.assertEqual(len(locking), 1, "a PATCH at the same time would overwrite this one")
