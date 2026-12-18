"""Shared setup of the PII filtering tests on the org unit change requests API (`/api/orgunits/changes/`).

Every check runs on the full matrix of:

- the user having the `iaso_submissions_pii` permission or not;
- the form of the submissions not being marked as having PII (`non_pii_fields=None`), being marked with no
  whitelisted question (`non_pii_fields=[]`), or being marked with some whitelisted questions.

An answer must be visible if and only if the user has the PII permission, the form is not marked, or the question is
whitelisted (see `is_visible`). The submissions hold a group of questions (`GROUP`) besides the flat ones, so that
the filtering is also checked inside a nested object, where a group left without any visible question is dropped.

A change request shows submissions in three places, all serialized by `InstanceForChangeRequestSerializer`: the
reference instances of the org unit as it is now, the `old_reference_instances` and the `new_reference_instances`.
Each one is a submission of its own here (see `SLOTS`), with its own answers, so that a filtering applied to one of
them only would be visible.

Each form configuration has its own org unit, form and change request, so that the submissions of a scenario can
never appear in the payload of another one.
"""

from types import SimpleNamespace

from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from iaso import models as m
from iaso.permissions.core_permissions import (
    CORE_ORG_UNITS_CHANGE_REQUEST_REVIEW_PERMISSION,
    CORE_SUBMISSIONS_PII_PERMISSION,
)
from iaso.test import APITestCase


NOT_MARKED = "not_marked"
MARKED_NO_WHITELIST = "marked_no_whitelist"
MARKED_WITH_WHITELIST = "marked_with_whitelist"

FORM_CONFIGS = {
    NOT_MARKED: None,
    MARKED_NO_WHITELIST: [],
    MARKED_WITH_WHITELIST: ["muac", "district", "beds"],
}

POSSIBLE_FIELDS = [
    {"name": "name", "label": "Name", "type": "text"},
    {"name": "phone", "label": "Phone", "type": "text"},
    {"name": "muac", "label": "MUAC", "type": "decimal"},
    {"name": "district", "label": "District", "type": "text"},
    {"name": "facility/owner_name", "label": "Name of the owner", "type": "text"},
    {"name": "facility/beds", "label": "Number of beds", "type": "integer"},
]
QUESTIONS = ["name", "phone", "muac", "district"]

# A group of questions, stored as a nested object in the submission. `non_pii_fields` lists question names, not
# paths, so `beds` is whitelisted above while `owner_name` stays personal data.
GROUP = "facility"
GROUP_QUESTIONS = ["owner_name", "beds"]
ALL_QUESTIONS = QUESTIONS + GROUP_QUESTIONS

REFERENCE = "reference"
OLD = "old"
NEW = "new"
SLOTS = (REFERENCE, OLD, NEW)


def answer_value(question, slot):
    """Each answer is unique, so that it can be searched for in a payload."""
    return f"{question}_{slot}_value"


def answers(slot):
    """The submission of one slot, as stored: the questions of the form, plus a group holding two more."""
    values = {question: answer_value(question, slot) for question in QUESTIONS}
    values[GROUP] = {question: answer_value(question, slot) for question in GROUP_QUESTIONS}
    return values


# Every answer of every submission of a scenario, to check that none of them leaks where no answer is expected
ALL_ANSWER_VALUES = [answer_value(question, slot) for slot in SLOTS for question in ALL_QUESTIONS]


