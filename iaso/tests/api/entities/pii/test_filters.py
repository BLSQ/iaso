"""PII filtering in the entities filters. See `base.py` for the matrix and the expected visibility."""

from unittest import skipIf

from rest_framework.exceptions import PermissionDenied

from iaso import models as m
from iaso.api.entities.filters import EntityFilterSet, EntityOrderingFilter, restricted_reference_forms
from iaso.plugins import is_trypelim_plugin_active
from iaso.tests.api.entities.pii.base import (
    ANSWERS_A,
    FIELDS_SEARCH_QUESTIONS,
    MARKED_WITH_WHITELIST,
    SEARCH_TOKENS_A,
    SORTABLE_QUESTIONS,
    EntityPiiTestCase,
)


class EntityPiiFiltersTestCase(EntityPiiTestCase):
    def filter_entities(self, scenario, user, data):
        """Entities of the scenario's account matching `data`, through `EntityFilterSet` only."""
        filterset = EntityFilterSet(
            data=data,
            queryset=m.Entity.objects.filter(account=scenario.account),
            request=self.make_request(user),
        )
        return list(filterset.qs)

    def test_restricted_reference_forms(self):
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                expected = [scenario.form] if self.is_filtered(scenario, has_perm) else []
                self.assertEqual(restricted_reference_forms(user), expected)

    @skipIf(is_trypelim_plugin_active(), "Trypelim: the search matches exact names in the trypelim name questions")
    def test_search(self):
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                for question, token in SEARCH_TOKENS_A.items():
                    expected = [scenario.entity_a] if self.is_visible(question, scenario, has_perm) else []
                    self.assertEqual(self.filter_entities(scenario, user, {"search": token}), expected, question)

    def test_search_trypelim_name_questions(self):
        """The name questions searched by trypelim follow the PII rules (the core search gives the same results)."""
        answers = {
            "first_name": "Kabongo",
            "post_name": "Mbuyi",
            "last_name": "Tshibanda",
            "mother_last_name": "Ngalula",
        }
        whitelisted_scenario = self.scenarios[MARKED_WITH_WHITELIST]
        whitelisted_scenario.form.non_pii_fields = [*whitelisted_scenario.non_pii_fields, "post_name"]
        whitelisted_scenario.form.save()
        for scenario in self.scenarios.values():
            instance = scenario.entity_a.attributes
            instance.json = {**instance.json, **answers}
            instance.save()

        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                non_pii_fields = scenario.form.non_pii_fields
                visible = {
                    question for question in answers if has_perm or non_pii_fields is None or question in non_pii_fields
                }

                for question, token in answers.items():
                    expected = [scenario.entity_a] if question in visible else []
                    self.assertEqual(self.filter_entities(scenario, user, {"search": token}), expected, question)
                    # Combined with another name, the hidden ones still don't match
                    combined = f"{answers['post_name']} {token}"
                    expected = [scenario.entity_a] if {question, "post_name"} <= visible else []
                    self.assertEqual(self.filter_entities(scenario, user, {"search": combined}), expected, question)

    def test_fields_search(self):
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                for question in FIELDS_SEARCH_QUESTIONS:
                    data = {"fields_search": self.fields_search(scenario, question, ANSWERS_A[question])}
                    if self.can_fields_search(scenario, has_perm):
                        self.assertEqual(self.filter_entities(scenario, user, data), [scenario.entity_a], question)
                    else:
                        with self.assertRaises(PermissionDenied):
                            self.filter_entities(scenario, user, data)

    def test_ordering(self):
        for scenario, has_perm, user in self.cases():
            with self.subTest(form=scenario.key, pii_permission=has_perm):
                for question in SORTABLE_QUESTIONS:
                    request = self.make_request(user, {"order": f"-{question},id"})
                    ordering = EntityOrderingFilter().get_ordering(request, m.Entity.objects.all(), view=None)
                    if self.is_visible(question, scenario, has_perm):
                        self.assertEqual(ordering, [f"-attributes__json__{question}", "id"])
                    else:
                        self.assertEqual(ordering, ["id"])  # model fields are not affected
