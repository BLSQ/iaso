from rest_framework import status

from hat.audit.models import Modification
from iaso import models as m
from iaso.engine.validation_workflow import ValidationWorkflowEngine
from iaso.tests.api.instances.v2.fixtures import URL, InstancesV2TestCase, requires_odk_cli


@requires_odk_cli
class InstancesV2PatchWorkflowTestCase(InstancesV2TestCase):
    """An instance of a form with a validation workflow of two steps, patched while it's being validated."""

    def setUp(self):
        super().setUp()
        self.workflow = m.ValidationWorkflow.objects.create(name="Household checks", account=self.account)
        self.district_check = m.ValidationNodeTemplate.objects.create(name="District", workflow=self.workflow)
        self.national_check = m.ValidationNodeTemplate.objects.create(name="National", workflow=self.workflow)
        self.district_check.next_node_templates.add(self.national_check)
        self.form.validation_workflow = self.workflow
        self.form.save()
        self.instance = self.create()

    def patch(self, body, query=""):
        response = self.client.patch(f"{URL}{self.instance.id}/{query}", body, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.instance.refresh_from_db()

    def validate(self, approved):
        """The first step's answer."""
        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().get(), self.user, artifact=self.instance, approved=approved
        )

    def assertWorkflow(self, expected_status, expected_steps):
        self.instance.refresh_from_db()
        steps = list(self.instance.validationnode_set.order_by("id").values_list("node__name", "status"))
        self.assertEqual((self.instance.general_validation_status, steps), (expected_status, expected_steps))

    def test_a_rejected_instance_is_to_validate_again(self):
        self.validate(approved=False)
        rejected = [("District", "SUBMISSION"), ("District", "REJECTED")]
        self.assertWorkflow("REJECTED", rejected)

        self.patch({"content": {"population": 5}})

        self.assertWorkflow("PENDING", [*rejected, ("District", "NEW_VERSION"), ("District", "UNKNOWN")])
        self.assertEqual(self.instance.validationnode_set.latest("id").created_by, self.user)
        self.assertEqual(self.instance.json["population"], "5")
        modification = Modification.objects.filter(object_id=str(self.instance.id)).latest("id")
        self.assertEqual(modification.past_value[0]["fields"]["general_validation_status"], "REJECTED")
        self.assertEqual(modification.new_value[0]["fields"]["general_validation_status"], "PENDING")

    def test_a_pending_instance_starts_from_the_first_step(self):
        self.validate(approved=True)
        approved_once = [("District", "SUBMISSION"), ("District", "ACCEPTED")]
        self.assertWorkflow("PENDING", [*approved_once, ("National", "UNKNOWN")])

        self.patch({"content": {"population": 5}})

        self.assertWorkflow("PENDING", [*approved_once, ("District", "NEW_VERSION"), ("District", "UNKNOWN")])

    def test_not_for_the_same_answers(self):
        self.validate(approved=False)

        self.patch({"content": {"population": 3}})
        # with another period: this alone is saved
        self.patch({"content": {"population": 3}, "period": "202612"})

        self.assertWorkflow("REJECTED", [("District", "SUBMISSION"), ("District", "REJECTED")])
        self.assertEqual(self.instance.period, "202612")

    def test_not_for_the_org_unit_or_the_period_alone_nor_a_dry_run(self):
        self.validate(approved=False)
        rejected = [("District", "SUBMISSION"), ("District", "REJECTED")]

        self.patch({"org_unit_id": self.brussels.id})
        self.patch({"period": "202612"})
        self.patch({"content": {"population": 5}}, query="?dry_run=true")

        self.assertWorkflow("REJECTED", rejected)