class ChangeRequestPiiTestCase(APITestCase):
    """Base class of the change requests PII tests: the scenarios of the matrix and the rules they are checked
    against."""

    @classmethod
    def setUpTestData(cls):
        organization = m.Organization.objects.create(name="Organization")
        cls.data_source = m.DataSource.objects.create(name="Data source", organization=organization)
        cls.version = m.SourceVersion.objects.create(data_source=cls.data_source, number=1)
        cls.account = m.Account.objects.create(name="Account", default_version=cls.version, organization=organization)
        cls.project = m.Project.objects.create(name="Project", app_id="foo.bar.baz", account=cls.account)
        cls.data_source.projects.set([cls.project])
        cls.org_unit_type = m.OrgUnitType.objects.create(name="Org unit type", organization=organization)
        cls.org_unit_type.projects.set([cls.project])
        # Both users can review: approving a change request returns a change request payload too.
        cls.users = {
            False: cls.create_user_with_profile(
                username="user",
                account=cls.account,
                permissions=[CORE_ORG_UNITS_CHANGE_REQUEST_REVIEW_PERMISSION],
            ),
            True: cls.create_user_with_profile(
                username="pii_user",
                account=cls.account,
                permissions=[CORE_ORG_UNITS_CHANGE_REQUEST_REVIEW_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION],
            ),
        }
        # Same two users without the review permission: reading a change request only needs to be authenticated.
        cls.non_reviewers = {
            False: cls.create_user_with_profile(username="reader", account=cls.account),
            True: cls.create_user_with_profile(
                username="pii_reader", account=cls.account, permissions=[CORE_SUBMISSIONS_PII_PERMISSION]
            ),
        }
        cls.scenarios = {key: cls.create_scenario(key, non_pii_fields) for key, non_pii_fields in FORM_CONFIGS.items()}

    @classmethod
    def create_scenario(cls, key, non_pii_fields):
        org_unit = m.OrgUnit.objects.create(
            name=f"Org unit {key}",
            org_unit_type=cls.org_unit_type,
            version=cls.version,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )
        form = m.Form.objects.create(
            name=f"Form {key}",
            form_id=f"form_{key}",
            non_pii_fields=non_pii_fields,
            possible_fields=POSSIBLE_FIELDS,
        )
        form.projects.add(cls.project)
        m.FormVersion.objects.create(form=form, version_id="1", form_descriptor={})

        instances = {
            slot: cls.create_form_instance(
                form=form,
                project=cls.project,
                org_unit=org_unit,
                json={**answers(slot), "_version": "1"},
            )
            for slot in SLOTS
        }
        # The reference instance of the org unit as it is now, shown in `org_unit.reference_instances`.
        m.OrgUnitReferenceInstance.objects.create(org_unit=org_unit, form=form, instance=instances[REFERENCE])

        return SimpleNamespace(
            key=key,
            non_pii_fields=non_pii_fields,
            org_unit=org_unit,
            form=form,
            instances=instances,
            change_request=cls.create_change_request(org_unit, instances),
        )

    @classmethod
    def create_change_request(cls, org_unit, instances):
        """A change request in status `NEW`. The review tests create their own, since a review changes the status."""
        change_request = m.OrgUnitChangeRequest.objects_include_deleted.create(
            org_unit=org_unit,
            new_name=f"New name of {org_unit.name}",
            requested_fields=["new_name", "new_reference_instances"],
        )
        change_request.new_reference_instances.set([instances[NEW]])
        change_request.old_reference_instances.set([instances[OLD]])
        return change_request

    # -- matrix and expected visibility ---------------------------------------------------------------------------

    def cases(self):
        """Every (scenario, has_pii_permission, user) combination."""
        return [
            (scenario, has_perm, self.users[has_perm])
            for scenario in self.scenarios.values()
            for has_perm in (False, True)
        ]

    def non_reviewer_cases(self):
        """The same combinations, with the users who cannot review."""
        return [
            (scenario, has_perm, self.non_reviewers[has_perm])
            for scenario in self.scenarios.values()
            for has_perm in (False, True)
        ]

    @staticmethod
    def is_filtered(scenario, has_perm):
        return not has_perm and scenario.non_pii_fields is not None

    @classmethod
    def is_visible(cls, question, scenario, has_perm):
        return not cls.is_filtered(scenario, has_perm) or question in scenario.non_pii_fields

    # -- shared helpers -------------------------------------------------------------------------------------------

    @staticmethod
    def make_request(user):
        request = Request(APIRequestFactory().get("/api/orgunits/changes/"))
        request.user = user
        return request

    def assert_answers(self, values, slot, scenario, has_perm):
        """Check the answers of the submission of one slot, as returned in the `values` of a change request."""
        self.assertEqual(values["_version"], "1")  # technical keys are always kept
        for question in QUESTIONS:
            if self.is_visible(question, scenario, has_perm):
                self.assertEqual(values.get(question), answer_value(question, slot), question)
            else:
                self.assertNotIn(question, values)
        self.assert_group_answers(values, slot, scenario, has_perm)

    def assert_group_answers(self, values, slot, scenario, has_perm):
        """The questions of a group are filtered like the others, and a group left empty is dropped entirely."""
        visible = [question for question in GROUP_QUESTIONS if self.is_visible(question, scenario, has_perm)]
        if not visible:
            self.assertNotIn(GROUP, values)
            return
        group = values[GROUP]
        for question in GROUP_QUESTIONS:
            if question in visible:
                self.assertEqual(group.get(question), answer_value(question, slot), question)
            else:
                self.assertNotIn(question, group)

    def hidden_values(self, scenario, has_perm):
        """Every answer this user must not see in this scenario, whichever submission it comes from."""
        return [
            answer_value(question, slot)
            for slot in SLOTS
            for question in ALL_QUESTIONS
            if not self.is_visible(question, scenario, has_perm)
        ]
