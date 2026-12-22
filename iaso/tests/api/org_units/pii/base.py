"""Shared setup of the PII filtering tests on the org units API (`/api/orgunits/`).

Every check runs on the full matrix of:

- the user having the `iaso_submissions_pii` permission or not;
- the form of the reference submission not being marked as having PII (`non_pii_fields=None`), being marked with no
  whitelisted question (`non_pii_fields=[]`), or being marked with some whitelisted questions.

An answer must be visible if and only if the user has the PII permission, the form is not marked, or the question is
whitelisted (see `is_visible`). The submissions hold a group of questions (`GROUP`) besides the flat ones, so that
the filtering is also checked inside a nested object, where a group left without any visible question is dropped.

An org unit shows submissions in one place only: its reference instances, serialized by
`OrgUnit.get_reference_instances_details_for_api` (`iaso/models/org_unit.py`), which filters each one with
`filter_instance_payload`. Besides the answers (`file_content`), that filtering removes the link to the raw XML file
(`file_url`, which contains every answer) and the attachments of the hidden questions (`files`) -- the submissions
below hold two answers that look like a file name (`FILE_QUESTIONS`), each with its attachment.

Each form configuration has its own org unit and form. Every org unit also has a second reference instance, of a
form that is not marked (`open_form`): the configuration follows the form, not the org unit, so those answers stay
visible right next to a filtered submission.
"""

from types import SimpleNamespace

from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from iaso import models as m
from iaso.permissions.core_permissions import (
    CORE_ORG_UNITS_PERMISSION,
    CORE_ORG_UNITS_READ_PERMISSION,
    CORE_SUBMISSIONS_PII_PERMISSION,
)
from iaso.test import APITestCase


NOT_MARKED = "not_marked"
MARKED_NO_WHITELIST = "marked_no_whitelist"
MARKED_WITH_WHITELIST = "marked_with_whitelist"

FORM_CONFIGS = {
    NOT_MARKED: None,
    MARKED_NO_WHITELIST: [],
    MARKED_WITH_WHITELIST: ["muac", "district", "beds", "plan"],
}

POSSIBLE_FIELDS = [
    {"name": "name", "label": "Name", "type": "text"},
    {"name": "phone", "label": "Phone", "type": "text"},
    {"name": "muac", "label": "MUAC", "type": "decimal"},
    {"name": "district", "label": "District", "type": "text"},
    {"name": "photo", "label": "Photo of the patient", "type": "photo"},
    {"name": "plan", "label": "Photo of the site plan", "type": "photo"},
    {"name": "facility/owner_name", "label": "Name of the owner", "type": "text"},
    {"name": "facility/beds", "label": "Number of beds", "type": "integer"},
]
QUESTIONS = ["name", "phone", "muac", "district"]

# Questions whose answer is a file name: each has an attachment, kept only if the question itself is kept.
FILE_QUESTIONS = ["photo", "plan"]

# A group of questions, stored as a nested object in the submission. `non_pii_fields` lists question names, not
# paths, so `beds` is whitelisted above while `owner_name` stays personal data.
GROUP = "facility"
GROUP_QUESTIONS = ["owner_name", "beds"]

ALL_QUESTIONS = QUESTIONS + FILE_QUESTIONS + GROUP_QUESTIONS

# The question definitions of the form version, returned as `form_descriptor` next to the answers
FORM_DESCRIPTOR = {
    "name": "data",
    "type": "survey",
    "children": [
        {"name": "name", "type": "text", "label": "Name"},
        {"name": "phone", "type": "text", "label": "Phone"},
        {"name": "muac", "type": "decimal", "label": "MUAC"},
        {"name": "district", "type": "text", "label": "District"},
        {"name": "photo", "type": "photo", "label": "Photo of the patient"},
        {"name": "plan", "type": "photo", "label": "Photo of the site plan"},
        {
            "name": GROUP,
            "type": "group",
            "children": [
                {"name": "owner_name", "type": "text", "label": "Name of the owner"},
                {"name": "beds", "type": "integer", "label": "Number of beds"},
            ],
        },
    ],
}


