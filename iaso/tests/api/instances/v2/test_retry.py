import copy
import uuid

from unittest import mock

from django.utils import timezone
from rest_framework import status

from iaso import models as m
from iaso.api.instances.v2.creation import recheck_under_lock
from iaso.tests.api.instances.v2.fixtures import (
    HOUSEHOLD_SURVEY,
    InstancesV2TestCase,
    create_form_version,
    requires_odk_cli,
)
from iaso.tests.api.instances.v2.test_create_entities import REGISTRATION_SURVEY


@requires_odk_cli
class InstancesV2RetryTestCase(InstancesV2TestCase):
    """An instance sent again with its uuid: `unchanged` if nothing differs, so that a client can retry after a
    timeout; refused otherwise, so that no change is lost silently."""

    def setUp(self):
        super().setUp()
        self.sent = self.payload(
            uuid=str(uuid.uuid4()),
            project_id=self.project.id,
            source_created_at="2026-11-01T08:00:00.123Z",
            location={"latitude": 0, "longitude": 4.4, "accuracy": 5},
            content={"child": [{"child_name": "Bob", "child_age": 2}, {"child_name": "Eve"}]},
        )
        self.assertJSONResponse(self.post(self.sent), status.HTTP_201_CREATED)
        self.instance = m.Instance.objects.get()

    def assertUnchanged(self, payload, instance=None):
        count = m.Instance.objects.count()
        data = self.assertJSONResponse(self.post(payload), status.HTTP_201_CREATED)
        result = data["results"][0]
        self.assertEqual((result["status"], result["id"]), ("unchanged", (instance or self.instance).id))
        self.assertEqual(m.Instance.objects.count(), count)
        return result

    def assertConflict(self, payload, message):
        updated_at = m.Instance.objects.get(uuid=payload["uuid"]).updated_at
        data = self.assertJSONResponse(self.post(payload), status.HTTP_400_BAD_REQUEST)
        self.assertEqual(data["results"][0]["errors"], [{"code": "CONFLICT", "field": "uuid", "message": message}])
        self.assertEqual(m.Instance.objects.get(uuid=payload["uuid"]).updated_at, updated_at)

    def test_the_same_again(self):
        self.assertUnchanged(self.sent)
        # what is optional and not sent isn't another value
        self.assertUnchanged({k: v for k, v in self.sent.items() if k not in ("location", "source_created_at")})

    def test_anything_different_is_refused(self):
        malaria = m.Project.objects.create(name="Belgium malaria", app_id="be.malaria", account=self.account)
        self.form.projects.add(malaria)
        self.district.projects.add(malaria)
        content = self.sent["content"]
        bob, eve = content["child"]
        location = self.sent["location"]
        cases = [
            ({"form_id": self.same_form().id}, "form_id"),
            ({"org_unit_id": self.brussels.id}, "org_unit_id"),
            ({"period": "202612"}, "period"),
            ({"project_id": malaria.id}, "project_id"),
            ({"source_created_at": "2026-11-01T08:00:01Z"}, "source_created_at"),
            ({"location": {**location, "longitude": 5}}, "location"),
            ({"location": {**location, "accuracy": 6}}, "location"),
            ({"entity": {"entity_type_id": self.entity_type().id}}, "entity"),
            ({"content": {**content, "population": 4}}, "content"),
            ({"content": {**content, "population": None}}, "content"),
            ({"content": {k: v for k, v in content.items() if k != "population"}}, "content"),
            ({"content": {**content, "child": [bob]}}, "content"),
            ({"content": {**content, "child": [bob, eve, {"child_name": "Paul"}]}}, "content"),
            ({"content": {**content, "child": [{"child_name": "Bob"}, eve]}}, "content"),
            ({"content": {k: v for k, v in content.items() if k != "child"}}, "content"),
            ({"period": "202612", "content": {**content, "population": 4}}, "period, content"),
        ]
        for changes, names in cases:
            with self.subTest(changes=changes):
                self.assertConflict(
                    {**self.sent, **changes},
                    f"Instance {self.instance.id} has this uuid with another {names}: use PATCH to change it",
                )

    def same_form(self):
        """Another form with the same questions."""
        form = m.Form.objects.create(name="Household (copy)", period_type="MONTH")
        form.projects.add(self.project)
        form.org_unit_types.add(self.district)
        create_form_version(form)
        return form

    def entity_type(self):
        return m.EntityType.objects.create(name="Child", account=self.account, reference_form=self.form)

    def test_a_deleted_instance(self):
        self.instance.soft_delete()

        self.assertConflict(
            self.sent,
            f"Instance {self.instance.id} has this uuid and is deleted: restore it, or send another uuid",
        )

        self.instance.restore()
        self.assertUnchanged(self.sent)

    def test_a_deleted_duplicate_is_ignored(self):
        # two instances with one uuid: only in old data
        duplicate = self.create(content=self.sent["content"])
        fields = ("uuid", "location", "accuracy", "source_created_at")
        m.Instance.objects.filter(id=duplicate.id).update(**{name: getattr(self.instance, name) for name in fields})
        self.instance.soft_delete()

        self.assertUnchanged(self.sent, instance=duplicate)

    def test_after_a_new_form_version(self):
        survey = copy.deepcopy(HOUSEHOLD_SURVEY)
        survey["version"] = "2026120101"
        survey["children"].insert(
            0, {"type": "text", "name": "phone", "label": "Phone", "bind": {"required": "true()"}}
        )
        create_form_version(self.form, survey)

        # sent without `_version`: the instance is of the version of the time
        self.assertUnchanged(self.sent)
        self.assertConflict(
            {**self.sent, "content": {**self.sent["content"], "population": 4}},
            f"Instance {self.instance.id} has this uuid with another content: use PATCH to change it",
        )
        moved = {**self.sent["content"], "phone": "", "_version": "2026120101"}
        self.assertConflict(
            {**self.sent, "content": moved},
            f"Instance {self.instance.id} has this uuid with another content: use PATCH to change it",
        )

    def test_location_replaced_by_the_answer_of_the_location_question(self):
        m.Form.objects.filter(id=self.form.id).update(location_field="head_name")
        m.Instance.objects.filter(id=self.instance.id).update(location=None)

        self.assertUnchanged(self.sent)

    def test_a_computed_value_that_changed_since(self):
        self.instance.json["visit_hour"] = "99"
        self.instance.save()

        self.assertUnchanged(self.sent)

    def test_saved_with_more_answers_by_a_concurrent_request(self):
        sent = {**self.sent, "uuid": str(uuid.uuid4())}
        content = sent["content"]
        more = {**sent, "content": {**content, "child": [*content["child"], {"child_name": "Paul"}]}}
        competing = []

        def recheck(batch, prepared):
            if not competing:
                competing.append("another request, saving first")
                self.assertJSONResponse(self.post(more), status.HTTP_201_CREATED)
            return recheck_under_lock(batch, prepared)

        with mock.patch("iaso.api.instances.v2.views.recheck_under_lock", side_effect=recheck):
            data = self.assertJSONResponse(self.post(sent), status.HTTP_400_BAD_REQUEST)

        self.assertEqual([e["code"] for e in data["results"][0]["errors"]], ["CONFLICT"])
        self.assertEqual(len(m.Instance.objects.get(uuid=sent["uuid"]).json["child"]), 3, "only the first")


