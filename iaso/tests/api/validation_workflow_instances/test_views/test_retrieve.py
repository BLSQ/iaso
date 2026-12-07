import uuid

from django.contrib.auth.models import Group
from django.urls import reverse
from rest_framework import status

from iaso.engine.validation_workflow import ValidationWorkflowEngine
from iaso.models import (
    Account,
    Form,
    Instance,
    Profile,
    Project,
    UserRole,
    ValidationNodeTemplate,
    ValidationWorkflow,
)
from iaso.models.common import ValidationWorkflowArtefactStatus
from iaso.models.validation_workflow.validation_node import ValidationNodeStatus
from iaso.modules import MODULE_VALIDATION_WORKFLOW
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_PERMISSION, CORE_VALIDATION_WORKFLOW_PERMISSION
from iaso.test import APITestCase, SwaggerTestCaseMixin


class ValidationWorkflowInstanceAPIRetrieveTestCase(SwaggerTestCaseMixin, APITestCase):
    def setUp(self):
        self.account = Account.objects.create(name="account")
        self.other_account = Account.objects.create(name="account2")

        self.group = Group.objects.create(name=f"{self.account.id}_group")
        self.user_role = UserRole.objects.create(account=self.account, group=self.group)
        self.john_doe = self.create_user_with_profile(
            username="john.doe", account=self.account, first_name="John", last_name="Doe"
        )

        self.john_wick = self.create_user_with_profile(
            username="john.wick",
            account=self.account,
            permissions=[CORE_VALIDATION_WORKFLOW_PERMISSION, CORE_SUBMISSIONS_PERMISSION],
            user_roles=[self.user_role],
        )

        self.jane_doe = self.create_user_with_profile(
            username="jane.doe",
            account=self.other_account,
            permissions=[CORE_VALIDATION_WORKFLOW_PERMISSION, CORE_SUBMISSIONS_PERMISSION],
        )

        self.superuser = self.create_user_with_profile(
            username="superuser", account=self.account, is_staff=True, is_superuser=True
        )

        # setup the validation workflow
        self.form = Form.objects.create(name="Form")

        self.validation_workflow = ValidationWorkflow.objects.create(
            name="Validation workflow", account=self.account, description="Description"
        )
        self.validation_workflow.form_set.add(self.form)

        self.validation_workflow_2 = ValidationWorkflow.objects.create(
            name="Validation workflow 2", account=self.account, description="Another Workflow"
        )

        self.first_node = ValidationNodeTemplate.objects.create(name="First node", workflow=self.validation_workflow)
        self.first_node.roles_required.add(self.user_role)

        self.second_node = ValidationNodeTemplate.objects.create(name="Second node", workflow=self.validation_workflow)
        self.second_node.previous_node_templates.add(self.first_node)

        self.third_node = ValidationNodeTemplate.objects.create(
            name="Third node", workflow=self.validation_workflow, can_skip_previous_nodes=True
        )
        self.third_node.previous_node_templates.add(self.second_node)
        self.third_node.roles_required.add(self.user_role)

        self.wrong_node = ValidationNodeTemplate.objects.create(name="Wrong node", workflow=self.validation_workflow_2)
        self.wrong_node.roles_required.add(self.user_role)

        self.other_form = Form.objects.create(name="Form 2")

        self.other_project = Project.objects.create(account=self.other_account, app_id="1.2")
        self.other_project.forms.add(self.other_form)

        self.project = Project.objects.create(account=self.account, app_id="1.1")
        self.project.forms.add(self.form)

        self.instance = self.create_form_instance(
            form=self.form,
            project=self.project,
            uuid=str(uuid.uuid4()),
        )

        self.other_instance = self.create_form_instance(
            form=self.other_form,
            project=self.other_project,
            uuid=str(uuid.uuid4()),
        )
        self.add_validation_workflow_module(self.account, self.other_account)

    @staticmethod
    def add_validation_workflow_module(*accounts):
        for account in accounts:
            account_modules = account.modules or []
            if MODULE_VALIDATION_WORKFLOW not in account_modules:
                account_modules.append(MODULE_VALIDATION_WORKFLOW.codename)
                account.modules = account_modules
                account.save()

    def assertValidResponse(self, data):
        self.assertResponseCompliantToSwagger(data, "ValidationWorkflowInstanceRetrieve")

    def setup_start(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

    def setup_approve(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        i = 0
        while self.instance.get_next_pending_nodes(self.validation_workflow).count():
            ValidationWorkflowEngine.complete_node(
                self.instance.get_next_pending_nodes(self.validation_workflow).first(),
                self.john_wick,
                self.instance,
                approved=True,
                comment=f"LGTM {i}",
            )
            i += 1

    def setup_reject(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        i = 0
        while self.instance.get_next_pending_nodes(self.validation_workflow).count():
            ValidationWorkflowEngine.complete_node(
                self.instance.get_next_pending_nodes(self.validation_workflow).first(),
                self.john_wick,
                self.instance,
                approved=i != 1,
                comment=f"LGTM {i}" if i != 1 else "Nope",
            )
            i += 1

    def test_permissions(self):
        self.setup_start()
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))

        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(self.john_doe)
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.john_wick)
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(self.superuser)
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_num_queries(self):
        self.client.force_authenticate(self.john_wick)
        self.setup_approve()

        with self.assertNumQueries(12):
            res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))

        self.assertJSONResponse(res, status.HTTP_200_OK)

    def test_should_not_contain_instances_where_form_are_soft_deleted(self):
        self.setup_start()

        self.instance.form.delete()
        self.assertIsNotNone(self.instance.form.deleted_at)

        self.client.force_authenticate(self.john_wick)

        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_should_only_contain_instances_related_to_account(self):
        self.client.force_authenticate(self.jane_doe)
        self.setup_start()
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_data_pending(self):
        self.setup_start()

        for user in [self.john_wick, self.superuser]:
            with self.subTest(f"with user {user}"):
                self.client.force_authenticate(user)
                res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))

                res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
                self.assertValidResponse(res_data)

                self.assertEqual(res_data["workflow"], self.validation_workflow.slug)
                self.assertEqual(res_data["total_steps"], 3)
                self.assertEqual(res_data["validation_status"], ValidationWorkflowArtefactStatus.PENDING)

                self.assertEqual(len(res_data["submissions"]), 1)

                first_submission = res_data["submissions"][0]

                self.assertEqual(
                    first_submission["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING
                )
                self.assertIsNone(first_submission["next_created_at"])
                self.assertEqual(first_submission["created_by"], self.john_wick.username)

                self.assertEqual(len(first_submission["timeline"]), 3)

                timeline = first_submission["timeline"]

                # checking order, should be from leaves to root (graph wise)
                first_item = timeline[0]
                self.assertIsNotNone(first_item["id"])
                self.assertEqual(first_item["name"], "Third node")
                self.assertEqual(first_item["node_template_slug"], "third-node")
                self.assertIsNone(first_item["comment"])
                self.assertIsNotNone(first_item["updated_at"])
                self.assertIsNotNone(first_item["created_at"])
                self.assertIsNone(first_item["status"])
                self.assertIsNone(first_item["updated_by"])
                self.assertEqual(first_item["type"], "NEXT_BYPASS")
                self.assertEqual(first_item["order"], 3)
                self.assertTrue(first_item["user_can_do_actions"])

                second_item = timeline[1]
                self.assertIsNotNone(second_item["id"])
                self.assertEqual(second_item["name"], "Second node")
                self.assertEqual(second_item["node_template_slug"], "second-node")
                self.assertIsNone(first_item["comment"])
                self.assertIsNotNone(first_item["updated_at"])
                self.assertIsNotNone(first_item["created_at"])
                self.assertIsNone(first_item["status"])
                self.assertIsNone(first_item["updated_by"])
                self.assertEqual(first_item["type"], "NEXT_BYPASS")
                self.assertEqual(first_item["order"], 3)
                self.assertTrue(first_item["user_can_do_actions"])

                third_item = timeline[2]
                self.assertIsNotNone(third_item["id"])
                self.assertEqual(third_item["name"], "First node")
                self.assertEqual(third_item["node_template_slug"], "first-node")
                self.assertEqual(third_item["comment"], "")
                self.assertIsNotNone(third_item["updated_at"])
                self.assertIsNotNone(third_item["created_at"])
                self.assertEqual(third_item["status"], ValidationNodeStatus.UNKNOWN)
                self.assertIsNone(third_item["updated_by"], self.john_wick.username)
                self.assertEqual(third_item["type"], "TIMELINE")
                self.assertEqual(third_item["order"], 1)
                self.assertTrue(third_item["user_can_do_actions"])

    def test_required_roles_and_approver(self):
        # an inactive user holding the role is not counted
        self.create_user_with_profile(
            username="inactive", account=self.account, user_roles=[self.user_role], is_active=False
        )
        expected_required_roles = [{"id": self.user_role.pk, "name": "group", "user_count": 1}]
        self.client.force_authenticate(self.john_wick)

        with self.subTest("pending: steps not started have their roles but no approver"):
            self.setup_start()
            res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidResponse(res_data)

            third, second, first = res_data["submissions"][0]["timeline"]
            self.assertEqual(third["type"], "NEXT_BYPASS")
            self.assertEqual(third["required_roles"], expected_required_roles)
            self.assertIsNone(third["updated_by_id"])
            self.assertEqual(third["updated_by_roles"], [])
            self.assertEqual(second["required_roles"], [])
            self.assertEqual(first["type"], "TIMELINE")
            self.assertEqual(first["required_roles"], expected_required_roles)
            self.assertIsNone(first["updated_by_id"])
            self.assertEqual(first["updated_by_roles"], [])

        with self.subTest("approved: completed steps tell who approved them and with which role"):
            while self.instance.get_next_pending_nodes(self.validation_workflow).count():
                ValidationWorkflowEngine.complete_node(
                    self.instance.get_next_pending_nodes(self.validation_workflow).first(),
                    self.john_wick,
                    self.instance,
                    approved=True,
                )
            res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidResponse(res_data)

            third, second, first = res_data["submissions"][0]["timeline"]
            for item in [third, first]:
                self.assertEqual(item["required_roles"], expected_required_roles)
                self.assertEqual(item["updated_by_id"], self.john_wick.pk)
                self.assertEqual(item["updated_by_roles"], [{"id": self.user_role.pk, "name": "group"}])
            # no role required: the approver's roles are not listed
            self.assertEqual(second["required_roles"], [])
            self.assertEqual(second["updated_by_id"], self.john_wick.pk)
            self.assertEqual(second["updated_by_roles"], [])

    def approve_all(self):
        while self.instance.get_next_pending_nodes(self.validation_workflow).count():
            ValidationWorkflowEngine.complete_node(
                self.instance.get_next_pending_nodes(self.validation_workflow).first(),
                self.john_wick,
                self.instance,
                approved=True,
            )

    def get_first_step(self):
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidResponse(res_data)
        return res_data["submissions"][0]["timeline"][-1]

    def test_approver_roles_are_limited_to_the_step_roles(self):
        other_role = UserRole.objects.create(account=self.account, group=Group.objects.create(name="other"))
        self.john_wick.iaso_profile.user_roles.add(other_role)
        self.setup_start()
        self.approve_all()
        self.client.force_authenticate(self.superuser)

        first = self.get_first_step()

        self.assertEqual(first["updated_by_id"], self.john_wick.pk)
        self.assertEqual(first["updated_by_roles"], [{"id": self.user_role.pk, "name": "group"}])

    def test_approver_without_profile(self):
        self.setup_start()
        self.approve_all()
        Profile.objects.filter(user=self.john_wick).delete()
        self.client.force_authenticate(self.superuser)

        first = self.get_first_step()

        self.assertEqual(first["updated_by_id"], self.john_wick.pk)
        self.assertEqual(first["updated_by_roles"], [])

    def test_display_name(self):
        self.setup_start()
        self.form.label_keys = ["facility", "reference", "missing"]
        self.form.save()
        self.instance.json = {"facility": "CS Kimpese", "reference": "FAC-2026-0412"}
        self.instance.save()
        url = reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk})

        with self.subTest("values of the label keys"):
            self.client.force_authenticate(self.superuser)
            res_data = self.assertJSONResponse(self.client.get(url), status.HTTP_200_OK)
            self.assertValidResponse(res_data)
            self.assertEqual(res_data["display_name"], "CS Kimpese - FAC-2026-0412")

        with self.subTest("without the personal data the user cannot see"):
            self.form.non_pii_fields = ["reference"]
            self.form.save()
            self.client.force_authenticate(self.john_wick)
            res_data = self.assertJSONResponse(self.client.get(url), status.HTTP_200_OK)
            self.assertEqual(res_data["display_name"], "FAC-2026-0412")

        with self.subTest("no label keys"):
            self.form.label_keys = []
            self.form.save()
            res_data = self.assertJSONResponse(self.client.get(url), status.HTTP_200_OK)
            self.assertIsNone(res_data["display_name"])

    def test_node_in_wrong_workflow(self):
        self.setup_approve()
        nodes = Instance.objects.filter(pk=self.instance.pk).with_all_validation_nodes().first().all_validation_nodes
        node = nodes[1]
        node.node = self.wrong_node
        node.save()

        self.client.force_authenticate(self.john_wick)
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))

        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidResponse(res_data)

        self.assertEqual(res_data["workflow"], self.validation_workflow.slug)
        self.assertEqual(res_data["total_steps"], 3)
        self.assertEqual(res_data["validation_status"], ValidationWorkflowArtefactStatus.APPROVED)

        self.assertEqual(len(res_data["submissions"]), 1)

        first_submission = res_data["submissions"][0]

        self.assertEqual(first_submission["general_validation_status"], ValidationWorkflowArtefactStatus.APPROVED)
        self.assertIsNone(first_submission["next_created_at"])
        self.assertEqual(first_submission["created_by"], self.john_wick.username)

        self.assertEqual(len(first_submission["timeline"]), 3)

        timeline = first_submission["timeline"]

        # checking order, should be from leaves to root (graph wise)
        first_item = timeline[0]
        self.assertIsNotNone(first_item["id"])
        self.assertEqual(first_item["name"], "Wrong node")
        self.assertEqual(first_item["node_template_slug"], "wrong-node")
        self.assertEqual(first_item["comment"], "LGTM 1")
        self.assertIsNotNone(first_item["updated_at"])
        self.assertIsNotNone(first_item["created_at"])
        self.assertEqual(first_item["status"], ValidationNodeStatus.ACCEPTED)
        self.assertEqual(first_item["updated_by"], self.john_wick.username)
        self.assertEqual(first_item["type"], "TIMELINE")
        self.assertEqual(first_item["order"], 0)
        self.assertTrue(first_item["user_can_do_actions"])

        second_item = timeline[1]
        self.assertIsNotNone(second_item["id"])
        self.assertEqual(second_item["name"], "Third node")
        self.assertEqual(second_item["node_template_slug"], "third-node")
        self.assertEqual(second_item["comment"], "LGTM 2")
        self.assertIsNotNone(second_item["updated_at"])
        self.assertIsNotNone(second_item["created_at"])
        self.assertEqual(second_item["status"], ValidationNodeStatus.ACCEPTED)
        self.assertEqual(second_item["updated_by"], self.john_wick.username)
        self.assertEqual(second_item["type"], "TIMELINE")
        self.assertEqual(second_item["order"], 3)
        self.assertTrue(second_item["user_can_do_actions"])

        third_item = timeline[2]
        self.assertIsNotNone(third_item["id"])
        self.assertEqual(third_item["name"], "First node")
        self.assertEqual(third_item["node_template_slug"], "first-node")
        self.assertEqual(third_item["comment"], "LGTM 0")
        self.assertIsNotNone(third_item["updated_at"])
        self.assertIsNotNone(third_item["created_at"])
        self.assertEqual(third_item["status"], ValidationNodeStatus.ACCEPTED)
        self.assertEqual(third_item["updated_by"], self.john_wick.username)
        self.assertEqual(third_item["type"], "TIMELINE")
        self.assertEqual(third_item["order"], 1)
        self.assertTrue(third_item["user_can_do_actions"])

    def test_data_approved(self):
        self.setup_approve()

        for user in [self.john_wick, self.superuser]:
            with self.subTest(f"with user {user}"):
                self.client.force_authenticate(user)
                res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))

                res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
                self.assertValidResponse(res_data)

                self.assertEqual(res_data["workflow"], self.validation_workflow.slug)
                self.assertEqual(res_data["total_steps"], 3)
                self.assertEqual(res_data["validation_status"], ValidationWorkflowArtefactStatus.APPROVED)

                self.assertEqual(len(res_data["submissions"]), 1)

                first_submission = res_data["submissions"][0]

                self.assertEqual(
                    first_submission["general_validation_status"], ValidationWorkflowArtefactStatus.APPROVED
                )
                self.assertIsNone(first_submission["next_created_at"])
                self.assertEqual(first_submission["created_by"], self.john_wick.username)

                self.assertEqual(len(first_submission["timeline"]), 3)

                timeline = first_submission["timeline"]

                # checking order, should be from leaves to root (graph wise)
                first_item = timeline[0]
                self.assertIsNotNone(first_item["id"])
                self.assertEqual(first_item["name"], "Third node")
                self.assertEqual(first_item["node_template_slug"], "third-node")
                self.assertEqual(first_item["comment"], "LGTM 2")
                self.assertIsNotNone(first_item["updated_at"])
                self.assertIsNotNone(first_item["created_at"])
                self.assertEqual(first_item["status"], ValidationNodeStatus.ACCEPTED)
                self.assertEqual(first_item["updated_by"], self.john_wick.username)
                self.assertEqual(first_item["type"], "TIMELINE")
                self.assertEqual(first_item["order"], 3)
                self.assertTrue(first_item["user_can_do_actions"])

                second_item = timeline[1]
                self.assertIsNotNone(second_item["id"])
                self.assertEqual(second_item["name"], "Second node")
                self.assertEqual(second_item["node_template_slug"], "second-node")
                self.assertEqual(second_item["comment"], "LGTM 1")
                self.assertIsNotNone(second_item["updated_at"])
                self.assertIsNotNone(second_item["created_at"])
                self.assertEqual(second_item["status"], ValidationNodeStatus.ACCEPTED)
                self.assertEqual(second_item["updated_by"], self.john_wick.username)
                self.assertEqual(second_item["type"], "TIMELINE")
                self.assertEqual(second_item["order"], 2)
                self.assertTrue(second_item["user_can_do_actions"])

                third_item = timeline[2]
                self.assertIsNotNone(third_item["id"])
                self.assertEqual(third_item["name"], "First node")
                self.assertEqual(third_item["node_template_slug"], "first-node")
                self.assertEqual(third_item["comment"], "LGTM 0")
                self.assertIsNotNone(third_item["updated_at"])
                self.assertIsNotNone(third_item["created_at"])
                self.assertEqual(third_item["status"], ValidationNodeStatus.ACCEPTED)
                self.assertEqual(third_item["updated_by"], self.john_wick.username)
                self.assertEqual(third_item["type"], "TIMELINE")
                self.assertEqual(third_item["order"], 1)
                self.assertTrue(third_item["user_can_do_actions"])

    def test_data_reject(self):
        self.setup_reject()

        for user in [self.john_wick, self.superuser]:
            with self.subTest(f"with user {user}"):
                self.client.force_authenticate(user)

                res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
                res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
                self.assertValidResponse(res_data)

                self.assertEqual(res_data["workflow"], self.validation_workflow.slug)
                self.assertEqual(res_data["total_steps"], 3)
                self.assertEqual(res_data["validation_status"], ValidationWorkflowArtefactStatus.REJECTED)

                self.assertEqual(len(res_data["submissions"]), 1)

                first_submission = res_data["submissions"][0]

                self.assertEqual(
                    first_submission["general_validation_status"], ValidationWorkflowArtefactStatus.REJECTED
                )
                self.assertIsNone(first_submission["next_created_at"])
                self.assertEqual(first_submission["created_by"], self.john_wick.username)

                self.assertEqual(len(first_submission["timeline"]), 2)

                timeline = first_submission["timeline"]

                # checking order, should be from leaves to root (graph wise)
                first_item = timeline[0]
                self.assertIsNotNone(first_item["id"])
                self.assertEqual(first_item["name"], "Second node")
                self.assertEqual(first_item["node_template_slug"], "second-node")
                self.assertEqual(first_item["comment"], "Nope")
                self.assertIsNotNone(first_item["updated_at"])
                self.assertIsNotNone(first_item["created_at"])
                self.assertEqual(first_item["status"], ValidationNodeStatus.REJECTED)
                self.assertEqual(first_item["updated_by"], self.john_wick.username)
                self.assertEqual(first_item["type"], "TIMELINE")
                self.assertEqual(first_item["order"], 2)
                self.assertTrue(first_item["user_can_do_actions"])

                second_item = timeline[1]
                self.assertIsNotNone(second_item["id"])
                self.assertEqual(second_item["name"], "First node")
                self.assertEqual(second_item["node_template_slug"], "first-node")
                self.assertEqual(second_item["comment"], "LGTM 0")
                self.assertIsNotNone(second_item["updated_at"])
                self.assertIsNotNone(second_item["created_at"])
                self.assertEqual(second_item["status"], ValidationNodeStatus.ACCEPTED)
                self.assertEqual(second_item["updated_by"], self.john_wick.username)
                self.assertEqual(second_item["type"], "TIMELINE")
                self.assertEqual(second_item["order"], 1)
                self.assertTrue(second_item["user_can_do_actions"])


