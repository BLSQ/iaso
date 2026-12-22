"""PII filtering of the submission exports (see `iaso/tests/exports/test_submissions_export.py` for the rest).

Every check runs on the full matrix of:

- the user having the `iaso_submissions_pii` permission or not;
- the form not being marked as having PII (`non_pii_fields=None`), being marked with no whitelisted question
  (`non_pii_fields=[]`), or being marked with some whitelisted questions.

A question must be exported if and only if the user has the PII permission, the form is not marked, or the question
is whitelisted (see `is_visible`).

The submissions are exported in two places, both checked here with the same matrix:

- the parquet export (`build_submissions_queryset`), which keeps the questions of `possible_fields` allowed by
  `allowed_fields`, the value the views compute with `get_allowed_fields(form, user)`;
- the csv/xlsx export, whose columns come from `InstancesViewSet._file_export_columns` and whose rows come from
  `build_submissions_tabular_queryset`.

Those building blocks are checked directly, and the files actually served by `GET /api/instances/?csv=true`,
`?xlsx=true` and `?parquet=true` are checked end to end, so that a view which stops passing the requesting user to
the PII filter fails here too.
"""

import json
import tempfile

from types import SimpleNamespace

from iaso import models as m
from iaso.api.instances.views import InstancesViewSet
from iaso.exports import parquet
from iaso.exports.submissions_tabular import build_submissions_tabular_queryset
from iaso.models import MONTH, Form, Instance
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION
from iaso.test import TestCase
from iaso.tests.api.instances.test_instances_duckdb_export import csv_rows, load_xlsx
from iaso.tests.utils_parquet import BaseAPITransactionTestCase
from iaso.utils.pii import get_allowed_fields

from .parquet_helper import get_columns_from_parquet, get_rows_from_parquet


NOT_MARKED = "not_marked"
MARKED_NO_WHITELIST = "marked_no_whitelist"
MARKED_WITH_WHITELIST = "marked_with_whitelist"

FORM_CONFIGS = {
    NOT_MARKED: None,
    MARKED_NO_WHITELIST: [],
    MARKED_WITH_WHITELIST: ["muac", "district", "beds"],
}

# Flat questions, and a group holding two more. `non_pii_fields` lists question names, not paths, so `beds` is
# whitelisted above while `owner_name` stays personal data.
QUESTIONS = ["name", "phone", "muac", "district"]
GROUP = "facility"
GROUP_QUESTIONS = ["owner_name", "beds"]

# Distinctive enough to be searched for in a whole exported file
ANSWERS = {"name": "Amina Diallo", "phone": "770000001", "muac": "12.5", "district": "Northdistrict"}
GROUP_ANSWERS = {"owner_name": "Aaron Ba", "beds": "42beds"}
ALL_ANSWERS = {**ANSWERS, **GROUP_ANSWERS}

# `possible_fields` identifies the questions of a group by their path (`facility/beds`), the form descriptor (and so
# `FormVersion.questions_by_name`) by their name (`beds`).
POSSIBLE_FIELDS = [
    *({"name": name, "label": name.upper(), "type": "text"} for name in QUESTIONS),
    *({"name": f"{GROUP}/{name}", "label": name.upper(), "type": "text"} for name in GROUP_QUESTIONS),
]
FORM_DESCRIPTOR = {
    "name": "data",
    "type": "survey",
    "children": [
        *({"name": name, "label": name.upper(), "type": "text"} for name in QUESTIONS),
        {
            "name": GROUP,
            "type": "group",
            "children": [{"name": name, "label": name.upper(), "type": "text"} for name in GROUP_QUESTIONS],
        },
    ],
}