def open_key(key):
    """The answers of the submission of the form that is not marked, in the org unit of the `key` scenario."""
    return f"{key}_open"


def answer_value(question, key):
    """Each answer is unique across the scenarios, so that it can be searched for in any payload."""
    if question in FILE_QUESTIONS:
        return f"{key}_{question}.jpg"
    return f"{key}_{question}_value"


def answers(key):
    """The submission of one org unit, as stored: the flat questions of the form, plus a group holding two more."""
    values = {question: answer_value(question, key) for question in QUESTIONS + FILE_QUESTIONS}
    values[GROUP] = {question: answer_value(question, key) for question in GROUP_QUESTIONS}
    return values


# Every answer of every submission of every scenario, to check that none of them leaks where no answer is expected
ALL_ANSWER_VALUES = [
    answer_value(question, key)
    for scenario_key in FORM_CONFIGS
    for key in (scenario_key, open_key(scenario_key))
    for question in ALL_QUESTIONS
]


class OrgUnitPiiTestCase(APITestCase):
    """Base class of the org units PII tests: the scenarios of the matrix and the rules they are checked against."""

    @classmethod
    def setUpTestData(cls):
        cls.data_source = m.DataSource.objects.create(name="Data source", public=True)
        cls.version = m.SourceVersion.objects.create(data_source=cls.data_source, number=1)
        cls.account = m.Account.objects.create(name="Account", default_version=cls.version)
        cls.project = m.Project.objects.create(name="Project", app_id="foo.bar.baz", account=cls.account)
        cls.data_source.projects.set([cls.project])
        cls.org_unit_type = m.OrgUnitType.objects.create(name="Org unit type")
        cls.org_unit_type.projects.set([cls.project])

        # The form of the second reference instance of every org unit: not marked, so never filtered.
        cls.open_form = cls.create_pii_form("open", non_pii_fields=None)

        cls.users = {
            False: cls.create_user_with_profile(
                username="user", account=cls.account, permissions=[CORE_ORG_UNITS_PERMISSION]
            ),
            True: cls.create_user_with_profile(
                username="pii_user",
                account=cls.account,
                permissions=[CORE_ORG_UNITS_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION],
            ),
        }
        # Same two users with a read-only access to the org units: reading is allowed, editing is not.
        cls.readers = {
            False: cls.create_user_with_profile(
                username="reader", account=cls.account, permissions=[CORE_ORG_UNITS_READ_PERMISSION]
            ),
            True: cls.create_user_with_profile(
                username="pii_reader",
                account=cls.account,
                permissions=[CORE_ORG_UNITS_READ_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION],
            ),
        }
        cls.scenarios = {key: cls.create_scenario(key, non_pii_fields) for key, non_pii_fields in FORM_CONFIGS.items()}

    @classmethod
    def create_pii_form(cls, key, non_pii_fields):
        form = m.Form.objects.create(
            name=f"Form {key}",
            form_id=f"form_{key}",
            non_pii_fields=non_pii_fields,
            possible_fields=POSSIBLE_FIELDS,
        )
        form.projects.add(cls.project)
        m.FormVersion.objects.create(form=form, version_id="1", form_descriptor=FORM_DESCRIPTOR)
        return form

    @classmethod
    def create_reference_instance(cls, org_unit, form, key):
        """A reference submission of `org_unit`, with one attachment per question whose answer is a file name."""
        instance = cls.create_form_instance(
            form=form,
            project=cls.project,
            org_unit=org_unit,
            json={**answers(key), "_version": "1"},
        )
        for question in FILE_QUESTIONS:
            m.InstanceFile.objects.create(instance=instance, file=f"attachments/{answer_value(question, key)}")
        m.OrgUnitReferenceInstance.objects.create(org_unit=org_unit, form=form, instance=instance)
        return instance

    @classmethod
    def create_scenario(cls, key, non_pii_fields):
        org_unit = m.OrgUnit.objects.create(
            name=f"Org unit {key}",
            org_unit_type=cls.org_unit_type,
            version=cls.version,
            validation_status=m.OrgUnit.VALIDATION_VALID,
        )
        form = cls.create_pii_form(key, non_pii_fields)
        return SimpleNamespace(
            key=key,
            non_pii_fields=non_pii_fields,
            org_unit=org_unit,
            form=form,
            instance=cls.create_reference_instance(org_unit, form, key),
            open_instance=cls.create_reference_instance(org_unit, cls.open_form, open_key(key)),
        )

    # -- matrix and expected visibility ---------------------------------------------------------------------------

    def cases(self):
        """Every (scenario, has_pii_permission, user) combination."""
        return [
            (scenario, has_perm, self.users[has_perm])
            for scenario in self.scenarios.values()
            for has_perm in (False, True)
        ]

    def reader_cases(self):
        """The same combinations, with the users who can only read the org units."""
        return [
            (scenario, has_perm, self.readers[has_perm])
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
        request = Request(APIRequestFactory().get("/api/orgunits/"))
        request.user = user
        return request

    def find_instance(self, reference_instances, instance):
        [row] = [row for row in reference_instances if row["id"] == instance.pk]
        return row

    def assert_answers(self, file_content, scenario, has_perm):
        """Check the answers of the submission of the form of a scenario, as returned in its `file_content`."""
        self.assertEqual(file_content["_version"], "1")  # technical keys are always kept
        for question in QUESTIONS + FILE_QUESTIONS:
            if self.is_visible(question, scenario, has_perm):
                self.assertEqual(file_content.get(question), answer_value(question, scenario.key), question)
            else:
                self.assertNotIn(question, file_content)
        self.assert_group_answers(file_content, scenario, has_perm)

    def assert_group_answers(self, file_content, scenario, has_perm):
        """The questions of a group are filtered like the others, and a group left empty is dropped entirely."""
        visible = [question for question in GROUP_QUESTIONS if self.is_visible(question, scenario, has_perm)]
        if not visible:
            self.assertNotIn(GROUP, file_content)
            return
        group = file_content[GROUP]
        for question in GROUP_QUESTIONS:
            if question in visible:
                self.assertEqual(group.get(question), answer_value(question, scenario.key), question)
            else:
                self.assertNotIn(question, group)

    def assert_attachments(self, payload, scenario, has_perm):
        """The raw XML holds every answer, and an attachment is kept only if its own question was kept."""
        if self.is_filtered(scenario, has_perm):
            self.assertIsNone(payload["file_url"])
        else:
            self.assertIsNotNone(payload["file_url"])

        expected = {
            answer_value(question, scenario.key)
            for question in FILE_QUESTIONS
            if self.is_visible(question, scenario, has_perm)
        }
        self.assertEqual({url.rsplit("/", 1)[-1] for url in payload["files"]}, expected)

    def assert_reference_instances(self, reference_instances, scenario, has_perm):
        """Check the whole `reference_instances` payload of the org unit of a scenario."""
        self.assertEqual(len(reference_instances), 2)

        payload = self.find_instance(reference_instances, scenario.instance)
        self.assert_answers(payload["file_content"], scenario, has_perm)
        self.assert_attachments(payload, scenario, has_perm)
        # The question definitions are not personal data: the labels are needed to render the visible answers.
        self.assertEqual(payload["form_descriptor"], FORM_DESCRIPTOR)

        self.assert_open_form_answers(reference_instances, scenario)

    def assert_open_form_answers(self, reference_instances, scenario):
        """The submission of the form that is not marked keeps every answer, next to a filtered one."""
        payload = self.find_instance(reference_instances, scenario.open_instance)
        self.assertEqual(payload["file_content"], {**answers(open_key(scenario.key)), "_version": "1"})
        self.assertIsNotNone(payload["file_url"])
        self.assertEqual(len(payload["files"]), len(FILE_QUESTIONS))

    def hidden_values(self, scenario, has_perm):
        """Every answer this user must not see in this scenario."""
        return [
            answer_value(question, scenario.key)
            for question in ALL_QUESTIONS
            if not self.is_visible(question, scenario, has_perm)
        ]
