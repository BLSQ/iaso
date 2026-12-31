import json
import uuid

from unittest import mock

from django.core.files.base import ContentFile
from django.test import override_settings
from lxml import etree
from rest_framework import status

from hat.api_import.models import APIImport
from hat.audit.models import INSTANCE_API, Modification
from iaso import models as m
from iaso.api.instances.v2.creation import recheck_under_lock
from iaso.odk.instance_editor import InstanceEditorBusy
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_PERMISSION, CORE_SUBMISSIONS_UPDATE_PERMISSION
from iaso.tests.api.instances.v2.fixtures import (
    LOOKUP_SURVEY,
    URL,
    VERSION,
    InstancesV2TestCase,
    create_form_version,
    requires_odk_cli,
)


class InstancesV2CreateTestCase(InstancesV2TestCase):
    def assertRefused(self, response, expected_results):
        """400, every instance's status and errors (`code`, `field`), and nothing saved."""
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            [
                (result["ref"], result["status"], [(e["code"], e["field"]) for e in result.get("errors", [])])
                for result in data["results"]
            ],
            expected_results,
        )
        self.assertFalse(m.Instance.objects.exists(), "a refused request must not save anything")
        self.assertResponseCompliantToSwagger(data, "InstancesV2CreateResponse")
        return data

    @requires_odk_cli
    def test_creates_an_instance(self):
        instance_uuid = str(uuid.uuid4())
        response = self.post(
            self.payload(
                uuid=instance_uuid,
                location={"latitude": 51.2, "longitude": 4.4, "altitude": 10, "accuracy": 5},
                source_created_at="2026-11-01T08:00:00Z",
                content={"child": [{"child_name": "Bob", "child_age": 4}, {"child_name": "Eve"}]},
            )
        )

        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertResponseCompliantToSwagger(data, "InstancesV2CreateResponse")
        instance = m.Instance.objects.get()
        self.assertEqual(data.pop("import_id"), instance.api_import_id)
        self.assertEqual(
            data,
            {
                "results": [
                    {
                        "ref": "row-1",
                        "status": "created",
                        "id": instance.id,
                        "uuid": instance_uuid,
                        "form_version": VERSION,
                    }
                ]
            },
        )
        self.assertEqual(instance.uuid, instance_uuid)
        self.assertEqual(
            (instance.form, instance.org_unit, instance.project, instance.period, instance.form_version),
            (self.form, self.antwerp, self.project, "202611", self.form_version),
        )
        self.assertEqual((instance.created_by, instance.last_modified_by), (self.user, self.user))
        self.assertEqual(instance.source_created_at.isoformat(), "2026-11-01T08:00:00+00:00")
        self.assertEqual((instance.location.y, instance.location.x, instance.location.z), (51.2, 4.4, 10))
        self.assertEqual(float(instance.accuracy), 5.0)
        self.assertEqual(instance.json["head_name"], "Alice")
        self.assertEqual(instance.json["population"], "3")
        self.assertEqual(instance.json["double_population"], "6")
        self.assertEqual(
            instance.json["child"],
            [{"child_name": "Bob", "child_age": "4"}, {"child_name": "Eve", "child_age": ""}],
        )
        self.assertEqual(instance.json["children_count"], "2")
        self.assertEqual(instance.json["instanceID"], f"uuid:{instance_uuid}")
        self.assertEqual(instance.json["_version"], VERSION)
        xml = etree.fromstring(instance.file.read())
        self.assertEqual(xml.findtext("meta/instanceID"), f"uuid:{instance_uuid}")
        modification = Modification.objects.get(object_id=str(instance.id))
        self.assertEqual((modification.source, modification.user), (INSTANCE_API, self.user))

    @requires_odk_cli
    def test_the_org_unit_context_is_injected(self):
        self.post(self.payload(org_unit_id=self.brussels.id, content={"district_code": "BXL"}))

        instance = m.Instance.objects.get()
        self.assertEqual(instance.json["current_ou_name"], "Brussels")
        # relevant because of it
        self.assertEqual(instance.json["district_code"], "BXL")

        response = self.post(self.payload(ref="antwerp", uuid=str(uuid.uuid4()), content={"district_code": "A"}))
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            data["results"][0]["errors"],
            [
                {
                    "code": "NOT_RELEVANT",
                    "field": "content.district_code",
                    "message": "Not relevant",
                    "question": "district_code",
                    "answer": "A",
                }
            ],
        )

    @requires_odk_cli
    def test_several_instances_all_or_nothing(self):
        response = self.post(
            self.payload(),
            self.payload(ref="row-2", content={"child": [{"child_age": 7}]}),
            self.payload(ref="row-3", content={"population": -1}),
        )

        data = self.assertRefused(
            response,
            [
                ("row-1", "valid", []),
                (
                    "row-2",
                    "refused",
                    [("REQUIRED", "content.child[1].child_name"), ("CONSTRAINT", "content.child[1].child_age")],
                ),
                ("row-3", "refused", [("CONSTRAINT", "content.population")]),
            ],
        )
        self.assertEqual(
            data["results"][1]["errors"][1],
            {
                "code": "CONSTRAINT",
                "field": "content.child[1].child_age",
                "message": "Under 5 only",
                "question": "child/child_age",
                "answer": "7",
            },
        )

        response = self.post(self.payload(), self.payload(ref="row-2", content={"population": 4}))
        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual([result["status"] for result in data["results"]], ["created", "created"])
        self.assertEqual(sorted(m.Instance.objects.values_list("json__population", flat=True)), ["3", "4"])

    @requires_odk_cli
    def test_calculates_are_accepted_when_they_match(self):
        response = self.post(self.payload(content={"double_population": "6.0", "children_count": 0}))
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

        m.Instance.objects.all().delete()
        response = self.post(self.payload(content={"double_population": 7}))
        data = self.assertRefused(
            response, [("row-1", "refused", [("CALCULATION_MISMATCH", "content.double_population")])]
        )
        self.assertEqual(
            (data["results"][0]["errors"][0]["answer"], data["results"][0]["errors"][0]["expected"]), ("7", "6")
        )

    @requires_odk_cli
    def test_pulldata_reads_the_forms_csv_attachment(self):
        """`pulldata('districts', ...)` reads the form's `districts.csv`, as Collect does."""
        form = m.Form.objects.create(name="Lookup", period_type="MONTH")
        form.projects.add(self.project)
        form.org_unit_types.add(self.district)
        create_form_version(form, LOOKUP_SURVEY)
        attachment = m.FormAttachment(form=form, name="districts.csv", md5="0" * 32)
        attachment.file.save("districts.csv", ContentFile(b"code,name\nBXL,Brussels-Capital\n"))
        self.addCleanup(attachment.file.delete, save=False)

        response = self.post(
            {
                "ref": "row-1",
                "form_id": form.id,
                "org_unit_id": self.antwerp.id,
                "period": "202611",
                "content": {"district_code": "BXL"},
            }
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(m.Instance.objects.get().json["district_name"], "Brussels-Capital")

    @requires_odk_cli
    def test_volatile_calculates_are_only_reported(self):
        response = self.post(self.payload(content={"visit_hour": "99"}))

        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertResponseCompliantToSwagger(data, "InstancesV2CreateResponse")
        warning = data["results"][0]["warnings"][0]
        self.assertEqual(
            (warning["code"], warning["field"], warning["answer"]), ("CALCULATION_IGNORED", "content.visit_hour", "99")
        )
        self.assertNotEqual(m.Instance.objects.get().json["visit_hour"], "99")

    @requires_odk_cli
    def test_envelope_problems(self):
        restricted = self.create_user_with_profile(
            username="brussels_editor",
            account=self.account,
            permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION],
            org_units=[self.brussels],
        )
        cases = [
            ({"form_id": self.france_form.id}, [("UNKNOWN_REFERENCE", "form_id")]),
            ({"org_unit_id": self.paris.id}, [("UNKNOWN_REFERENCE", "org_unit_id")]),
            ({"org_unit_id": self.flanders.id}, [("INVALID", "org_unit_id")]),
            ({"period": "2026Q4"}, [("INVALID", "period")]),
            ({"period": None}, [("INVALID", "period")]),
            ({"project_id": self.france_project.id}, [("UNKNOWN_REFERENCE", "project_id")]),
            ({"content": {"_version": "1999"}}, [("UNKNOWN_REFERENCE", "content._version")]),
            ({"content": {"nope": "1"}}, [("UNKNOWN_QUESTION", "content.nope")]),
            # nothing to remove in a new instance
            ({"content": {"child": None}}, [("INVALID", "content.child")]),
            ({"content": {"child": [{"child_name": "Bob"}, None]}}, [("INVALID", "content.child[2]")]),
            ({"content": {"instanceID": "uuid:other"}, "uuid": str(uuid.uuid4())}, [("INVALID", "content.instanceID")]),
            ({"orgunit_id": 1}, [("INVALID", "orgunit_id")]),
            ({"location": {"latitude": 91, "longitude": 4}}, [("INVALID", "location.latitude")]),
            ({"location": {"latitude": "nan", "longitude": 4}}, [("INVALID", "location.latitude")]),
            ({"location": {"latitude": 51, "longitude": "nan"}}, [("INVALID", "location.longitude")]),
            ({"location": {"latitude": 51, "longitude": 4, "altitude": "inf"}}, [("INVALID", "location.altitude")]),
        ]
        for overrides, errors in cases:
            with self.subTest(overrides=overrides):
                self.assertRefused(self.post(self.payload(**overrides)), [("row-1", "refused", errors)])

        self.client.force_authenticate(restricted)
        self.assertRefused(
            self.post(self.payload(org_unit_id=self.antwerp.id)),
            [("row-1", "refused", [("UNKNOWN_REFERENCE", "org_unit_id")])],
        )

    @requires_odk_cli
    def test_version(self):
        """`_version` as PATCH takes it: an unknown one is UNKNOWN_REFERENCE, a number is read as text."""
        data = self.assertJSONResponse(
            self.post(self.payload(content={"_version": "1999"})), status.HTTP_400_BAD_REQUEST
        )
        error = data["results"][0]["errors"][0]
        self.assertEqual(
            (error["code"], error["field"], error["message"], error["answer"]),
            ("UNKNOWN_REFERENCE", "content._version", "No such version of this form", "1999"),
        )

        # a form nobody can fill yet
        census = m.Form.objects.create(name="Belgium census", period_type="MONTH")
        census.projects.add(self.project)
        census.org_unit_types.add(self.district)
        self.assertRefused(self.post(self.payload(form_id=census.id)), [("row-1", "refused", [("INVALID", "form_id")])])

        self.assertEqual(self.create(content={"_version": int(VERSION)}).json["_version"], VERSION)

    @requires_odk_cli
    def test_refs_are_unique(self):
        response = self.post(self.payload(), self.payload(content={"head_name": "Bob"}))

        self.assertRefused(response, [("row-1", "valid", []), ("row-1", "refused", [("INVALID", "ref")])])

    @requires_odk_cli
    def test_project_required_when_the_form_is_in_several(self):
        other_project = m.Project.objects.create(name="Belgium malaria", app_id="be.malaria", account=self.account)
        self.form.projects.add(other_project)
        self.district.projects.add(other_project)

        self.assertRefused(self.post(self.payload()), [("row-1", "refused", [("INVALID", "project_id")])])

        response = self.post(self.payload(project_id=other_project.id))
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(m.Instance.objects.get().project, other_project)

    @requires_odk_cli
    def test_a_form_of_none_of_the_users_projects(self):
        malaria = m.Project.objects.create(name="Belgium malaria", app_id="be.malaria", account=self.account)
        malaria_only = self.create_user_with_profile(
            username="malaria_editor",
            account=self.account,
            permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION],
            projects=[malaria],
        )
        self.client.force_authenticate(malaria_only)

        self.assertRefused(self.post(self.payload()), [("row-1", "refused", [("UNKNOWN_REFERENCE", "form_id")])])

    @requires_odk_cli
    def test_a_form_shared_with_another_accounts_project(self):
        self.form.projects.add(self.france_project)

        self.assertRefused(
            self.post(self.payload(project_id=self.france_project.id)),
            [("row-1", "refused", [("UNKNOWN_REFERENCE", "project_id")])],
        )

        # the account's own is the only one to choose from
        self.assertEqual(self.create().project, self.project)

    def test_an_org_unit_of_another_project(self):
        malaria = m.Project.objects.create(name="Belgium malaria", app_id="be.malaria", account=self.account)
        clinic = self.create_org_unit_type("Clinic", [malaria])
        self.form.org_unit_types.add(clinic)
        ghent = self.create_valid_org_unit("Ghent clinic", clinic, self.version)

        self.assertRefused(
            self.post(self.payload(org_unit_id=ghent.id)),
            [("row-1", "refused", [("UNKNOWN_REFERENCE", "org_unit_id")])],
        )

    @requires_odk_cli
    def test_dry_run_saves_nothing(self):
        instance_uuid = str(uuid.uuid4())
        response = self.post(self.payload(uuid=instance_uuid), query="?dry_run=true")

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertResponseCompliantToSwagger(data, "InstancesV2CreateResponse")
        self.assertIsInstance(data.pop("import_id"), int)
        self.assertEqual(
            data, {"results": [{"ref": "row-1", "status": "valid", "uuid": instance_uuid, "form_version": VERSION}]}
        )
        self.assertFalse(m.Instance.objects.exists())
        self.assertFalse(Modification.objects.exists())

    @requires_odk_cli
    def test_uuid_retry_and_conflicts(self):
        instance_uuid = str(uuid.uuid4())
        first = self.assertJSONResponse(self.post(self.payload(uuid=instance_uuid)), status.HTTP_201_CREATED)

        # a retry after a timeout
        again = self.assertJSONResponse(self.post(self.payload(uuid=instance_uuid)), status.HTTP_201_CREATED)
        self.assertEqual(
            (again["results"][0]["status"], again["results"][0]["id"]), ("unchanged", first["results"][0]["id"])
        )
        # written otherwise (capitals): the same uuid
        upper = self.assertJSONResponse(self.post(self.payload(uuid=instance_uuid.upper())), status.HTTP_201_CREATED)
        self.assertEqual(
            (upper["results"][0]["status"], upper["results"][0]["id"]), ("unchanged", first["results"][0]["id"])
        )
        self.assertEqual(m.Instance.objects.count(), 1)

        response = self.post(self.payload(uuid=instance_uuid, content={"population": 4}))
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([e["code"] for e in data["results"][0]["errors"]], ["CONFLICT"])

        response = self.post(self.payload(uuid=instance_uuid, ref="a"), self.payload(uuid=instance_uuid, ref="b"))
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([(e["code"], e["field"]) for e in data["results"][1]["errors"]], [("INVALID", "uuid")])

        french = self.create_form_instance(form=self.france_form, project=self.france_project, uuid=str(uuid.uuid4()))
        response = self.post(self.payload(uuid=french.uuid))
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            data["results"][0]["errors"],
            [{"code": "UUID_NOT_AVAILABLE", "field": "uuid", "message": "This uuid can't be used"}],
        )

    @requires_odk_cli
    def test_saved_meanwhile_by_a_concurrent_request(self):
        """A retry sent before the first request answered: both checked the uuid as free; the second one to save
        finds it taken under the lock."""
        instance_uuid = str(uuid.uuid4())

        def saved_meanwhile(content):
            competing = []

            def recheck(batch, prepared):
                if not competing:
                    competing.append("the other request, saving first")
                    self.assertJSONResponse(
                        self.post(self.payload(uuid=instance_uuid, content=content)), status.HTTP_201_CREATED
                    )
                return recheck_under_lock(batch, prepared)

            return mock.patch("iaso.api.instances.v2.views.recheck_under_lock", side_effect=recheck)

        with saved_meanwhile({"population": 4}):
            response = self.post(self.payload(uuid=instance_uuid))
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([(e["code"], e["field"]) for e in data["results"][0]["errors"]], [("CONFLICT", "uuid")])
        instance = m.Instance.objects.get()
        self.assertEqual((str(instance.uuid), instance.json["population"]), (instance_uuid, "4"), "only the first")

        # the same content: as a retry, unchanged
        other_uuid = str(uuid.uuid4())
        instance_uuid = other_uuid
        with saved_meanwhile({}):
            response = self.post(self.payload(uuid=other_uuid))
        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        first = m.Instance.objects.get(uuid=other_uuid)
        self.assertEqual((data["results"][0]["status"], data["results"][0]["id"]), ("unchanged", first.id))

    def test_permissions(self):
        reader = self.create_user_with_profile(
            username="belgium_reader", account=self.account, permissions=[CORE_SUBMISSIONS_PERMISSION]
        )
        self.client.force_authenticate(reader)
        self.assertJSONResponse(self.post(self.payload()), status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(None)
        self.assertJSONResponse(self.post(self.payload()), status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(m.Instance.objects.exists())

    def test_request_shape(self):
        """The request's own problems in `errors`, kept in the audit like an instance's."""
        cases = [
            ({}, "", [("INVALID", "instances")]),
            ({"instances": []}, "", [("INVALID", "instances")]),
            ({"instances": ["x"]}, "", [("INVALID", "instances.0")]),
            ({"instances": [{}] * 101}, "", [("INVALID", "instances")]),
            ({"instances": [self.payload()], "submissions": []}, "", [("INVALID", "submissions")]),
            ({"instances": [self.payload()]}, "?dry_run=maybe", [("INVALID", "dry_run")]),
        ]
        for body, query, expected in cases:
            with self.subTest(body=body, query=query):
                response = self.client.post(f"{URL}{query}", body, format="json")
                data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertResponseCompliantToSwagger(data, "InstanceV2ErrorsResponse")
                self.assertEqual([(e["code"], e["field"]) for e in data["errors"]], expected)
        self.assertFalse(m.Instance.objects.exists())

    def test_what_cant_be_stored_is_refused(self):
        """Valid JSON that Postgres refuses: a 400 saying where, not a 500."""
        cases = [
            ({"content": {"head_name": "a\0b"}}, "instances.0.content.head_name"),
            ({"content": {"head_name": "\ud800"}}, "instances.0.content.head_name"),
            ({"content": {"child": [{}, {"child_name": "a\0b"}]}}, "instances.0.content.child[2].child_name"),
            ({"content": {"a\0b": 1}}, "instances.0.content"),
            ({"ref": "\ud800"}, "instances.0.ref"),
            ({"uuid": "a\0b"}, "instances.0.uuid"),
        ]
        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                self.assertCantBeStored(json.dumps({"instances": [self.payload(**overrides)]}), field)
        with self.subTest("a number too large for a float"):
            body = json.dumps({"instances": [self.payload(content={"population": 12345})]})
            self.assertCantBeStored(body.replace("12345", "1e999"), "instances.0.content.population")
        self.assertFalse(m.Instance.objects.exists())

    def assertCantBeStored(self, body: str, field: str):
        response = self.client.post(URL, body, content_type="application/json")
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertResponseCompliantToSwagger(data, "InstanceV2ErrorsResponse")
        self.assertEqual([(error["code"], error["field"]) for error in data["errors"]], [("INVALID", field)])
        api_import = APIImport.objects.get(id=data["import_id"])
        self.assertTrue(api_import.has_problem)
        self.assertEqual(json.loads(api_import.json_body["body"]), json.loads(body), "kept whole, as text")

    @requires_odk_cli
    def test_a_location_on_the_equator_or_the_greenwich_meridian(self):
        for latitude, longitude in ((0, 30.1), (51.5, 0), (0, 0)):
            with self.subTest(latitude=latitude, longitude=longitude):
                instance = self.create(location={"latitude": latitude, "longitude": longitude})
                self.assertEqual(instance.location.coords, (longitude, latitude, 0))

    @requires_odk_cli
    def test_any_other_character_is_accepted(self):
        instance = self.create(content={"head_name": "Zoé 👩‍👧 \\u0000"})

        self.assertEqual(instance.json["head_name"], "Zoé 👩‍👧 \\u0000")

    @override_settings(ODK_CLI_PATH="/nonexistent/odk_cli")
    def test_odk_cli_unavailable(self):
        """A 400 rather than a 5xx (a load balancer would take the server for unhealthy), logged as a warning; the
        instances after it aren't checked."""
        with mock.patch("iaso.api.instances.v2.common.logger") as logger:
            response = self.post(self.payload(ref="a"), self.payload(ref="b"))

        data = self.assertRefused(response, [("a", "refused", [("NOT_CHECKED", None)])])
        self.assertEqual(data["results"][0]["errors"][0]["message"], "This instance can't be checked with this form")
        logger.error.assert_not_called()  # not to Sentry, for each instance of the form
        (message, failure), _ = logger.warning.call_args
        self.assertIn("isn't installed at /nonexistent/odk_cli", message % failure)

    def test_odk_cli_busy(self):
        busy = InstanceEditorBusy("didn't answer within 10s")
        with (
            mock.patch("iaso.api.instances.v2.creation.new_instance", side_effect=busy),
            mock.patch("iaso.api.instances.v2.common.logger") as logger,
        ):
            response = self.post(self.payload())

        data = self.assertRefused(response, [("row-1", "refused", [("NOT_CHECKED", None)])])
        self.assertEqual(data["results"][0]["errors"][0]["message"], "The server is busy: send it again later")
        logger.warning.assert_called_once_with("Instance not checked: %s", busy)
        logger.error.assert_not_called()
