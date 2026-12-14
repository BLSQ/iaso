import json

from iaso.api.org_unit_change_requests.serializers import (
    OrgUnitChangeRequestListSerializer,
    OrgUnitChangeRequestRetrieveSerializer,
)
from iaso.api.org_unit_change_requests.serializers.misc import (
    InstanceForChangeRequestSerializer,
    OrgUnitForChangeRequestSerializer,
)
from iaso.api.org_unit_change_requests.serializers.mobile import MobileOrgUnitChangeRequestListSerializer
from iaso.tests.api.org_unit_change_requests.pii.base import (
    ALL_ANSWER_VALUES,
    MARKED_NO_WHITELIST,
    MARKED_WITH_WHITELIST,
    NEW,
    OLD,
    REFERENCE,
    SLOTS,
    ChangeRequestPiiTestCase,
    answers,
)


class ChangeRequestPiiSerializersTestCase(ChangeRequestPiiTestCase):
    def test_instance_values(self):
        for scenario, has_perm, user in self.cases():
            for slot in SLOTS:
                with self.subTest(form=scenario.key, pii_permission=has_perm, slot=slot):
                    data = InstanceForChangeRequestSerializer(
                        scenario.instances[slot], context={"request": self.make_request(user)}
                    ).data
                    self.assert_answers(data["values"], slot, scenario, has_perm)

    def test_instance_values_without_request(self):
        """Without a request there is no user to check the permission of: marked forms are filtered."""
        for scenario in self.scenarios.values():
            for slot in SLOTS:
                with self.subTest(form=scenario.key, slot=slot):
                    data = InstanceForChangeRequestSerializer(scenario.instances[slot], context={}).data
                    self.assert_answers(data["values"], slot, scenario, has_perm=False)

    def test_pii_permission_needs_the_request_in_the_context(self):
        """Root cause of the review behavior pinned by `test_review` (`test_views.py`).

        The permission is read from the user attached to the request of the context. Without a request, the
        serializer has no user to check the permission of, and `user_can_view_pii` treats that like a user without
        the permission: the answers of a marked form are hidden from a user who is allowed to see them.
        """
        user = self.users[True]  # holds `iaso_submissions_pii`
        for key in (MARKED_NO_WHITELIST, MARKED_WITH_WHITELIST):
            scenario = self.scenarios[key]
            with self.subTest(form=key):
                with_request = InstanceForChangeRequestSerializer(
                    scenario.instances[NEW], context={"request": self.make_request(user)}
                ).data["values"]
                without_request = InstanceForChangeRequestSerializer(scenario.instances[NEW], context={}).data[
                    "values"
                ]

                self.assertEqual(with_request, {**answers(NEW), "_version": "1"})
                self.assert_answers(without_request, NEW, scenario, has_perm=False)
                hidden = set(with_request) - set(without_request)
                self.assertTrue(hidden, "the same user should lose answers when the request is not in the context")

    def test_org_unit_reference_instances(self):
        """The reference instances of the org unit as it is now, nested in the change request."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = OrgUnitForChangeRequestSerializer(
                    scenario.org_unit, context={"request": self.make_request(user)}
                ).data
                reference_instances = data["reference_instances"]
                self.assertEqual(len(reference_instances), 1)
                self.assert_answers(reference_instances[0]["values"], REFERENCE, scenario, has_perm)

    def test_retrieve_reference_instances(self):
        """The three submissions of a change request are filtered in the same payload."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = OrgUnitChangeRequestRetrieveSerializer(
                    scenario.change_request, context={"request": self.make_request(user)}
                ).data

                self.assert_answers(data["org_unit"]["reference_instances"][0]["values"], REFERENCE, scenario, has_perm)
                self.assert_answers(data["old_reference_instances"][0]["values"], OLD, scenario, has_perm)
                self.assert_answers(data["new_reference_instances"][0]["values"], NEW, scenario, has_perm)

                payload = json.dumps(data)
                for value in self.hidden_values(scenario, has_perm):
                    self.assertNotIn(value, payload)

    def test_retrieve_without_request(self):
        """Without a request there is no user to check the permission of: marked forms are filtered."""
        for scenario in self.scenarios.values():
            with self.subTest(form=scenario.key):
                data = OrgUnitChangeRequestRetrieveSerializer(scenario.change_request, context={}).data

                self.assert_answers(
                    data["org_unit"]["reference_instances"][0]["values"], REFERENCE, scenario, has_perm=False
                )
                self.assert_answers(data["old_reference_instances"][0]["values"], OLD, scenario, has_perm=False)
                self.assert_answers(data["new_reference_instances"][0]["values"], NEW, scenario, has_perm=False)

    def test_list_has_no_answers(self):
        """The list serializer never shows submissions, so there is nothing to filter in it."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = OrgUnitChangeRequestListSerializer(
                    scenario.change_request, context={"request": self.make_request(user)}
                ).data
                payload = json.dumps(data)
                for value in ALL_ANSWER_VALUES:
                    self.assertNotIn(value, payload)

    def test_mobile_is_not_filtered(self):
        """The mobile serializer returns the submissions as they were collected, like the rest of the mobile sync.

        The mobile list only returns the change requests created by the user themselves (see
        `MobileOrgUnitChangeRequestViewSet.get_queryset`), and the submissions it sends back are the ones the device
        uploaded, so no PII filtering is applied to them.
        """
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                data = MobileOrgUnitChangeRequestListSerializer(
                    scenario.change_request, context={"request": self.make_request(user)}
                ).data
                values = data["new_reference_instances"][0]["json"]
                for question, value in answers(NEW).items():
                    self.assertEqual(values[question], value, question)