class ValidationWorkflowInstanceAPIRetrieveTestCaseResubmissionWithNextByPass(SwaggerTestCaseMixin, APITestCase):
    """
    This test purpose is to check that the next_bypass field is correctly populated in case of resubmission
    """

    def setUp(self):
        self.account = Account.objects.create(name="account")

        self.group = Group.objects.create(name="group")
        self.user_role = UserRole.objects.create(account=self.account, group=self.group)
        self.john_doe = self.create_user_with_profile(
            username="john.doe", account=self.account, first_name="John", last_name="Doe"
        )

        self.john_wick = self.create_user_with_profile(
            username="john.wick",
            account=self.account,
            permissions=[CORE_VALIDATION_WORKFLOW_PERMISSION, CORE_SUBMISSIONS_PERMISSION],
            user_roles=[self.user_role],
        )

        self.superuser = self.create_user_with_profile(
            username="superuser", account=self.account, is_staff=True, is_superuser=True
        )

        # setup the validation workflow
        self.form = Form.objects.create(name="Form")

        self.validation_workflow = ValidationWorkflow.objects.create(
            name="Validation workflow", account=self.account, description="Description"
        )
        self.validation_workflow.form_set.add(self.form)

        self.first_node = ValidationNodeTemplate.objects.create(name="First node", workflow=self.validation_workflow)
        self.first_node.roles_required.add(self.user_role)

        self.second_node = ValidationNodeTemplate.objects.create(name="Second node", workflow=self.validation_workflow)
        self.second_node.previous_node_templates.add(self.first_node)

        self.third_node = ValidationNodeTemplate.objects.create(
            name="Third node", workflow=self.validation_workflow, can_skip_previous_nodes=True
        )
        self.third_node.previous_node_templates.add(self.second_node)
        self.third_node.roles_required.add(self.user_role)

        self.fourth_node = ValidationNodeTemplate.objects.create(
            name="Fourth node", workflow=self.validation_workflow, can_skip_previous_nodes=True
        )
        self.fourth_node.previous_node_templates.add(self.third_node)
        self.fourth_node.roles_required.add(self.user_role)

        self.project = Project.objects.create(account=self.account, app_id="1.1")
        self.project.forms.add(self.form)

        self.instance = self.create_form_instance(
            form=self.form,
            project=self.project,
            uuid=str(uuid.uuid4()),
        )
        self.add_validation_workflow_module(self.account)

    @staticmethod
    def add_validation_workflow_module(*accounts):
        for account in accounts:
            account_modules = account.modules or []
            if MODULE_VALIDATION_WORKFLOW not in account_modules:
                account_modules.append(MODULE_VALIDATION_WORKFLOW.codename)
                account.modules = account_modules
                account.save()

    def assertValidResponse(self, data):
        self.assertResponseCompliantToSwagger(data, "ValidationWorkflowInstanceRetrieve")

    def test_next_bypass_data_after_resubmit_after_reject_on_first_node(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        # reject
        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes(self.validation_workflow).first(),
            self.john_wick,
            self.instance,
            approved=False,
            comment="Nope",
        )

        # resubmit
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        self.client.force_authenticate(self.john_wick)
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))

        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidResponse(res_data)

        self.assertEqual(res_data["workflow"], self.validation_workflow.slug)
        self.assertEqual(res_data["total_steps"], 4)
        self.assertEqual(res_data["validation_status"], ValidationWorkflowArtefactStatus.PENDING)

        self.assertEqual(len(res_data["submissions"]), 2)

        first_submission = res_data["submissions"][0]

        self.assertEqual(first_submission["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING)
        self.assertIsNone(first_submission["next_created_at"])
        self.assertEqual(first_submission["created_by"], self.john_wick.username)

        self.assertEqual(len(first_submission["timeline"]), 4)

        timeline = first_submission["timeline"]

        # checking order, should be from leaves to root (graph wise)
        first_item = timeline[0]
        self.assertIsNotNone(first_item["id"])
        self.assertEqual(first_item["name"], "Fourth node")
        self.assertEqual(first_item["node_template_slug"], "fourth-node")
        self.assertIsNone(first_item["comment"])
        self.assertIsNotNone(first_item["updated_at"])
        self.assertIsNotNone(first_item["created_at"])
        self.assertIsNone(first_item["status"])
        self.assertIsNone(first_item["updated_by"])
        self.assertEqual(first_item["type"], "NEXT_BYPASS")
        self.assertEqual(first_item["order"], 4)
        self.assertTrue(first_item["user_can_do_actions"])

        second_item = timeline[1]
        self.assertIsNotNone(second_item["id"])
        self.assertEqual(second_item["name"], "Third node")
        self.assertEqual(second_item["node_template_slug"], "third-node")
        self.assertIsNone(second_item["comment"])
        self.assertIsNotNone(second_item["updated_at"])
        self.assertIsNotNone(second_item["created_at"])
        self.assertIsNone(second_item["status"])
        self.assertIsNone(second_item["updated_by"])
        self.assertEqual(second_item["type"], "NEXT_BYPASS")
        self.assertEqual(second_item["order"], 3)
        self.assertTrue(second_item["user_can_do_actions"])

        third_item = timeline[2]
        self.assertIsNotNone(third_item["id"])
        self.assertEqual(third_item["name"], "Second node")
        self.assertEqual(third_item["node_template_slug"], "second-node")
        self.assertIsNone(third_item["comment"])
        self.assertIsNotNone(third_item["updated_at"])
        self.assertIsNotNone(third_item["created_at"])
        self.assertIsNone(third_item["status"])
        self.assertIsNone(third_item["updated_by"])
        self.assertEqual(third_item["type"], "NEXT_STEP")
        self.assertEqual(third_item["order"], 2)
        self.assertTrue(third_item["user_can_do_actions"])

        fourth_item = timeline[3]
        self.assertIsNotNone(fourth_item["id"])
        self.assertEqual(fourth_item["name"], "First node")
        self.assertEqual(fourth_item["node_template_slug"], "first-node")
        self.assertEqual(fourth_item["comment"], "")
        self.assertIsNotNone(fourth_item["updated_at"])
        self.assertIsNotNone(fourth_item["created_at"])
        self.assertEqual(fourth_item["status"], ValidationNodeStatus.UNKNOWN)
        self.assertIsNone(fourth_item["updated_by"])
        self.assertEqual(fourth_item["type"], "TIMELINE")
        self.assertEqual(fourth_item["order"], 1)
        self.assertTrue(fourth_item["user_can_do_actions"])

        second_submission = res_data["submissions"][1]

        self.assertEqual(second_submission["general_validation_status"], ValidationWorkflowArtefactStatus.REJECTED)
        self.assertIsNotNone(second_submission["next_created_at"])
        self.assertEqual(second_submission["created_by"], self.john_wick.username)

        self.assertEqual(len(second_submission["timeline"]), 1)

        timeline = second_submission["timeline"]

        # checking order, should be from leaves to root (graph wise)
        first_item = timeline[0]
        self.assertIsNotNone(first_item["id"])
        self.assertEqual(first_item["name"], "First node")
        self.assertEqual(first_item["node_template_slug"], "first-node")
        self.assertEqual(first_item["comment"], "Nope")
        self.assertIsNotNone(first_item["updated_at"])
        self.assertIsNotNone(first_item["created_at"])
        self.assertEqual(first_item["status"], ValidationNodeStatus.REJECTED)
        self.assertEqual(first_item["updated_by"], self.john_wick.username)
        self.assertEqual(first_item["type"], "TIMELINE")
        self.assertEqual(first_item["order"], 1)
        self.assertTrue(first_item["user_can_do_actions"])

    def test_next_bypass_data_after_resubmit_after_bypass_reject_on_third_node(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        # reject
        ValidationWorkflowEngine.complete_node_by_passing(
            self.third_node,
            self.john_wick,
            self.instance,
            approved=False,
            comment="Nope",
            workflow=self.validation_workflow,
        )

        # resubmit
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        self.client.force_authenticate(self.john_wick)
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))

        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidResponse(res_data)

        self.assertEqual(res_data["workflow"], self.validation_workflow.slug)
        self.assertEqual(res_data["total_steps"], 4)
        self.assertEqual(res_data["validation_status"], ValidationWorkflowArtefactStatus.PENDING)

        self.assertEqual(len(res_data["submissions"]), 2)

        first_submission = res_data["submissions"][0]

        self.assertEqual(first_submission["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING)
        self.assertIsNone(first_submission["next_created_at"])
        self.assertEqual(first_submission["created_by"], self.john_wick.username)

        self.assertEqual(len(first_submission["timeline"]), 4)

        timeline = first_submission["timeline"]

        # checking order, should be from leaves to root (graph wise)
        first_item = timeline[0]
        self.assertIsNotNone(first_item["id"])
        self.assertEqual(first_item["name"], "Fourth node")
        self.assertEqual(first_item["node_template_slug"], "fourth-node")
        self.assertIsNone(first_item["comment"])
        self.assertIsNotNone(first_item["updated_at"])
        self.assertIsNotNone(first_item["created_at"])
        self.assertIsNone(first_item["status"])
        self.assertIsNone(first_item["updated_by"])
        self.assertEqual(first_item["type"], "NEXT_BYPASS")
        self.assertEqual(first_item["order"], 4)
        self.assertTrue(first_item["user_can_do_actions"])

        second_item = timeline[1]
        self.assertIsNotNone(second_item["id"])
        self.assertEqual(second_item["name"], "Third node")
        self.assertEqual(second_item["node_template_slug"], "third-node")
        self.assertIsNone(second_item["comment"])
        self.assertIsNotNone(second_item["updated_at"])
        self.assertIsNotNone(second_item["created_at"])
        self.assertIsNone(second_item["status"])
        self.assertIsNone(second_item["updated_by"])
        self.assertEqual(second_item["type"], "NEXT_BYPASS")
        self.assertEqual(second_item["order"], 3)
        self.assertTrue(second_item["user_can_do_actions"])

        third_item = timeline[2]
        self.assertIsNotNone(third_item["id"])
        self.assertEqual(third_item["name"], "Second node")
        self.assertEqual(third_item["node_template_slug"], "second-node")
        self.assertIsNone(third_item["comment"])
        self.assertIsNotNone(third_item["updated_at"])
        self.assertIsNotNone(third_item["created_at"])
        self.assertIsNone(third_item["status"])
        self.assertIsNone(third_item["updated_by"])
        self.assertEqual(third_item["type"], "NEXT_STEP")
        self.assertEqual(third_item["order"], 2)
        self.assertTrue(third_item["user_can_do_actions"])

        fourth_item = timeline[3]
        self.assertIsNotNone(fourth_item["id"])
        self.assertEqual(fourth_item["name"], "First node")
        self.assertEqual(fourth_item["node_template_slug"], "first-node")
        self.assertEqual(fourth_item["comment"], "")
        self.assertIsNotNone(fourth_item["updated_at"])
        self.assertIsNotNone(fourth_item["created_at"])
        self.assertEqual(fourth_item["status"], ValidationNodeStatus.UNKNOWN)
        self.assertIsNone(fourth_item["updated_by"])
        self.assertEqual(fourth_item["type"], "TIMELINE")
        self.assertEqual(fourth_item["order"], 1)
        self.assertTrue(fourth_item["user_can_do_actions"])

        second_submission = res_data["submissions"][1]

        self.assertEqual(second_submission["general_validation_status"], ValidationWorkflowArtefactStatus.REJECTED)
        self.assertIsNotNone(second_submission["next_created_at"])
        self.assertEqual(second_submission["created_by"], self.john_wick.username)

        self.assertEqual(len(second_submission["timeline"]), 3)

        timeline = second_submission["timeline"]

        # checking order, should be from leaves to root (graph wise)
        first_item = timeline[0]
        self.assertIsNotNone(first_item["id"])
        self.assertEqual(first_item["name"], "Third node")
        self.assertEqual(first_item["node_template_slug"], "third-node")
        self.assertEqual(first_item["comment"], "Nope")
        self.assertIsNotNone(first_item["updated_at"])
        self.assertIsNotNone(first_item["created_at"])
        self.assertEqual(first_item["status"], ValidationNodeStatus.REJECTED)
        self.assertEqual(first_item["updated_by"], self.john_wick.username)
        self.assertEqual(first_item["type"], "TIMELINE")
        self.assertEqual(first_item["order"], 3)
        self.assertTrue(first_item["user_can_do_actions"])

        second_item = timeline[1]
        self.assertIsNotNone(second_item["id"])
        self.assertEqual(second_item["name"], "Second node")
        self.assertEqual(second_item["node_template_slug"], "second-node")
        self.assertEqual(second_item["comment"], "")
        self.assertIsNotNone(second_item["updated_at"])
        self.assertIsNotNone(second_item["created_at"])
        self.assertEqual(second_item["status"], ValidationNodeStatus.SKIPPED)
        self.assertEqual(second_item["updated_by"], self.john_wick.username)
        self.assertEqual(second_item["type"], "TIMELINE")
        self.assertEqual(second_item["order"], 2)
        self.assertTrue(second_item["user_can_do_actions"])

        third_item = timeline[2]
        self.assertIsNotNone(third_item["id"])
        self.assertEqual(third_item["name"], "First node")
        self.assertEqual(third_item["node_template_slug"], "first-node")
        self.assertEqual(third_item["comment"], "")
        self.assertIsNotNone(third_item["updated_at"])
        self.assertIsNotNone(third_item["created_at"])
        self.assertEqual(third_item["status"], ValidationNodeStatus.SKIPPED)
        self.assertEqual(third_item["updated_by"], self.john_wick.username)
        self.assertEqual(third_item["type"], "TIMELINE")
        self.assertEqual(third_item["order"], 1)
        self.assertTrue(third_item["user_can_do_actions"])

    def test_num_queries(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        # reject
        ValidationWorkflowEngine.complete_node_by_passing(
            self.third_node,
            self.john_wick,
            self.instance,
            approved=False,
            comment="Nope",
            workflow=self.validation_workflow,
        )

        # resubmit
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        self.client.force_authenticate(self.john_wick)
        with self.assertNumQueries(12):
            res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        self.assertJSONResponse(res, status.HTTP_200_OK)

    def test_retrieve_on_instance_without_validation_workflow(self):
        self.client.force_authenticate(self.john_wick)

        instance = self.instance = self.create_form_instance(
            form=Form.objects.create(name="Form2"),
            project=self.project,
            uuid=str(uuid.uuid4()),
        )
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": instance.pk}))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertEqual(res_data, {"display_name": None, "total_steps": 0, "validation_status": "", "submissions": []})

    def test_should_not_see_result_if_validation_workflow_is_soft_deleted(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_wick, self.instance)

        self.client.force_authenticate(self.john_wick)
        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        self.assertJSONResponse(res, status.HTTP_200_OK)

        self.validation_workflow.delete()
        self.validation_workflow.refresh_from_db()
        self.assertIsNotNone(self.validation_workflow.deleted_at)

        res = self.client.get(reverse("validation_workflow_instances-detail", kwargs={"pk": self.instance.pk}))
        res_data = self.assertJSONResponse(res, status.HTTP_404_NOT_FOUND)
