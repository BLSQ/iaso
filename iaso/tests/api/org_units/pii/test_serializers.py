import json

from django.contrib.auth.models import AnonymousUser

from iaso.api.org_units.serializers.mobile import ReferenceInstancesSerializer
from iaso.tests.api.org_units.pii.base import (
    ALL_QUESTIONS,
    FILE_QUESTIONS,
    GROUP,
    MARKED_NO_WHITELIST,
    MARKED_WITH_WHITELIST,
    OrgUnitPiiTestCase,
    answer_value,
    answers,
    open_key,
)


class OrgUnitPiiSerializersTestCase(OrgUnitPiiTestCase):
    def test_reference_instances(self):
        """`get_reference_instances_details_for_api`, the only place where an org unit shows submissions."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                payload = scenario.org_unit.get_reference_instances_details_for_api(user)

                self.assert_reference_instances(payload, scenario, has_perm)
                for value in self.hidden_values(scenario, has_perm):
                    self.assertNotIn(value, json.dumps(payload))

    def test_reference_instances_without_a_user(self):
        """`user=None` and an anonymous user are treated like a user without the permission, never like a reviewer."""
        for user in (None, AnonymousUser()):
            for scenario in self.scenarios.values():
                with self.subTest(form=scenario.key, user=user):
                    payload = scenario.org_unit.get_reference_instances_details_for_api(user)
                    self.assert_reference_instances(payload, scenario, has_perm=False)

    def test_hidden_questions_are_absent_rather_than_emptied(self):
        """A hidden question is dropped from the answers: it is not returned as `None` or as an empty string."""
        scenario = self.scenarios[MARKED_WITH_WHITELIST]
        [payload] = [
            row
            for row in scenario.org_unit.get_reference_instances_details_for_api(self.users[False])
            if row["id"] == scenario.instance.pk
        ]
        self.assertEqual(
            set(payload["file_content"]),
            {"_version", "muac", "district", "plan", GROUP},
            "only the whitelisted questions and the technical keys remain",
        )
        self.assertEqual(set(payload["file_content"][GROUP]), {"beds"})

    def test_group_is_dropped_when_nothing_remains_in_it(self):
        """`filter_pii` removes a group left without any visible question rather than returning an empty object."""
        scenario = self.scenarios[MARKED_NO_WHITELIST]
        [payload] = [
            row
            for row in scenario.org_unit.get_reference_instances_details_for_api(self.users[False])
            if row["id"] == scenario.instance.pk
        ]
        self.assertEqual(payload["file_content"], {"_version": "1"})
        self.assertEqual(payload["files"], [])
        self.assertIsNone(payload["file_url"])

    def test_mobile_is_not_filtered(self):
        """The mobile serializer returns the submission as it was collected."""
        for scenario in self.scenarios.values():
            with self.subTest(form=scenario.key):
                data = ReferenceInstancesSerializer(scenario.instance).data

                self.assertEqual(data["json"], {**answers(scenario.key), "_version": "1"})
                for question in ALL_QUESTIONS:
                    self.assertIn(answer_value(question, scenario.key), json.dumps(data["json"]))
                self.assertEqual(len(data["instance_files"]), len(FILE_QUESTIONS))

    def test_open_form_submissions_are_never_filtered(self):
        """The configuration follows the form: a form that is not marked is shown in full to everyone."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                payload = scenario.org_unit.get_reference_instances_details_for_api(user)
                self.assert_open_form_answers(payload, scenario)
                self.assertIn(
                    answer_value("name", open_key(scenario.key)),
                    json.dumps(payload),
                )
