import copy

from unittest import mock

from django.contrib.gis.geos import Point
from django.core.files.base import ContentFile
from django.test import override_settings
from pyxform.builder import create_survey_element_from_dict
from rest_framework import status

from hat.audit.models import INSTANCE_API, Modification
from iaso import models as m
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_PERMISSION, CORE_SUBMISSIONS_UPDATE_PERMISSION
from iaso.tests.api.instances.v2.fixtures import (
    HOUSEHOLD_SURVEY,
    URL,
    InstancesV2TestCase,
    create_form_version,
    requires_odk_cli,
)


@requires_odk_cli
class InstancesV2PatchTestCase(InstancesV2TestCase):
    def setUp(self):
        super().setUp()
        self.instance = self.create(content={"child": [{"child_name": "Bob", "child_age": 2}]})
        self.file_name = self.instance.file.name

    def patch(self, body, query=""):
        return self.client.patch(f"{URL}{self.instance.id}/{query}", body, format="json")

    def assertPatched(self, body, query=""):
        data = self.assertJSONResponse(self.patch(body, query), status.HTTP_200_OK)
        self.assertResponseCompliantToSwagger(data, "InstanceV2PatchResponse")
        self.instance.refresh_from_db()
        return data

    def assertRefused(self, body, expected_errors):
        """400 with these (`code`, `field`), and the instance as it was: same content, same file, no audit."""
        json_before = self.instance.json
        modifications = Modification.objects.count()
        data = self.assertJSONResponse(self.patch(body), status.HTTP_400_BAD_REQUEST)
        self.assertResponseCompliantToSwagger(data, "InstanceV2ErrorsResponse")
        self.assertEqual([(error["code"], error["field"]) for error in data["errors"]], expected_errors)
        self.instance.refresh_from_db()
        self.assertEqual(self.instance.json, json_before)
        self.assertEqual(self.instance.file.name, self.file_name)
        self.assertEqual(Modification.objects.count(), modifications)
        return data

    def test_patch_content(self):
        data = self.assertPatched({"content": {"population": 5}})

        self.assertEqual(self.instance.json["population"], "5")
        # computed again
        self.assertEqual(self.instance.json["double_population"], "10")
        # untouched
        self.assertEqual(self.instance.json["head_name"], "Alice")
        self.assertEqual(self.instance.json["child"], [{"child_name": "Bob", "child_age": "2"}])
        self.assertEqual(data["instance"]["content"], self.instance.json)
        self.assertEqual(data["warnings"], [])
        self.assertNotEqual(self.instance.file.name, self.file_name, "a new file, the previous one kept")
        self.assertEqual(self.instance.last_modified_by, self.user)
        modification = Modification.objects.filter(object_id=str(self.instance.id)).latest("id")
        self.assertEqual((modification.source, modification.user), (INSTANCE_API, self.user))
        self.assertEqual(modification.past_value[0]["fields"]["json"]["population"], "3")
        self.assertEqual(modification.new_value[0]["fields"]["json"]["population"], "5")

    def test_null_clears(self):
        self.assertPatched({"content": {"population": None}})
        self.assertEqual(self.instance.json["population"], "")
        self.file_name = self.instance.file.name

        self.assertRefused({"content": {"head_name": None}}, [("REQUIRED", "content.head_name")])

    def test_repeats_by_position(self):
        self.assertPatched({"content": {"child": [{}, {"child_name": "Eve"}]}})

        self.assertEqual(
            self.instance.json["child"],
            [{"child_name": "Bob", "child_age": "2"}, {"child_name": "Eve", "child_age": ""}],
        )
        self.assertEqual(self.instance.json["children_count"], "2")

    def test_null_removes_repeat_instances(self):
        self.assertPatched({"content": {"child": [{}, {"child_name": "Eve"}, {"child_name": "Paul"}]}})

        # Bob removed: Eve is then the first, the answer in the list is for her
        self.assertPatched({"content": {"child": [None, {"child_age": 3}]}})

        self.assertEqual(
            self.instance.json["child"],
            [{"child_name": "Eve", "child_age": "3"}, {"child_name": "Paul", "child_age": ""}],
        )
        self.assertEqual(self.instance.json["children_count"], "2", "computed again")
        modification = Modification.objects.filter(object_id=str(self.instance.id)).latest("id")
        self.assertEqual(len(modification.past_value[0]["fields"]["json"]["child"]), 3)

        self.assertPatched({"content": {"child": None}})

        self.assertNotIn("child", self.instance.json)
        self.assertEqual(self.instance.json["children_count"], "0")

    def test_removing_what_isnt_there(self):
        self.assertRefused({"content": {"child": [{}, None]}}, [("INVALID", "content.child[2]")])

    def test_change_the_org_unit_injects_its_context_again(self):
        self.assertPatched({"org_unit_id": self.brussels.id, "content": {"district_code": "BXL"}})

        self.assertEqual(self.instance.org_unit, self.brussels)
        self.assertEqual(self.instance.json["current_ou_name"], "Brussels")
        self.assertEqual(self.instance.json["district_code"], "BXL")

    def test_change_the_org_unit_of_a_form_without_its_values(self):
        """The content stays the same: only the org unit is saved."""
        household_and_meta = [child for child in HOUSEHOLD_SURVEY["children"] if child["name"] in ("household", "meta")]
        create_form_version(self.form, {**HOUSEHOLD_SURVEY, "version": "2026110901", "children": household_and_meta})
        self.instance = self.create(content={"_version": "2026110901"})
        file_name = self.instance.file.name

        self.assertPatched({"org_unit_id": self.brussels.id})

        self.assertEqual((self.instance.org_unit, self.instance.file.name), (self.brussels, file_name))

    def test_a_reference_instance_moved_to_another_org_unit_is_no_longer_its_reference(self):
        self.district.reference_forms.add(self.form)
        self.instance.flag_reference_instance(self.antwerp)

        self.assertPatched({"org_unit_id": self.brussels.id})

        self.assertFalse(self.antwerp.reference_instances.filter(id=self.instance.id).exists())
        self.assertFalse(self.brussels.reference_instances.exists())

    def test_org_unit_and_period_problems(self):
        self.assertRefused({"org_unit_id": self.paris.id}, [("UNKNOWN_REFERENCE", "org_unit_id")])
        self.assertRefused({"org_unit_id": self.flanders.id}, [("INVALID", "org_unit_id")])
        self.assertRefused({"period": "2026"}, [("INVALID", "period")])

        self.assertPatched({"period": "202612"})
        self.assertEqual(self.instance.period, "202612")
        self.assertEqual(self.instance.file.name, self.file_name, "the content wasn't touched")

    def test_a_form_without_period(self):
        m.Form.objects.filter(id=self.form.id).update(period_type=None)
        self.assertRefused({"period": "202612"}, [("INVALID", "period")])

        self.assertPatched({"period": ""})
        self.assertIsNone(self.instance.period)

    def test_a_form_version_without_file(self):
        m.FormVersion.objects.create(form=self.form, version_id="2026110901")
        self.assertRefused({"content": {"_version": "2026110901"}}, [("UNKNOWN_REFERENCE", "content._version")])

        m.FormVersion.objects.filter(id=self.form_version.id).update(file="")
        self.assertRefused({"content": {"population": 5}}, [("INVALID", "content")])

    def test_content_problems(self):
        self.assertRefused({"content": {"population": -1}}, [("CONSTRAINT", "content.population")])
        self.assertRefused(
            {"content": {"double_population": 7}}, [("CALCULATION_MISMATCH", "content.double_population")]
        )
        self.assertRefused({"content": {"nope": 1}}, [("UNKNOWN_QUESTION", "content.nope")])
        self.assertRefused({"content": {"_version": "2026010101"}}, [("UNKNOWN_REFERENCE", "content._version")])
        self.assertRefused({"content": {"instanceID": "uuid:other"}}, [("INVALID", "content.instanceID")])

    def test_a_problem_already_there_is_only_reported(self):
        # the form now wants at least 5 people: this instance (3) was saved before
        survey = copy.deepcopy(HOUSEHOLD_SURVEY)
        household = next(child for child in survey["children"] if child["name"] == "household")
        population = next(child for child in household["children"] if child["name"] == "population")
        population["bind"] = {"constraint": ". >= 5", "jr:constraintMsg": "At least 5"}
        xform = create_survey_element_from_dict(survey).to_xml(validate=False).encode()
        self.form_version.file.save("household.xml", ContentFile(xform))

        data = self.assertPatched({"content": {"head_name": "Alicia"}})

        self.assertEqual(self.instance.json["head_name"], "Alicia")
        self.assertEqual(self.instance.json["population"], "3", "left as it is")
        self.assertEqual(
            data["warnings"],
            [
                {
                    "code": "CONSTRAINT",
                    "field": "content.population",
                    "question": "household/population",
                    "message": "Already in the instance, left as it is: At least 5",
                    "answer": "3",
                }
            ],
        )
        # answered, it must be right
        self.file_name = self.instance.file.name
        self.assertRefused({"content": {"population": 4}}, [("CONSTRAINT", "content.population")])
        data = self.assertPatched({"content": {"population": 5}})
        self.assertEqual(data["warnings"], [])

    def test_what_get_returns_can_be_sent_back(self):
        read = self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_200_OK)

        self.assertPatched({"content": {**read["content"], "head_name": "Alicia"}})

        self.assertEqual(self.instance.json["head_name"], "Alicia")

    def test_nothing_is_saved_when_nothing_changes(self):
        # computed again at another hour: not a change
        m.Instance.objects.filter(id=self.instance.id).update(json={**self.instance.json, "visit_hour": "99"})
        self.instance.refresh_from_db()
        fields = [field.attname for field in m.Instance._meta.concrete_fields]
        before = m.Instance.objects.filter(id=self.instance.id).values(*fields).get()
        modifications = Modification.objects.count()
        read = self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_200_OK)
        self.client.force_authenticate(
            self.create_user_with_profile(
                username="other_editor", account=self.account, permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION]
            )
        )
        bodies = {
            "empty content": {"content": {}},
            "same org unit and period": {"org_unit_id": self.antwerp.id, "period": "202611"},
            "content as read": {"content": read["content"]},
            "same answer": {"content": {"population": 3}},
            "same repeat": {"content": {"child": [{"child_age": "2"}]}},
            "clears an empty answer": {"content": {"photo": None}},
            "own version": {"content": {"_version": read["content"]["_version"]}},
        }
        for name, body in bodies.items():
            with self.subTest(body=name):
                data = self.assertPatched(body)

                self.assertEqual(m.Instance.objects.filter(id=self.instance.id).values(*fields).get(), before)
                self.assertEqual(Modification.objects.count(), modifications, "no audit")
                self.assertEqual(data["instance"], read)

    def test_a_change_in_a_repeat_is_saved(self):
        self.assertPatched({"content": {"child": [{"child_age": 3}]}})

        self.assertEqual(self.instance.json["child"], [{"child_name": "Bob", "child_age": "3"}])

    def test_volatile_calculates_are_only_reported(self):
        data = self.assertPatched({"content": {"head_name": "Alicia", "visit_hour": "99"}})

        self.assertEqual(
            [(warning["code"], warning["field"], warning["answer"]) for warning in data["warnings"]],
            [("CALCULATION_IGNORED", "content.visit_hour", "99")],
        )
        self.assertEqual(self.instance.json["head_name"], "Alicia", "saved all the same")
        self.assertNotEqual(self.instance.json["visit_hour"], "99")

    def test_expected_updated_at(self):
        read = self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_200_OK)
        self.assertPatched({"period": "202612", "expected_updated_at": read["updated_at"]})

        # the same updated_at again: the instance changed since
        self.assertRefused(
            {"period": "202610", "expected_updated_at": read["updated_at"]}, [("CONFLICT", "expected_updated_at")]
        )

    def test_dry_run_shows_without_saving(self):
        data = self.assertPatched(
            {"content": {"population": 5}, "org_unit_id": self.brussels.id, "period": "202612"}, query="?dry_run=true"
        )

        self.assertEqual(data["instance"]["content"]["double_population"], "10")
        self.assertEqual(data["instance"]["org_unit_id"], self.brussels.id)
        self.assertEqual(data["instance"]["period"], "202612")
        self.assertEqual(self.instance.json["population"], "3")
        self.assertEqual((self.instance.org_unit, self.instance.period), (self.antwerp, "202611"))
        self.assertEqual(self.instance.file.name, self.file_name)

    def test_dry_run_shows_the_location(self):
        m.Form.objects.filter(id=self.form.id).update(location_field="head_name")
        self.assertPatched({"content": {"head_name": "50.8 4.3 10 5"}})

        body = {"content": {"head_name": "50.9 4.4 20 6.5"}}
        data = self.assertPatched(body, query="?dry_run=true")

        expected = {"latitude": 50.9, "longitude": 4.4, "altitude": 20.0, "accuracy": "6.50"}
        self.assertEqual(data["instance"]["location"], expected)
        self.assertEqual(self.instance.location.coords, (4.3, 50.8, 10), "nothing saved")
        self.assertEqual(self.assertPatched(body)["instance"]["location"], expected, "as saved")

    def test_request_shape(self):
        for body in ({}, {"orgunit_id": self.brussels.id}, {"content": "x"}):
            with self.subTest(body=body):
                data = self.assertJSONResponse(self.patch(body), status.HTTP_400_BAD_REQUEST)
                self.assertEqual({error["code"] for error in data["errors"]}, {"INVALID"})

    def test_what_cant_be_stored_is_refused(self):
        self.assertRefused({"content": {"head_name": "a\0b"}}, [("INVALID", "content.head_name")])
        # looked up before the content is checked
        self.assertRefused({"content": {"_version": "a\0b"}}, [("INVALID", "content._version")])
        self.assertRefused(
            {"content": {"child": [{"child_name": "a\0b"}]}}, [("INVALID", "content.child[1].child_name")]
        )

    def test_a_deleted_instance_cant_be_changed(self):
        self.instance.soft_delete()

        self.assertRefused({"content": {"population": 5}}, [("INVALID", None)])
        self.assertRefused({"period": "202612"}, [("INVALID", None)])
        self.assertEqual(self.instance.period, "202611")

        self.instance.restore()
        self.assertPatched({"period": "202612"})

    def test_an_approved_instance_cant_be_changed(self):
        status_field = "general_validation_status"
        m.Instance.objects.filter(id=self.instance.id).update(**{status_field: "APPROVED"})
        for body in ({"content": {"population": 5}}, {"period": "202612"}, {"org_unit_id": self.brussels.id}):
            with self.subTest(body=body):
                data = self.assertRefused(body, [("INVALID", None)])
                self.assertEqual(data["errors"][0]["message"], "This instance is approved: it can't be changed")
        self.assertEqual((self.instance.period, self.instance.org_unit), ("202611", self.antwerp))

        for validation_status in ("PENDING", "REJECTED", ""):
            with self.subTest(validation_status=validation_status):
                m.Instance.objects.filter(id=self.instance.id).update(**{status_field: validation_status})
                self.assertPatched({"content": {"population": 5}})

    def test_an_instance_without_its_xml_file(self):
        self.instance.file.storage.delete(self.file_name)
        self.assertRefused({"content": {"population": 5}}, [("INVALID_SUBMISSION", None)])

        # its period isn't in the XML
        self.assertPatched({"period": "202612"})
        self.assertEqual(self.instance.period, "202612")

        m.Instance.objects.filter(id=self.instance.id).update(file="")
        self.file_name = ""
        self.assertRefused({"content": {"population": 5}}, [("INVALID_SUBMISSION", None)])

    def test_a_question_name_in_two_groups_is_ambiguous(self):
        survey = copy.deepcopy(HOUSEHOLD_SURVEY)
        survey["version"] = "2026110901"
        survey["children"] += [
            {"type": "group", "name": name, "children": [{"type": "text", "name": "job", "label": "Job"}]}
            for name in ("mother", "father")
        ]
        create_form_version(self.form, survey)
        self.instance = self.create(content={"_version": "2026110901"})
        self.file_name = self.instance.file.name

        data = self.assertRefused({"content": {"job": "nurse"}}, [("AMBIGUOUS_QUESTION", "content.job")])
        self.assertEqual(
            data["errors"][0]["message"], "Ambiguous: several questions have this name (mother/job, father/job)"
        )

        # the form's other questions can be answered
        self.assertPatched({"content": {"population": 5}})
        self.assertEqual(self.instance.json["population"], "5")

    def test_an_instance_whose_xml_cant_be_read(self):
        files = {
            "truncated": b"<data><child><child_name>Bob",
            "empty": b"",
            "not UTF-8": b"<data><head_name>Zo\xeb</head_name></data>",
            "not a character": b"<data><head_name>&#99999999999999999999;</head_name></data>",
        }
        for name, xml in files.items():
            self.replace_xml(self.instance, xml)
            # changing an answer, removing a repeat instance
            for content in ({"population": 5}, {"child": [None]}):
                with self.subTest(file=name, content=content):
                    self.assertRefused({"content": content}, [("INVALID_SUBMISSION", None)])

    def test_odk_cli_unavailable(self):
        with (
            override_settings(ODK_CLI_PATH="/nonexistent/odk_cli"),
            mock.patch("iaso.api.instances.v2.common.logger") as logger,
        ):
            self.assertRefused({"content": {"head_name": "Alicia"}}, [("NOT_CHECKED", None)])
        logger.warning.assert_called_once()
        logger.error.assert_not_called()

    def test_by_someone_else_than_its_creator(self):
        editor = self.create_user_with_profile(
            username="other_editor", account=self.account, permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION]
        )
        self.client.force_authenticate(editor)

        self.assertPatched({"period": "202612"})

        self.assertEqual((self.instance.last_modified_by, self.instance.created_by), (editor, self.user))

    def test_the_answer_of_the_location_question_moves_the_instance(self):
        m.Form.objects.filter(id=self.form.id).update(location_field="head_name")

        self.assertPatched({"content": {"head_name": "50.8 4.3 10 5"}})

        self.assertEqual((self.instance.location.coords, self.instance.accuracy), ((4.3, 50.8, 10), 5))

        # one that can't be read: saved, the location left as it was
        with mock.patch("iaso.api.instances.v2.edition.logger") as logger:
            self.assertPatched({"content": {"head_name": "Alice"}})
        logger.exception.assert_called_once()
        self.assertEqual((self.instance.json["head_name"], self.instance.location.coords), ("Alice", (4.3, 50.8, 10)))

    def test_clearing_the_location_question_clears_the_location(self):
        m.Instance.objects.filter(id=self.instance.id).update(location=Point(4.3, 50.8, 10, srid=4326), accuracy=5)
        m.Form.objects.filter(id=self.form.id).update(location_field="district_code")

        self.assertPatched({"content": {"population": 4}})
        self.assertEqual(self.instance.location.coords, (4.3, 50.8, 10), "not from the question: kept")

        self.assertPatched({"org_unit_id": self.brussels.id, "content": {"district_code": "50.9 4.4 20 6"}})
        self.assertEqual((self.instance.location.coords, self.instance.accuracy), ((4.4, 50.9, 20), 6))

        self.assertPatched({"content": {"district_code": None}})
        self.assertEqual((self.instance.location, self.instance.accuracy), (None, None))

    def test_an_instance_of_none_of_the_users_projects(self):
        malaria = m.Project.objects.create(name="Belgium malaria", app_id="be.malaria", account=self.account)
        self.client.force_authenticate(
            self.create_user_with_profile(
                username="malaria_editor",
                account=self.account,
                permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION],
                projects=[malaria],
            )
        )

        self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_404_NOT_FOUND)
        self.assertJSONResponse(self.patch({"period": "202612"}), status.HTTP_404_NOT_FOUND)
        self.instance.refresh_from_db()
        self.assertEqual(self.instance.period, "202611")

    def test_who_can_patch(self):
        reader = self.create_user_with_profile(
            username="belgium_reader", account=self.account, permissions=[CORE_SUBMISSIONS_PERMISSION]
        )
        self.client.force_authenticate(reader)
        self.assertJSONResponse(self.patch({"period": "202612"}), status.HTTP_403_FORBIDDEN)

        french_editor = self.create_user_with_profile(
            username="france_editor", account=self.france, permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION]
        )
        self.client.force_authenticate(french_editor)
        self.assertJSONResponse(self.patch({"period": "202612"}), status.HTTP_404_NOT_FOUND)

        # locked at the Flanders level, which an Antwerp editor can't unlock
        m.InstanceLock.objects.create(instance=self.instance, locked_by=self.user, top_org_unit=self.flanders)
        antwerp_editor = self.create_user_with_profile(
            username="antwerp_editor",
            account=self.account,
            permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION],
            org_units=[self.antwerp],
        )
        self.client.force_authenticate(antwerp_editor)
        self.assertJSONResponse(self.patch({"period": "202612"}), status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.user)
        self.assertPatched({"period": "202612"})
