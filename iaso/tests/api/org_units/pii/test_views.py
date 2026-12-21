import json

from rest_framework import status

from iaso.tests.api.org_units.pii.base import (
    ALL_ANSWER_VALUES,
    ALL_QUESTIONS,
    MARKED_WITH_WHITELIST,
    OrgUnitPiiTestCase,
    answer_value,
    answers,
)


class OrgUnitPiiViewsTestCase(OrgUnitPiiTestCase):
    def get_json(self, user, url, params=None, expected_status=status.HTTP_200_OK):
        self.client.force_authenticate(user)
        return self.assertJSONResponse(self.client.get(url, params or {}), expected_status)

    def patch_json(self, user, scenario, params="", expected_status=status.HTTP_200_OK):
        self.client.force_authenticate(user)
        response = self.client.patch(
            f"/api/orgunits/{scenario.org_unit.pk}/{params}",
            data={"name": f"Edited {scenario.key}"},
            format="json",
        )
        return self.assertJSONResponse(response, expected_status)

    def assert_no_answer(self, payload):
        """No answer of any submission of any scenario appears in a payload that is not supposed to show one."""
        content = payload if isinstance(payload, str) else json.dumps(payload)
        for value in ALL_ANSWER_VALUES:
            self.assertNotIn(value, content)

    # -- the reference instances of an org unit -------------------------------------------------------------------

    def test_retrieve(self):
        """`GET /api/orgunits/{id}/` serializes the reference instances with the user of the request."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.get_json(user, f"/api/orgunits/{scenario.org_unit.pk}/")

                self.assert_reference_instances(data["reference_instances"], scenario, has_perm)
                payload = json.dumps(data)
                for value in self.hidden_values(scenario, has_perm):
                    self.assertNotIn(value, payload)

    def test_retrieve_requested_fields(self):
        """`?fields=reference_instances` only narrows the response: the same filtering applies."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.get_json(user, f"/api/orgunits/{scenario.org_unit.pk}/", {"fields": "reference_instances"})

                self.assertEqual(set(data.keys()), {"reference_instances"})
                self.assert_reference_instances(data["reference_instances"], scenario, has_perm)

    def test_retrieve_without_auth_is_filtered(self):
        """The source is public, so an anonymous user can read the org units: with no user, nothing is granted."""
        self.client.force_authenticate(None)
        for scenario in self.scenarios.values():
            with self.subTest(form=scenario.key):
                response = self.client.get(f"/api/orgunits/{scenario.org_unit.pk}/", {"app_id": self.project.app_id})
                data = self.assertJSONResponse(response, status.HTTP_200_OK)

                self.assert_reference_instances(data["reference_instances"], scenario, has_perm=False)
                for value in self.hidden_values(scenario, has_perm=False):
                    self.assertNotIn(value, json.dumps(data))

    def test_partial_update(self):
        """`PATCH /api/orgunits/{id}/` returns the org unit, reference instances included."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.patch_json(user, scenario)

                self.assertEqual(data["name"], f"Edited {scenario.key}")
                self.assert_reference_instances(data["reference_instances"], scenario, has_perm)
                payload = json.dumps(data)
                for value in self.hidden_values(scenario, has_perm):
                    self.assertNotIn(value, payload)

    def test_partial_update_requested_fields(self):
        """`?fields=` answers with the search serializer, which carries no submission at all."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.patch_json(user, scenario, params="?fields=id,name")
                self.assertEqual(set(data.keys()), {"id", "name"})
                self.assert_no_answer(data)

    def test_read_only_user_can_read_but_not_edit(self):
        """`iaso_submissions_pii` grants no write access: a read-only user reads filtered answers and cannot edit."""
        for scenario, has_perm, user in self.reader_cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.get_json(user, f"/api/orgunits/{scenario.org_unit.pk}/")
                self.assert_reference_instances(data["reference_instances"], scenario, has_perm)

                name_before = scenario.org_unit.name
                self.patch_json(user, scenario, expected_status=status.HTTP_403_FORBIDDEN)
                scenario.org_unit.refresh_from_db()
                self.assertEqual(scenario.org_unit.name, name_before)

    # -- the surfaces that carry no submission --------------------------------------------------------------------

    def test_list_has_no_answers(self):
        """None of the shapes of `GET /api/orgunits/` returns a submission, so no answer can leak through them."""
        shapes = {
            "default": {},
            "paginated": {"limit": 10},
            "small_search": {"limit": 10, "smallSearch": "true"},
            "with_shapes": {"withShapes": "true"},
            "as_location": {"limit": 10, "asLocation": "true"},
        }
        for _scenario, has_perm, user in self.cases():
            for shape, params in shapes.items():
                with self.subTest(shape=shape, pii_permission=has_perm):
                    self.assert_no_answer(self.get_json(user, "/api/orgunits/", params))

    def test_treesearch_has_no_answers(self):
        for _scenario, has_perm, user in self.cases():
            with self.subTest(pii_permission=has_perm):
                params = {"limit": 10, "validation_status": "all"}
                self.assert_no_answer(self.get_json(user, "/api/orgunits/treesearch/", params))

    def test_csv_export_has_no_answers(self):
        """The CSV export reports the submissions as counts per form, never as answers."""
        for _scenario, has_perm, user in self.cases():
            with self.subTest(pii_permission=has_perm):
                self.client.force_authenticate(user)
                response = self.client.get("/api/orgunits/", {"csv": "true"})
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assert_no_answer(b"".join(response.streaming_content).decode("utf-8"))

    def test_audit_log_has_no_answers(self):
        """The history of an org unit is a serialization of the org unit itself: it holds no submission."""
        scenario = self.scenarios[MARKED_WITH_WHITELIST]
        self.patch_json(self.users[True], scenario)

        for has_perm in (False, True):
            with self.subTest(pii_permission=has_perm):
                data = self.get_json(
                    self.users[has_perm],
                    "/api/logs/",
                    {
                        "objectId": scenario.org_unit.pk,
                        "contentType": "iaso.orgunit",
                        "fields": "past_value,new_value",
                    },
                )
                self.assertTrue(data["list"])
                self.assert_no_answer(data)

    # -- mobile ---------------------------------------------------------------------------------------------------

    def test_mobile_reference_instances_is_not_filtered(self):
        """`GET /api/mobile/orgunits/{id}/reference_instances/` returns the submissions as they were collected."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.get_json(
                    user,
                    f"/api/mobile/orgunits/{scenario.org_unit.pk}/reference_instances/",
                    {"app_id": self.project.app_id},
                )
                payload = self.find_instance(data["instances"], scenario.instance)

                self.assertEqual(payload["json"], {**answers(scenario.key), "_version": "1"})
                for question in ALL_QUESTIONS:
                    self.assertIn(answer_value(question, scenario.key), json.dumps(payload["json"]))

    def test_mobile_list_has_no_answers(self):
        """`GET /api/mobile/orgunits/` serializes the org units only: the submissions are a separate call."""
        for _scenario, has_perm, user in self.cases():
            with self.subTest(pii_permission=has_perm):
                self.assert_no_answer(self.get_json(user, "/api/mobile/orgunits/", {"app_id": self.project.app_id}))
