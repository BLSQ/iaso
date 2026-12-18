import uuid

from django.contrib.auth.models import Group
from django.urls import reverse
from rest_framework import status

from iaso.engine.validation_workflow import ValidationWorkflowEngine
from iaso.models import (
    Account,
    DataSource,
    Form,
    Project,
    SourceVersion,
    UserRole,
    ValidationNodeTemplate,
    ValidationWorkflow,
)
from iaso.models.common import ValidationWorkflowArtefactStatus
from iaso.modules import MODULE_VALIDATION_WORKFLOW
from iaso.permissions.core_permissions import CORE_SUBMISSIONS_PERMISSION, CORE_VALIDATION_WORKFLOW_PERMISSION
from iaso.test import APITestCase, SwaggerTestCaseMixin


class ValidationWorkflowInstanceAPIListTestCase(SwaggerTestCaseMixin, APITestCase):
    def setUp(self):
        # setup users and user roles
        self.account = Account.objects.create(name="account")

        self.group = Group.objects.create(name="group")
        self.user_role = UserRole.objects.create(account=self.account, group=self.group)
        self.john_doe = self.create_user_with_profile(
            username="john.doe", account=self.account, first_name="John", last_name="Doe"
        )

        self.john_wick_no_user_roles = self.create_user_with_profile(
            username="john.wick.no.user.roles",
            account=self.account,
            permissions=[CORE_VALIDATION_WORKFLOW_PERMISSION, CORE_SUBMISSIONS_PERMISSION],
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

        # setup two VF
        # VF 1
        # Node 1 => no perm
        # Node 2 => perm
        # Node 3 => skip
        # Node 4 => skip with perm
        self.form = Form.objects.create(name="Form")

        self.validation_workflow = ValidationWorkflow.objects.create(
            name="Validation workflow", account=self.account, description="Description"
        )
        self.validation_workflow.form_set.add(self.form)

        self.first_vf_first_node = ValidationNodeTemplate.objects.create(
            name="First node", workflow=self.validation_workflow
        )
        self.first_vf_second_node = ValidationNodeTemplate.objects.create(
            name="Second node", workflow=self.validation_workflow
        )
        self.first_vf_second_node.roles_required.add(self.user_role)
        self.first_vf_second_node.previous_node_templates.add(self.first_vf_first_node)

        self.first_vf_third_node = ValidationNodeTemplate.objects.create(
            name="Third node", workflow=self.validation_workflow, can_skip_previous_nodes=True
        )
        self.first_vf_third_node.previous_node_templates.add(self.first_vf_second_node)

        self.first_vf_fourth_node = ValidationNodeTemplate.objects.create(
            name="Fourth node", workflow=self.validation_workflow, can_skip_previous_nodes=True
        )
        self.first_vf_fourth_node.roles_required.add(self.user_role)

        self.first_vf_fourth_node.previous_node_templates.add(self.first_vf_third_node)

        # VF 2
        # Node 1 => no perm
        # Node 2 => perm
        # Node 3 => skip with perm
        self.other_form = Form.objects.create(name="Form2")

        self.other_validation_workflow = ValidationWorkflow.objects.create(
            name="Other Validation workflow", account=self.account, description="Description2"
        )
        self.other_validation_workflow.form_set.add(self.other_form)

        self.second_vf_first_node = ValidationNodeTemplate.objects.create(
            name="First node", workflow=self.other_validation_workflow
        )
        self.second_vf_second_node = ValidationNodeTemplate.objects.create(
            name="Second node", workflow=self.other_validation_workflow
        )
        self.second_vf_second_node.roles_required.add(self.user_role)
        self.second_vf_second_node.previous_node_templates.add(self.second_vf_first_node)

        self.second_vf_third_node = ValidationNodeTemplate.objects.create(
            name="Third node", workflow=self.other_validation_workflow, can_skip_previous_nodes=True
        )
        self.second_vf_third_node.previous_node_templates.add(self.second_vf_second_node)
        self.second_vf_third_node.roles_required.add(self.user_role)

        # setup two instances
        self.other_project = Project.objects.create(account=self.account, app_id="1.2")
        self.other_project.forms.add(self.other_form)

        self.project = Project.objects.create(account=self.account, app_id="1.1")
        self.project.forms.add(self.form)

        data_source = DataSource.objects.create(name="Data Source", organization=self.account.organization)
        source_version = SourceVersion.objects.create(data_source=data_source, number=1)
        self.org_unit_type = self.create_org_unit_type(name="OrgUnit Type", projects=[self.project], category="COUNTRY")
        self.org_unit_root = self.create_valid_org_unit(name="Root", type=self.org_unit_type, version=source_version)
        self.org_unit_parent_1 = self.create_valid_org_unit(
            name="Parent", type=self.org_unit_type, version=source_version
        )
        self.org_unit_parent_1.parent = self.org_unit_root
        self.org_unit_parent_1.save()
        self.org_unit_parent_2 = self.create_valid_org_unit(
            name="Parent 2", type=self.org_unit_type, version=source_version
        )
        self.org_unit_parent_2.parent = self.org_unit_root
        self.org_unit_parent_2.save()
        self.org_unit_1 = self.create_valid_org_unit(name="OU1", type=self.org_unit_type, version=source_version)
        self.org_unit_1.parent = self.org_unit_parent_1
        self.org_unit_1.save()
        self.org_unit_2 = self.create_valid_org_unit(name="OU2", type=self.org_unit_type, version=source_version)
        self.org_unit_2.parent = self.org_unit_parent_2
        self.org_unit_2.save()
        self.org_unit_3 = self.create_valid_org_unit(name="OU3", type=self.org_unit_type, version=source_version)
        self.org_unit_3.parent = self.org_unit_parent_1
        self.org_unit_3.save()

        self.instance = self.create_form_instance(
            form=self.form,
            project=self.project,
            org_unit=self.org_unit_1,
            uuid=str(uuid.uuid4()),
        )

        self.other_instance = self.create_form_instance(
            form=self.other_form,
            project=self.other_project,
            org_unit=self.org_unit_3,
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

    def assertValidVFInstanceListData(self, data, expected_length):
        self.assertValidListData(list_data=data, expected_length=expected_length, paginated=True, results_key="results")
        self.assertResponseCompliantToSwagger(data, "PaginatedValidationWorkflowInstanceListList")
        for item in data.get("results", []):
            self.assertValidVFInstanceListItemData(item)

    def assertValidVFInstanceListItemData(self, data):
        self.assertResponseCompliantToSwagger(data, "ValidationWorkflowInstanceList")

    def test_permissions(self):
        res = self.client.get(reverse("validation_workflow_instances-list"))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(self.john_doe)
        res = self.client.get(reverse("validation_workflow_instances-list"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.superuser)

        res = self.client.get(reverse("validation_workflow_instances-list"))
        self.assertJSONResponse(res, status.HTTP_200_OK)

        self.client.force_authenticate(self.john_wick)

        res = self.client.get(reverse("validation_workflow_instances-list"))
        self.assertJSONResponse(res, status.HTTP_200_OK)

    def test_list_instances_did_not_start_process(self):
        self.client.force_authenticate(self.john_wick)

        res = self.client.get(reverse("validation_workflow_instances-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidListData(list_data=res_data, expected_length=0, paginated=True, results_key="results")

    def test_list_after_start(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        # user should see both instances by default as he can approve / complete

        for user in [self.john_wick, self.superuser, self.john_wick_no_user_roles]:
            with self.subTest(user):
                self.client.force_authenticate(user)
                res = self.client.get(reverse("validation_workflow_instances-list"))
                res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
                self.assertValidVFInstanceListData(res_data, 2)

                first_result = res_data["results"][0]
                second_result = res_data["results"][1]

                self.assertEqual(first_result["id"], self.other_instance.id)
                self.assertEqual(second_result["id"], self.instance.id)

                self.assertEqual(
                    first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label
                )
                self.assertEqual(
                    second_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label
                )

                self.assertFalse(first_result["user_has_been_involved"])
                self.assertFalse(second_result["user_has_been_involved"])

                self.assertTrue(first_result["requires_user_action"])
                self.assertTrue(second_result["requires_user_action"])

    def test_list_with_previous_actions(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "LGTM"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.other_instance, True, "LGTM"
        )

        with self.subTest(self.superuser):
            self.client.force_authenticate(self.superuser)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            first_result = res_data["results"][0]
            second_result = res_data["results"][1]

            self.assertEqual(first_result["id"], self.other_instance.id)
            self.assertEqual(second_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)
            self.assertEqual(second_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertFalse(first_result["user_has_been_involved"])
            self.assertFalse(second_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])
            self.assertTrue(second_result["requires_user_action"])

        with self.subTest(self.john_wick):
            self.client.force_authenticate(self.john_wick)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            first_result = res_data["results"][0]
            second_result = res_data["results"][1]

            self.assertEqual(first_result["id"], self.other_instance.id)
            self.assertEqual(second_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)
            self.assertEqual(second_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertTrue(first_result["user_has_been_involved"])
            self.assertTrue(second_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])
            self.assertTrue(second_result["requires_user_action"])

        with self.subTest(self.john_wick_no_user_roles):
            self.client.force_authenticate(self.john_wick_no_user_roles)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)

            # => for second VF : user has not been involved in any way and he does not have the perm to do next one (bypass or node 2)
            # => for first VF : user has not been involved in any way but he can take action in node 3

            first_result = res_data["results"][0]

            self.assertEqual(first_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertFalse(first_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])

    def test_list_with_resubmits(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, False, "Nope"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.other_instance, False, "Nope"
        )

        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "LGTM"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.other_instance, True, "LGTM"
        )

        with self.subTest(self.superuser):
            self.client.force_authenticate(self.superuser)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            first_result = res_data["results"][0]
            second_result = res_data["results"][1]

            self.assertEqual(first_result["id"], self.other_instance.id)
            self.assertEqual(second_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)
            self.assertEqual(second_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertFalse(first_result["user_has_been_involved"])
            self.assertFalse(second_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])
            self.assertTrue(second_result["requires_user_action"])

        with self.subTest(self.john_wick):
            self.client.force_authenticate(self.john_wick)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            first_result = res_data["results"][0]
            second_result = res_data["results"][1]

            self.assertEqual(first_result["id"], self.other_instance.id)
            self.assertEqual(second_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)
            self.assertEqual(second_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertTrue(first_result["user_has_been_involved"])
            self.assertTrue(second_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])
            self.assertTrue(second_result["requires_user_action"])

        with self.subTest(self.john_wick_no_user_roles):
            self.client.force_authenticate(self.john_wick_no_user_roles)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)

            # => for second VF : user has not been involved in any way and he does not have the perm to do next one (bypass or node 2)
            # => for first VF :user has not been involved in any way but he can take action in node 3

            first_result = res_data["results"][0]

            self.assertEqual(first_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertFalse(first_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])

    def test_list_with_resubmits_after_bypass(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node_by_passing(
            self.first_vf_third_node, self.john_wick, self.instance, self.validation_workflow, False, "Nope"
        )
        ValidationWorkflowEngine.complete_node_by_passing(
            self.second_vf_third_node,
            self.john_wick,
            self.other_instance,
            self.other_validation_workflow,
            False,
            "Nope",
        )

        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "LGTM"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.other_instance, True, "LGTM"
        )

        with self.subTest(self.superuser):
            self.client.force_authenticate(self.superuser)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            first_result = res_data["results"][0]
            second_result = res_data["results"][1]

            self.assertEqual(first_result["id"], self.other_instance.id)
            self.assertEqual(second_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)
            self.assertEqual(second_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertFalse(first_result["user_has_been_involved"])
            self.assertFalse(second_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])
            self.assertTrue(second_result["requires_user_action"])

        with self.subTest(self.john_wick):
            self.client.force_authenticate(self.john_wick)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            first_result = res_data["results"][0]
            second_result = res_data["results"][1]

            self.assertEqual(first_result["id"], self.other_instance.id)
            self.assertEqual(second_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)
            self.assertEqual(second_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertTrue(first_result["user_has_been_involved"])
            self.assertTrue(second_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])
            self.assertTrue(second_result["requires_user_action"])

        with self.subTest(self.john_wick_no_user_roles):
            self.client.force_authenticate(self.john_wick_no_user_roles)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)

            # => for second VF: user has not been involved in any way and he does not have the perm to do next one (bypass or node 2)
            # => for first VF: user has not been involved in any way but he can take action in node 3

            first_result = res_data["results"][0]

            self.assertEqual(first_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertFalse(first_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])

    def test_filters(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node_by_passing(
            self.first_vf_third_node, self.john_wick, self.instance, self.validation_workflow, False, "Nope"
        )
        ValidationWorkflowEngine.complete_node_by_passing(
            self.second_vf_third_node,
            self.john_wick,
            self.other_instance,
            self.other_validation_workflow,
            False,
            "Nope",
        )

        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, False, "Nope"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(),
            self.john_wick_no_user_roles,
            self.other_instance,
            True,
            "LGTM",
        )

        with self.subTest("form filters"):
            self.client.force_authenticate(self.john_wick)

            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(
                reverse("validation_workflow_instances-list"), data={"forms": [self.form.pk, self.other_form.pk]}
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"forms": [self.form.pk]})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertEqual(res_data["results"][0]["id"], self.instance.id)

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"forms": [self.other_form.pk]})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertEqual(res_data["results"][0]["id"], self.other_instance.id)

            res = self.client.get(
                reverse("validation_workflow_instances-list"), data={"forms": [self.other_form.pk + 100]}
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

        with self.subTest("validation workflows"):
            self.client.force_authenticate(self.john_wick)

            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"validation_workflows": [self.validation_workflow.pk, self.other_validation_workflow.pk]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"validation_workflows": [self.validation_workflow.pk]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertEqual(res_data["results"][0]["id"], self.instance.id)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"validation_workflows": [self.other_validation_workflow.pk]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertEqual(res_data["results"][0]["id"], self.other_instance.id)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"validation_workflows": [self.other_validation_workflow.pk + 99]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

        with self.subTest("project"):
            self.client.force_authenticate(self.john_wick)

            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"projects": [self.project.pk, self.other_project.pk]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"projects": [self.project.pk]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertEqual(res_data["results"][0]["id"], self.instance.id)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"projects": [self.other_project.pk]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertEqual(res_data["results"][0]["id"], self.other_instance.id)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"projects": [self.other_project.pk + 99]},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

        with self.subTest("status"):
            self.client.force_authenticate(self.john_wick)

            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)
            self.assertCountEqual(
                [x["general_validation_status"] for x in res_data["results"]],
                [ValidationWorkflowArtefactStatus.PENDING.label, ValidationWorkflowArtefactStatus.REJECTED.label],
            )

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"status": ValidationWorkflowArtefactStatus.PENDING.value},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertCountEqual(
                [x["general_validation_status"] for x in res_data["results"]],
                [ValidationWorkflowArtefactStatus.PENDING.label],
            )

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"status": ValidationWorkflowArtefactStatus.REJECTED.value},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)
            self.assertCountEqual(
                [x["general_validation_status"] for x in res_data["results"]],
                [ValidationWorkflowArtefactStatus.REJECTED.label],
            )

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"status": ValidationWorkflowArtefactStatus.APPROVED.name},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

        with self.subTest("requires user action"):
            self.client.force_authenticate(self.john_wick_no_user_roles)

            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"requires_user_action": True})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

        with self.subTest("org_units"):
            self.client.force_authenticate(self.john_wick)

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"org_units": "bad"})
            self.assertJSONResponse(res, status.HTTP_400_BAD_REQUEST)

            res = self.client.get(
                reverse("validation_workflow_instances-list"), data={"org_units": self.org_unit_root.pk}
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(
                reverse("validation_workflow_instances-list"), data={"org_units": self.org_unit_parent_1.pk}
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"org_units": self.org_unit_1.pk})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)

            res = self.client.get(
                reverse("validation_workflow_instances-list"), data={"org_units": self.org_unit_parent_2.pk}
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

            res = self.client.get(
                reverse("validation_workflow_instances-list"),
                data={"org_units": f"{self.org_unit_parent_1.pk},{self.org_unit_parent_2.pk}"},
            )
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 2)

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"org_units": "-1"})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

    def test_num_queries_with_resubmits(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, False, "Nope"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.instance, False, "Nope"
        )

        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "LGTM"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.other_instance, True, "LGTM"
        )

        self.client.force_authenticate(self.john_wick)
        with self.assertNumQueries(7):
            res = self.client.get(reverse("validation_workflow_instances-list"))
        self.assertJSONResponse(res, status.HTTP_200_OK)

    def test_num_queries(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "LGTM"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.other_instance, True, "LGTM"
        )

        self.client.force_authenticate(self.john_wick)
        with self.assertNumQueries(7):
            res = self.client.get(reverse("validation_workflow_instances-list"))
        self.assertJSONResponse(res, status.HTTP_200_OK)

    def test_should_not_see_result_if_validation_workflow_is_soft_deleted(self):
        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)

        ValidationWorkflowEngine.start(self.other_validation_workflow, self.john_doe, self.other_instance)

        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "LGTM"
        )
        ValidationWorkflowEngine.complete_node(
            self.other_instance.get_next_pending_nodes().first(), self.john_wick, self.other_instance, True, "LGTM"
        )
        self.client.force_authenticate(self.john_wick)
        res = self.client.get(reverse("validation_workflow_instances-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidListData(list_data=res_data, results_key="results", expected_length=2, paginated=True)

        self.validation_workflow.delete()
        self.validation_workflow.refresh_from_db()
        self.assertIsNotNone(self.validation_workflow.deleted_at)

        res = self.client.get(reverse("validation_workflow_instances-list"))
        res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
        self.assertValidListData(list_data=res_data, results_key="results", expected_length=1, paginated=True)

    def test_previous_validated_nodes_with_bypass_should_not_return_user_requires_action(self):
        """
        Related JIRA ticket: IA-5493
        """

        ValidationWorkflowEngine.start(self.validation_workflow, self.john_doe, self.instance)
        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "Nope"
        )
        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "Nope"
        )
        ValidationWorkflowEngine.complete_node(
            self.instance.get_next_pending_nodes().first(), self.john_wick, self.instance, True, "Nope"
        )

        with self.subTest(self.superuser):
            self.client.force_authenticate(self.superuser)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)

            first_result = res_data["results"][0]

            self.assertEqual(first_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertFalse(first_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])

        with self.subTest(self.john_wick):
            self.client.force_authenticate(self.john_wick)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 1)

            first_result = res_data["results"][0]

            self.assertEqual(first_result["id"], self.instance.id)

            self.assertEqual(first_result["general_validation_status"], ValidationWorkflowArtefactStatus.PENDING.label)

            self.assertTrue(first_result["user_has_been_involved"])

            self.assertTrue(first_result["requires_user_action"])

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"requires_user_action": False})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

        with self.subTest(self.john_wick_no_user_roles):
            self.client.force_authenticate(self.john_wick_no_user_roles)
            res = self.client.get(reverse("validation_workflow_instances-list"))
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)

            # => for second VF : user has not been involved in any way and he does not have the perm to do next one (bypass or node 2)
            # => for first VF :user has not been involved in any way and he cannot take action in node 4 since he doesn't have the roles

            res = self.client.get(reverse("validation_workflow_instances-list"), data={"requires_user_action": True})
            res_data = self.assertJSONResponse(res, status.HTTP_200_OK)
            self.assertValidVFInstanceListData(res_data, 0)
