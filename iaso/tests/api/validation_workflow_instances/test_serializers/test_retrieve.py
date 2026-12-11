import datetime

from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase

from iaso.api.validation_workflow_instances.serializers.retrieve import (
    NestedSubmissionSerializer,
    NestedTimelineSerializer,
    ValidationWorkflowInstanceRetrieveSerializer,
    get_instance_display_name,
    get_node_positions,
    get_user_role_ids,
)
from iaso.models import Account, UserRole, ValidationNodeTemplate, ValidationWorkflow
from iaso.models.validation_workflow.validation_node import ValidationNodeStatus
from iaso.test import APITestCase


def at(day):
    return datetime.datetime(2026, 12, day, tzinfo=datetime.timezone.utc)


class RolesQuerySet(list):
    """Stands for a prefetched `roles_required` manager"""

    def all(self):
        return self


class DisplayNameTestCase(SimpleTestCase):
    @staticmethod
    def instance(label_keys, json, non_pii_fields=None):
        form = SimpleNamespace(label_keys=label_keys, non_pii_fields=non_pii_fields)
        return SimpleNamespace(form=form, json=json)

    def test_values_of_the_label_keys(self):
        instance = self.instance(["code", "beds"], {"code": "CS-001", "beds": 12})
        self.assertEqual(get_instance_display_name(instance, user=None), "CS-001 - 12")

    def test_skips_missing_and_empty_answers(self):
        instance = self.instance(["code", "name", "phone"], {"code": "CS-001", "name": ""})
        self.assertEqual(get_instance_display_name(instance, user=None), "CS-001")

    def test_none_without_anything_to_show(self):
        cases = {
            "no form": SimpleNamespace(form=None, json={"code": "CS-001"}),
            "no label keys": self.instance([], {"code": "CS-001"}),
            "json is not an object": self.instance(["code"], ["CS-001"]),
            "no answer": self.instance(["code"], {"code": None}),
        }
        for name, instance in cases.items():
            with self.subTest(name):
                self.assertIsNone(get_instance_display_name(instance, user=None))


class NodePositionsTestCase(SimpleTestCase):
    def test_positions_start_at_one(self):
        self.assertEqual(
            get_node_positions(["check", "district", "national"]), {"check": 1, "district": 2, "national": 3}
        )
        self.assertEqual(get_node_positions([]), {})


class VersionsTestCase(SimpleTestCase):
    def test_each_version_ends_when_the_next_one_starts(self):
        def node(day, status):
            return SimpleNamespace(created_at=at(day), status=status)

        third = node(9, ValidationNodeStatus.NEW_VERSION)
        second = node(5, ValidationNodeStatus.NEW_VERSION)
        first = node(1, ValidationNodeStatus.SUBMISSION)
        steps = [node(day, ValidationNodeStatus.ACCEPTED) for day in (10, 6, 2)]
        instance = SimpleNamespace(prefetched_validation_nodes=[steps[0], third, steps[1], second, steps[2], first])

        versions = ValidationWorkflowInstanceRetrieveSerializer._get_versions(instance)

        self.assertEqual(versions, [third, second, first])
        self.assertIsNone(third.next_created_at)
        self.assertEqual(second.next_created_at, at(9))
        self.assertEqual(first.next_created_at, at(5))


class NextTemplatesTestCase(SimpleTestCase):
    def test_steps_not_reached_by_the_version_last_step_first(self):
        templates = [
            SimpleNamespace(pk=pk, slug=slug)
            for pk, slug in [(1, "check"), (2, "district"), (3, "national"), (4, "removed"), (5, "also-removed")]
        ]
        version = SimpleNamespace(created_at=at(5))
        instance = SimpleNamespace(
            prefetched_validation_nodes=[
                SimpleNamespace(node_id=1, created_at=at(6)),  # reached by this version
                SimpleNamespace(node_id=2, created_at=at(2)),  # reached by an earlier version only
            ]
        )
        serializer = NestedSubmissionSerializer(
            context={
                "instance": instance,
                "workflow_templates": templates,
                "node_positions": get_node_positions(["check", "district", "national"]),
            }
        )

        next_templates = serializer._get_next_templates(version)

        # steps missing from the workflow's graph go last
        self.assertEqual(
            [template.slug for template in next_templates], ["national", "district", "removed", "also-removed"]
        )


class RequiredRolesTestCase(SimpleTestCase):
    def test_roles_of_the_prefetched_template(self):
        role = SimpleNamespace(pk=1)
        node = SimpleNamespace(node_id=7, node=SimpleNamespace(roles_required=RolesQuerySet()))
        template = SimpleNamespace(roles_required=RolesQuerySet([role]))
        serializer = NestedTimelineSerializer(context={"templates_by_id": {7: template}})

        self.assertEqual(serializer.get_required_role_objects(node), [role])

    def test_roles_of_the_node_template_when_not_prefetched(self):
        role = SimpleNamespace(pk=1)
        node = SimpleNamespace(node_id=7, node=SimpleNamespace(roles_required=RolesQuerySet([role])))

        self.assertEqual(NestedTimelineSerializer(context={}).get_required_role_objects(node), [role])


class RolesWithDatabaseTestCase(APITestCase):
    def setUp(self):
        self.account = Account.objects.create(name="account")
        self.district = UserRole.objects.create(account=self.account, group=Group.objects.create(name="1_district"))
        self.national = UserRole.objects.create(account=self.account, group=Group.objects.create(name="1_national"))
        self.unused = UserRole.objects.create(account=self.account, group=Group.objects.create(name="1_unused"))
        self.workflow = ValidationWorkflow.objects.create(name="Workflow", account=self.account)

    def serializer_for(self, templates):
        serializer = ValidationWorkflowInstanceRetrieveSerializer(context={"request": None})
        serializer.context["workflow_templates"] = templates
        return serializer

    def test_user_role_ids(self):
        user = self.create_user_with_profile(username="user", account=self.account, user_roles=[self.district])
        self.assertEqual(get_user_role_ids(user), {self.district.pk})

    def test_user_role_ids_without_profile(self):
        user = get_user_model().objects.create(username="no_profile")
        self.assertEqual(get_user_role_ids(user), set())

    def test_role_user_counts_of_the_workflow_roles_only(self):
        for username in ["a", "b"]:
            self.create_user_with_profile(username=username, account=self.account, user_roles=[self.district])
        self.create_user_with_profile(
            username="inactive", account=self.account, user_roles=[self.district], is_active=False
        )
        self.create_user_with_profile(username="c", account=self.account, user_roles=[self.unused])
        district_step = ValidationNodeTemplate.objects.create(name="District", workflow=self.workflow)
        district_step.roles_required.add(self.district)
        national_step = ValidationNodeTemplate.objects.create(name="National", workflow=self.workflow)
        national_step.roles_required.add(self.national)
        templates = list(
            ValidationNodeTemplate.objects.filter(workflow=self.workflow).prefetch_related("roles_required")
        )

        with self.assertNumQueries(1):
            counts = self.serializer_for(templates)._get_role_user_counts(obj=None)

        self.assertEqual(counts, {self.district.pk: 2, self.national.pk: 0})

    def test_no_query_when_no_step_requires_a_role(self):
        ValidationNodeTemplate.objects.create(name="Anybody", workflow=self.workflow)
        templates = list(
            ValidationNodeTemplate.objects.filter(workflow=self.workflow).prefetch_related("roles_required")
        )

        with self.assertNumQueries(0):
            self.assertEqual(self.serializer_for(templates)._get_role_user_counts(obj=None), {})
