import csv
import io
import json

from rest_framework import status

from iaso.models import OrgUnitChangeRequest
from iaso.tests.api.org_unit_change_requests.pii.base import (
    ALL_ANSWER_VALUES,
    MARKED_NO_WHITELIST,
    MARKED_WITH_WHITELIST,
    NEW,
    OLD,
    REFERENCE,
    ChangeRequestPiiTestCase,
    answers,
)


class ChangeRequestPiiViewsTestCase(ChangeRequestPiiTestCase):
    def get_json(self, user, url, params=None, expected_status=status.HTTP_200_OK):
        self.client.force_authenticate(user)
        response = self.client.get(url, params or {})
        return self.assertJSONResponse(response, expected_status)

    def assert_no_answer(self, payload):
        """No answer of any submission appears in a payload that is not supposed to show any."""
        content = payload if isinstance(payload, str) else json.dumps(payload)
        for value in ALL_ANSWER_VALUES:
            self.assertNotIn(value, content)

    def test_retrieve(self):
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.get_json(user, f"/api/orgunits/changes/{scenario.change_request.pk}/")

                self.assert_answers(data["org_unit"]["reference_instances"][0]["values"], REFERENCE, scenario, has_perm)
                self.assert_answers(data["old_reference_instances"][0]["values"], OLD, scenario, has_perm)
                self.assert_answers(data["new_reference_instances"][0]["values"], NEW, scenario, has_perm)

                payload = json.dumps(data)
                for value in self.hidden_values(scenario, has_perm):
                    self.assertNotIn(value, payload)

    def test_list(self):
        """The list shows no submission, so no answer of any of the scenarios can leak through it."""
        for _scenario, has_perm, user in self.cases():
            with self.subTest(pii_permission=has_perm):
                self.assert_no_answer(self.get_json(user, "/api/orgunits/changes/"))

    def test_review(self):
        """Approving a change request returns its payload.

        `OrgUnitChangeRequestViewSet.partial_update` serializes the response without the request in the context, so
        there is no user to check the permission of: the submissions of a marked form are filtered, whether the
        reviewer has the PII permission or not.
        """
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                # A review changes the status, so each case needs its own change request, in status `NEW`.
                change_request = self.create_change_request(scenario.org_unit, scenario.instances)
                self.client.force_authenticate(user)
                response = self.client.patch(
                    f"/api/orgunits/changes/{change_request.pk}/",
                    data={"status": OrgUnitChangeRequest.Statuses.APPROVED, "approved_fields": ["new_name"]},
                    format="json",
                )
                data = self.assertJSONResponse(response, status.HTTP_200_OK)

                self.assert_answers(
                    data["org_unit"]["reference_instances"][0]["values"], REFERENCE, scenario, has_perm=False
                )
                self.assert_answers(data["old_reference_instances"][0]["values"], OLD, scenario, has_perm=False)
                self.assert_answers(data["new_reference_instances"][0]["values"], NEW, scenario, has_perm=False)

    def test_review_hides_answers_the_reviewer_may_see(self):
        """Proof of the behavior pinned by `test_review`: same user, same change request, two different payloads.

        `retrieve` lets DRF build the serializer, which puts the request in its context, so the PII permission of the
        user is checked. `partial_update` builds the response payload itself, without the request, so the permission
        check has no user and falls back to the strictest treatment (see
        `test_pii_permission_needs_the_request_in_the_context` in `test_serializers.py`).

        The reviewer below holds `iaso_submissions_pii`: the answers hidden from them here are answers the very same
        endpoint shows them when they open the change request again.
        """
        user = self.users[True]
        for key in (MARKED_NO_WHITELIST, MARKED_WITH_WHITELIST):
            scenario = self.scenarios[key]
            with self.subTest(form=key):
                retrieved = self.get_json(user, f"/api/orgunits/changes/{scenario.change_request.pk}/")
                retrieved_values = retrieved["new_reference_instances"][0]["values"]
                self.assert_answers(retrieved_values, NEW, scenario, has_perm=True)

                # A review changes the status, so it needs its own change request, in status `NEW`.
                change_request = self.create_change_request(scenario.org_unit, scenario.instances)
                self.client.force_authenticate(user)
                response = self.client.patch(
                    f"/api/orgunits/changes/{change_request.pk}/",
                    data={"status": OrgUnitChangeRequest.Statuses.APPROVED, "approved_fields": ["new_name"]},
                    format="json",
                )
                reviewed_values = self.assertJSONResponse(response, status.HTTP_200_OK)["new_reference_instances"][0][
                    "values"
                ]
                self.assert_answers(reviewed_values, NEW, scenario, has_perm=False)

                hidden = set(retrieved_values) - set(reviewed_values)
                self.assertTrue(hidden, "the review response should drop the answers the retrieve response shows")

    def test_review_without_the_review_permission(self):
        """The two permissions are independent: `iaso_submissions_pii` does not allow reviewing."""
        for scenario, has_perm, user in self.non_reviewer_cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.get_json(user, f"/api/orgunits/changes/{scenario.change_request.pk}/")
                self.assert_answers(data["new_reference_instances"][0]["values"], NEW, scenario, has_perm)

                self.client.force_authenticate(user)
                response = self.client.patch(
                    f"/api/orgunits/changes/{scenario.change_request.pk}/",
                    data={"status": OrgUnitChangeRequest.Statuses.APPROVED, "approved_fields": ["new_name"]},
                    format="json",
                )
                self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

                scenario.change_request.refresh_from_db()
                self.assertEqual(scenario.change_request.status, OrgUnitChangeRequest.Statuses.NEW)

    def test_filter_on_forms(self):
        """Filtering on a form marked as having PII stays allowed without the permission.

        Unlike the entities API, no filter of the change requests queries the answers (see
        `OrgUnitChangeRequestListFilter`): `forms` matches the form of the reference instances by id, which tells
        nothing about their answers. Allowing it keeps the form filter of the review screen working for every user.
        """
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = self.get_json(user, "/api/orgunits/changes/", {"forms": scenario.form.pk})
                self.assertEqual([row["id"] for row in data["results"]], [scenario.change_request.pk])
                self.assert_no_answer(data)

    def test_export_to_csv(self):
        """The CSV export reports the reference submissions by id, so it never contains an answer."""
        for _scenario, has_perm, user in self.cases():
            with self.subTest(pii_permission=has_perm):
                self.client.force_authenticate(user)
                response = self.client.get("/api/orgunits/changes/export_to_csv/")
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                content = response.getvalue().decode("utf-8")
                self.assert_no_answer(content)

                rows = {row["Org unit ID"]: row for row in csv.DictReader(io.StringIO(content))}
                for scenario in self.scenarios.values():
                    row = rows[str(scenario.org_unit.pk)]
                    self.assertEqual(row["Reference submission before"], str(scenario.instances[OLD].pk))
                    self.assertEqual(row["Reference submission after"], str(scenario.instances[NEW].pk))

    def test_mobile_list_is_not_filtered(self):
        """The mobile app gets the submissions it uploaded as they were collected (see the serializer test)."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                change_request = self.create_change_request(scenario.org_unit, scenario.instances)
                change_request.created_by = user
                change_request.save()

                data = self.get_json(user, "/api/mobile/orgunits/changes/", {"app_id": self.project.app_id})
                rows = [row for row in data["results"] if row["id"] == change_request.pk]
                self.assertEqual(len(rows), 1)

                values = rows[0]["new_reference_instances"][0]["json"]
                for question, value in answers(NEW).items():
                    self.assertEqual(values[question], value, question)

    def test_etl_list_has_no_answers(self):
        """The ETL endpoint reports the reference submissions by id, so it never contains an answer."""
        for _scenario, has_perm, user in self.cases():
            with self.subTest(pii_permission=has_perm):
                self.assert_no_answer(self.get_json(user, "/api/etl/org-unit-change-requests/"))