@requires_odk_cli
class InstancesV2RetryEntityTestCase(InstancesV2TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.registration = m.Form.objects.create(name="Child registration")
        cls.registration.projects.add(cls.project)
        cls.registration.org_unit_types.add(cls.district)
        create_form_version(cls.registration, REGISTRATION_SURVEY)
        cls.child = m.EntityType.objects.create(name="Child", account=cls.account, reference_form=cls.registration)

    def registering(self, **entity):
        return {
            "uuid": str(uuid.uuid4()),
            "form_id": self.registration.id,
            "org_unit_id": self.antwerp.id,
            "entity": {"entity_type_id": self.child.id, **entity},
            "content": {"child_name": "Bob"},
        }

    def following(self, entity_uuid):
        entity = {"uuid": entity_uuid, "entity_type_id": self.child.id}
        return self.payload(ref="follow-up", uuid=str(uuid.uuid4()), entity=entity)

    def results(self, *payloads, expected_status=status.HTTP_201_CREATED):
        return self.assertJSONResponse(self.post(*payloads), expected_status)["results"]

    def test_registration_and_follow_up(self):
        entity_uuid = str(uuid.uuid4())
        sent = [self.registering(uuid=entity_uuid), self.following(entity_uuid)]
        self.results(*sent)

        again = self.results(*sent)

        self.assertEqual([(r["status"], r["entity_uuid"]) for r in again], [("unchanged", entity_uuid)] * 2)
        self.assertEqual((m.Entity.objects.count(), m.Instance.objects.count()), (1, 2))

    def test_the_uuid_generated_the_first_time(self):
        sent = self.registering()
        first = self.results(sent)[0]

        again = self.results(sent)[0]

        self.assertEqual((again["status"], again["entity_uuid"]), ("unchanged", first["entity_uuid"]))
        self.assertEqual(str(m.Entity.objects.get().uuid), first["entity_uuid"])

    def test_the_uuid_generated_by_a_concurrent_request(self):
        sent = self.registering()
        first = []

        def recheck(batch, prepared):
            if not first:
                first.append(None)
                first[0] = self.results(sent)[0]
            return recheck_under_lock(batch, prepared)

        with mock.patch("iaso.api.instances.v2.views.recheck_under_lock", side_effect=recheck):
            again = self.results(sent)[0]

        self.assertEqual((again["status"], again["entity_uuid"]), ("unchanged", first[0]["entity_uuid"]))

    def test_another_entity(self):
        entity_uuid = str(uuid.uuid4())
        sent = self.registering(uuid=entity_uuid)
        self.results(sent)
        other = m.Entity.objects.create(entity_type=self.child, account=self.account)
        bad_request = status.HTTP_400_BAD_REQUEST

        for entity, field in ((str(other.uuid), "entity.uuid"), (str(uuid.uuid4()), "uuid")):
            with self.subTest(entity=entity):
                changed = {**sent, "entity": {"entity_type_id": self.child.id, "uuid": entity}}
                errors = self.results(changed, expected_status=bad_request)[0]["errors"]
                self.assertEqual([(e["code"], e["field"]) for e in errors], [("CONFLICT", field)])
        # the entity registered again, by another instance
        errors = self.results({**sent, "uuid": str(uuid.uuid4())}, expected_status=bad_request)[0]["errors"]
        self.assertEqual([(e["code"], e["field"]) for e in errors], [("CONFLICT", "entity.uuid")])

    def test_follow_up_of_an_entity_merged_into_another(self):
        active = m.Entity.objects.create(entity_type=self.child, account=self.account)
        merged = m.Entity.objects.create(
            entity_type=self.child, account=self.account, merged_to=active, deleted_at=timezone.now()
        )
        sent = self.following(str(merged.uuid))
        self.results(sent)
        self.assertEqual(m.Instance.objects.get().entity, active)

        self.assertEqual(self.results(sent)[0]["status"], "unchanged")