class PiiExportFixtures:
    """Fixtures and expected visibility, shared by the two test cases below.

    The columns of the exports are checked on a plain `TestCase`, the contents of an exported parquet file on a
    transaction test case: duckdb reads the database on a connection of its own, which sees committed rows only.
    """

    @classmethod
    def create_fixtures(cls):
        source = m.DataSource.objects.create(name="Source")
        cls.version = m.SourceVersion.objects.create(data_source=source, number=1)
        cls.account = m.Account.objects.create(name="Account", default_version=cls.version)
        cls.project = m.Project.objects.create(name="Project", app_id="pii.exports", account=cls.account)
        source.projects.add(cls.project)
        cls.org_unit = m.OrgUnit.objects.create(name="Clinic", version=cls.version, validation_status="VALID")

        cls.users = {
            False: cls.create_user_with_profile(
                username="user", account=cls.account, permissions=[CORE_SUBMISSIONS_PERMISSION]
            ),
            True: cls.create_user_with_profile(
                username="pii_user",
                account=cls.account,
                permissions=[CORE_SUBMISSIONS_PERMISSION, CORE_SUBMISSIONS_PII_PERMISSION],
            ),
        }
        cls.scenarios = {key: cls.create_scenario(key, non_pii_fields) for key, non_pii_fields in FORM_CONFIGS.items()}
        cls.maxDiff = None

    @classmethod
    def create_scenario(cls, key, non_pii_fields, with_form_version=True):
        form = Form.objects.create(
            name=f"Form {key}",
            form_id=f"form_{key}",
            period_type=MONTH,
            non_pii_fields=non_pii_fields,
            possible_fields=POSSIBLE_FIELDS,
        )
        form.projects.add(cls.project)
        if with_form_version:
            m.FormVersion.objects.create(form=form, version_id="1", form_descriptor=FORM_DESCRIPTOR)
        instance = cls.create_form_instance(
            form=form,
            project=cls.project,
            org_unit=cls.org_unit,
            period="202003",
            json={**ANSWERS, GROUP: dict(GROUP_ANSWERS), "_version": "1"},
        )
        return SimpleNamespace(key=key, non_pii_fields=non_pii_fields, form=form, instance=instance)

    # -- matrix and expected visibility ---------------------------------------------------------------------------

    def cases(self):
        """Every (scenario, has_pii_permission, user) combination."""
        return [
            (scenario, has_perm, self.users[has_perm])
            for scenario in self.scenarios.values()
            for has_perm in (False, True)
        ]

    @staticmethod
    def is_filtered(scenario, has_perm):
        return not has_perm and scenario.non_pii_fields is not None

    @classmethod
    def is_visible(cls, question, scenario, has_perm):
        """`question` as the export names it: a path for `possible_fields`, a name for the form descriptor."""
        return not cls.is_filtered(scenario, has_perm) or question.lower() in scenario.non_pii_fields

    def hidden_answers(self, scenario, has_perm):
        """Every answer this user must not find in the exported file, whichever column it would come from."""
        return [
            value
            for question, value in ALL_ANSWERS.items()
            # a question of the group is hidden as soon as neither its name nor its path is whitelisted
            if not self.is_visible(question, scenario, has_perm)
            and not self.is_visible(f"{GROUP}/{question}", scenario, has_perm)
        ]

    # -- the parquet export ---------------------------------------------------------------------------------------

    def export_parquet(self, scenario, user, **kwargs):
        """The parquet export of the submissions of a form, as the instances API builds it."""
        queryset, mapping = parquet.build_submissions_queryset(
            Instance.objects,
            scenario.form.id,
            allowed_fields=get_allowed_fields(scenario.form, user),
            **kwargs,
        )
        with tempfile.NamedTemporaryFile(suffix=".parquet") as tmpfile:
            parquet.export_django_query_to_parquet_via_duckdb(queryset, tmpfile.name, mapping)
            return get_columns_from_parquet(tmpfile), get_rows_from_parquet(tmpfile), mapping

    @staticmethod
    def question_columns(columns):
        """The exported columns that are answers: the submission metadata is prefixed with `iaso_subm_`."""
        return [name for name, _type in columns if not name.startswith("iaso_subm_")]

    def visible_question_paths(self, scenario, has_perm):
        """The questions of `possible_fields`, as the parquet export names them, that this user may see."""
        paths = QUESTIONS + [f"{GROUP}/{question}" for question in GROUP_QUESTIONS]
        return [path for path in paths if self.is_visible(path, scenario, has_perm)]

    # -- the csv/xlsx export --------------------------------------------------------------------------------------

    def tabular_columns(self, scenario, user):
        """Columns, question labels and answer keys of the csv/xlsx export, as `list_file_export` builds them."""
        queryset = Instance.objects.filter(form=scenario.form)
        return InstancesViewSet._file_export_columns(scenario.form, queryset, user)

    def tabular_cells(self, scenario, user):
        """The csv/xlsx row of the submission of a scenario, as json text: every cell the file would hold."""
        columns, _sub_columns, file_content_template = self.tabular_columns(scenario, user)
        queryset = build_submissions_tabular_queryset(
            Instance.objects.filter(form=scenario.form).with_status(), scenario.form, file_content_template, columns
        )
        [row] = list(queryset)
        return json.dumps(row, default=str)

    def visible_question_names(self, scenario, has_perm):
        """The questions of the form descriptor, as the csv/xlsx export names them, that this user may see."""
        names = QUESTIONS + GROUP_QUESTIONS
        return [name for name in names if self.is_visible(name, scenario, has_perm)]


class SubmissionsExportPiiTest(PiiExportFixtures, TestCase):
    """The columns of the exports: a question hidden from the user gets no column, so it can reach no cell."""

    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    # -- the parquet export ---------------------------------------------------------------------------------------

    def test_parquet_columns(self):
        """A question hidden from the user gets no column at all, so no value of it can be exported."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                columns, _rows, _mapping = self.export_parquet(scenario, user)

                self.assertEqual(self.question_columns(columns), self.visible_question_paths(scenario, has_perm))

    def test_parquet_only_question_names(self):
        """`only_question_names` selects among the questions the user may see: a hidden one is not exported.

        It is not an error either: asking for a question that is hidden by the PII configuration exports the other
        requested ones, without revealing whether it exists (`select_questions` only rejects unknown names).
        """
        requested = ["phone", "muac"]
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                columns, _rows, _mapping = self.export_parquet(scenario, user, only_question_names=requested)

                expected = [name for name in requested if self.is_visible(name, scenario, has_perm)]
                self.assertEqual(self.question_columns(columns), expected)

    def test_parquet_exclude_question_names(self):
        """`exclude_question_names` drops questions on top of the ones the PII configuration already hides."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                columns, _rows, _mapping = self.export_parquet(scenario, user, exclude_question_names=["muac"])

                expected = [path for path in self.visible_question_paths(scenario, has_perm) if path != "muac"]
                self.assertEqual(self.question_columns(columns), expected)

    def test_parquet_group_questions_are_matched_by_their_path(self):
        """`non_pii_fields` lists question names, `possible_fields` lists paths, and the parquet export compares the
        paths: a whitelisted question inside a group (`beds`) is not exported, since `facility/beds` is not `beds`.

        The export errs on the side of hiding. It changes nothing for the answers themselves: the answers of a group
        are nested under the name of the group in the submission json, which this export does not read (see
        `SubmissionsExportPiiValuesTest.test_parquet_group_answers_are_never_exported`).
        """
        scenario = self.scenarios[MARKED_WITH_WHITELIST]

        columns, _rows, mapping = self.export_parquet(scenario, self.users[False])
        self.assertNotIn(f"{GROUP}/beds", mapping)
        self.assertEqual(self.question_columns(columns), ["muac", "district"])

        columns, _rows, _mapping = self.export_parquet(scenario, self.users[True])
        self.assertIn(f"{GROUP}/beds", self.question_columns(columns))

    # -- the csv/xlsx export --------------------------------------------------------------------------------------

    def test_tabular_columns(self):
        """csv/xlsx: the question columns come from the form version, which names the questions of a group by their
        own name -- so a whitelisted `beds` does get a column here, unlike in the parquet export."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                columns, sub_columns, file_content_template = self.tabular_columns(scenario, user)

                expected = self.visible_question_names(scenario, has_perm)
                self.assertEqual(list(file_content_template), expected)
                titles = [column["title"] for column in columns]
                self.assertEqual([title for title in titles if title in QUESTIONS + GROUP_QUESTIONS], expected)
                # the labels are aligned with the columns, and only the questions have one
                self.assertEqual(len(sub_columns), len(columns))
                self.assertEqual(sub_columns[-len(expected) :] if expected else [], [name.upper() for name in expected])

    def test_tabular_rows(self):
        """The rows are computed from the columns, so a hidden answer reaches no cell of the file."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                cells = self.tabular_cells(scenario, user)

                for question, value in ANSWERS.items():
                    if self.is_visible(question, scenario, has_perm):
                        self.assertIn(value, cells, question)
                for value in self.hidden_answers(scenario, has_perm):
                    self.assertNotIn(value, cells)

    def test_tabular_columns_without_a_form_version(self):
        """Fallback branch of `_file_export_columns`: with no form version, the columns are the keys of the first
        submission, filtered with `filter_submission_json`.

        The answers of a group are nested, so this branch keeps the group itself (`facility`) as a column as soon as
        one of its questions is whitelisted.
        """
        for key, non_pii_fields in FORM_CONFIGS.items():
            scenario = self.create_scenario(f"{key}_no_version", non_pii_fields, with_form_version=False)
            for has_perm in (False, True):
                with self.subTest(form=key, pii_permission=has_perm):
                    _columns, _sub_columns, file_content_template = self.tabular_columns(scenario, self.users[has_perm])

                    expected = ["_version", *self.visible_question_names(scenario, has_perm)]
                    expected = [name for name in expected if name not in GROUP_QUESTIONS]
                    # `filter_pii` keeps a group with its whitelisted questions only, and drops it when nothing is
                    # left in it
                    if any(self.is_visible(name, scenario, has_perm) for name in GROUP_QUESTIONS):
                        expected.append(GROUP)
                    self.assertEqual(sorted(file_content_template), sorted(expected))

    def test_tabular_rows_without_a_form_version(self):
        """The flat answers of the fallback branch are filtered like in the main branch."""
        for key, non_pii_fields in FORM_CONFIGS.items():
            scenario = self.create_scenario(f"{key}_no_version_rows", non_pii_fields, with_form_version=False)
            for has_perm in (False, True):
                with self.subTest(form=key, pii_permission=has_perm):
                    cells = self.tabular_cells(scenario, self.users[has_perm])

                    for question, value in ANSWERS.items():
                        if self.is_visible(question, scenario, has_perm):
                            self.assertIn(value, cells, question)
                        else:
                            self.assertNotIn(value, cells, question)

    def test_tabular_rows_without_a_form_version_export_the_whole_group(self):
        """FINDING: in this branch, a group with one whitelisted question brings back its hidden answers too.

        `_file_export_columns` filters the answers of the first submission with `filter_submission_json`, which
        keeps a group with its whitelisted questions only (`{"beds": ...}`). The column it then adds is named after
        the group, and `build_submissions_tabular_queryset` reads `json->'facility'` from the database: the cell
        holds the whole group as collected, `owner_name` included.

        Narrow: only a form with no form version at all takes this branch (`questions_by_name` is then empty), and
        only a group holding both a whitelisted and a hidden question leaks -- with nothing whitelisted in it, the
        group is dropped from the template and gets no column. The main branch is not affected: its columns are the
        question names of the form version, so a group is never a column of its own.

        Pinned here rather than fixed, so that the day the branch stops exporting the groups this test says so.
        """
        scenario = self.create_scenario("leak_no_version", FORM_CONFIGS[MARKED_WITH_WHITELIST], with_form_version=False)
        cells = self.tabular_cells(scenario, self.users[False])

        self.assertIn(GROUP_ANSWERS["beds"], cells, "`beds` is whitelisted")
        self.assertIn(GROUP_ANSWERS["owner_name"], cells, "`owner_name` is not, but comes back inside the group")


class SubmissionsExportPiiValuesTest(PiiExportFixtures, BaseAPITransactionTestCase):
    """The contents of the exported files: built directly, and served by `GET /api/instances/`.

    duckdb reads the database on a connection of its own, which only sees committed rows: a transaction test case,
    where each test pays a flush of the tables, hence the subtests rather than one test per case.
    """

    def setUp(self):
        super().setUp()
        self.create_fixtures()

    def download(self, scenario, user, file_format):
        """The file served by the instances API to `user` for the submissions of a scenario."""
        self.client.force_authenticate(user)
        response = self.client.get(
            "/api/instances/", {"form_ids": scenario.form.id, file_format: "true", "order": "id"}
        )
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content)
        response.close()
        return content

    def assert_answers(self, cells, scenario, has_perm):
        """`cells`: every value of the file, as text. Visible flat answers are there, hidden ones nowhere."""
        for question, value in ANSWERS.items():
            if self.is_visible(question, scenario, has_perm):
                self.assertIn(value, cells, question)
        for value in self.hidden_answers(scenario, has_perm):
            self.assertNotIn(value, cells)

    def test_api_csv_export(self):
        """`GET /api/instances/?csv=true` filters the columns and the cells with the requesting user."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                content = self.download(scenario, user, "csv")
                header, *rows = csv_rows(content)

                question_columns = [title for title in header if title in QUESTIONS + GROUP_QUESTIONS]
                self.assertEqual(question_columns, self.visible_question_names(scenario, has_perm))
                self.assertEqual(len(rows), 1)
                self.assert_answers(content.decode("utf-8"), scenario, has_perm)

    def test_api_xlsx_export(self):
        """`GET /api/instances/?xlsx=true` filters the columns, the labels and the cells with the requesting user."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                header, labels, *rows = load_xlsx(self.download(scenario, user, "xlsx"))[0]

                expected = self.visible_question_names(scenario, has_perm)
                self.assertEqual([title for title in header if title in QUESTIONS + GROUP_QUESTIONS], expected)
                self.assertEqual([label for label in labels if label], [name.upper() for name in expected])
                self.assertEqual(len(rows), 1)
                cells = json.dumps([header, labels, *rows], default=str)
                self.assert_answers(cells, scenario, has_perm)

    def test_api_parquet_export(self):
        """`GET /api/instances/?parquet=true` filters the columns and the cells with the requesting user."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                content = self.download(scenario, user, "parquet")
                with tempfile.NamedTemporaryFile(suffix=".parquet") as tmpfile:
                    tmpfile.write(content)
                    tmpfile.flush()
                    columns = get_columns_from_parquet(tmpfile)
                    [row] = get_rows_from_parquet(tmpfile)

                self.assertEqual(self.question_columns(columns), self.visible_question_paths(scenario, has_perm))
                self.assert_answers(json.dumps(row, default=str), scenario, has_perm)

    def test_parquet_values(self):
        """The answers of the exported columns, and no trace of the hidden ones anywhere in the file."""
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                _columns, rows, _mapping = self.export_parquet(scenario, user)
                [row] = rows

                for question, value in ANSWERS.items():
                    if self.is_visible(question, scenario, has_perm):
                        self.assertEqual(row[question], value, question)
                    else:
                        self.assertNotIn(question, row)
                cells = json.dumps(row, default=str)
                for value in self.hidden_answers(scenario, has_perm):
                    self.assertNotIn(value, cells)

    def test_parquet_group_answers_are_never_exported(self):
        """The answers of a group are nested under the name of the group, which this export does not read: with the
        PII permission, the columns of the group are exported and hold no value."""
        scenario = self.scenarios[MARKED_WITH_WHITELIST]
        _columns, rows, _mapping = self.export_parquet(scenario, self.users[True])
        [row] = rows

        self.assertIsNone(row[f"{GROUP}/beds"])
        self.assertIsNone(row[f"{GROUP}/owner_name"])
        self.assertNotIn(GROUP_ANSWERS["owner_name"], json.dumps(row, default=str))
