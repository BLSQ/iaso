from typing import Union

from django.conf import settings
from django.contrib import auth
from django.urls import URLPattern, URLResolver, include, path, re_path
from rest_framework_extensions.routers import ExtendedDefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView  # type: ignore

from hat.api.token_authentication import token_auth
from iaso.api.config import ConfigViewSet
from iaso.api.data_store import DataStoreViewSet
from iaso.api.ft_helpers.views import FunctionalTestHelperViewSet
from iaso.api.mobile.metadata.last_updates import LastUpdatesViewSet
from iaso.api.profile_logs.views import ProfileLogsViewSet
from iaso.api.tasks.create.copy_version import CopyVersionViewSet
from iaso.api.tasks.create.dhis2_ou_importer import Dhis2OuImporterViewSet
from iaso.api.tasks.create.instance_reference_bulk_link import InstanceReferenceBulkLinkViewSet
from iaso.api.tasks.create.org_units_bulk_update import OrgUnitsBulkUpdate
from iaso.api.tasks.create.payments_bulk_update import PaymentsBulkUpdate
from iaso.api.tasks.create.profiles_bulk_update import ProfilesBulkUpdate
from iaso.api.validation_workflows.views_mobile import ValidationWorkflowMobileViewSet
from iaso.api.webforms.views import (
    WebFormAttachmentView,
    WebFormDefinitionView,
    WebFormInstanceFileView,
    WebFormOrgUnitTreeViewSet,
    WebFormOrgUnitView,
    WebFormSubmissionView,
)
from plugins.router import router as plugins_router

from .api.account_feature_flags.views import AccountFeatureFlagViewSet
from .api.accounts.views import AccountViewSet
from .api.algorithms import AlgorithmsViewSet
from .api.algorithms_runs import AlgorithmsRunsViewSet
from .api.api_import.views import APIImportViewSet
from .api.api_tokens import APITokenViewSet
from .api.apps import AppsViewSet
from .api.bulk_create_users.views import BulkCreateUserFromCsvViewSet
from .api.check_version import CheckVersionViewSet
from .api.colors import colors_list
from .api.comment import CommentViewSet
from .api.completeness import CompletenessViewSet
from .api.completeness_stats.views import CompletenessStatsV2ViewSet
from .api.data_source_versions_synchronization.views import DataSourceVersionsSynchronizationViewSet
from .api.data_sources import DataSourceViewSet
from .api.deduplication.entity_duplicate import EntityDuplicateViewSet  # type: ignore
from .api.deduplication.entity_duplicate_analyzis import EntityDuplicateAnalyzisViewSet  # type: ignore
from .api.derived_instances import DerivedInstancesViewSet
from .api.devices.mobile.views import DeviceLogsViewSet
from .api.devices.position.views import DevicesPositionViewSet
from .api.devices.views import DevicesViewSet
from .api.dhis2_resources import DHIS2_VIEWSETS
from .api.enketo import (
    EnketoSubmissionAPIView,
    enketo_create_url,
    enketo_edit_url,
    enketo_form_download,
    enketo_form_list,
    enketo_instance_files,
    enketo_public_create_url,
    enketo_public_launch,
)
from .api.entities.views import EntityViewSet
from .api.entity_types import EntityTypeViewSet
from .api.export_requests import ExportRequestsViewSet
from .api.feature_flags import FeatureFlagViewSet
from .api.fhir.views import FHIRLocationViewSet
from .api.form_ai.views import (
    form_ai_chat,
    form_ai_download,
    form_ai_load_form,
    form_ai_save,
)
from .api.form_attachments import FormAttachmentsViewSet
from .api.form_predefined_filters.views import FormPredefinedFiltersViewSet
from .api.form_versions.views import FormVersionsViewSet
from .api.forms.views import FormsViewSet
from .api.forms.views_mobile import MobileFormViewSet
from .api.group_sets.views import GroupSetsViewSet
from .api.groups.views import GroupsViewSet
from .api.hesabu_descriptors import HesabuDescriptorsViewSet
from .api.instance_diff.views import InstanceDiffViewSet
from .api.instances.views import InstancesViewSet
from .api.instances.views_mobile import InstancesMobileViewSet
from .api.links import LinkViewSet
from .api.logs import LogsViewSet
from .api.mapping_versions import MappingVersionsViewSet
from .api.metrics.views import MetricOrgUnitsViewSet, MetricTypeViewSet, MetricValueViewSet
from .api.microplanning.assignments.views import AssignmentViewSet
from .api.microplanning.org_units.views import PlanningOrgUnitsViewSet
from .api.microplanning.planning_samplings.views import PlanningSamplingResultViewSet
from .api.microplanning.plannings.views import PlanningViewSet
from .api.microplanning.plannings.views_mobile import MobilePlanningV2ViewSet, MobilePlanningViewSet
from .api.microplanning.plannings_nested_assignments.views import PlanningNestedAssignmentViews
from .api.missions.views import MissionViewSet
from .api.mobile.bulk_uploads import MobileBulkUploadsViewSet
from .api.mobile.entity import MobileEntityDeletedViewSet, MobileEntityViewSet
from .api.mobile.entity_type import MobileEntityTypesViewSet
from .api.mobile.group_sets import MobileGroupSetsViewSet
from .api.mobile.groups import MobileGroupsViewSet
from .api.mobile.reports import MobileReportsViewSet
from .api.mobile.storage import MobileStoragePasswordViewSet
from .api.modules.views import ModulesViewSet
from .api.notifications.views import NotificationViewSet
from .api.openhexa.views import OpenHexaPipelinesViewSet
from .api.org_unit_change_request_configurations.views import OrgUnitChangeRequestConfigurationViewSet
from .api.org_unit_change_request_configurations.views_mobile import MobileOrgUnitChangeRequestConfigurationViewSet
from .api.org_unit_change_requests.views import OrgUnitChangeRequestViewSet
from .api.org_unit_change_requests.views_mobile import MobileOrgUnitChangeRequestViewSet
from .api.org_unit_tree.views import OrgUnitTreeViewSet
from .api.org_unit_types import OrgUnitTypeViewSet
from .api.org_unit_types.viewsets import OrgUnitTypeViewSetV2
from .api.org_unit_validation_status import ValidationStatusViewSet
from .api.org_units.views import OrgUnitViewSet
from .api.org_units.views_mobile import MobileOrgUnitViewSet
from .api.organizations.views import OrganizationAccountViewSet
from .api.pages import PagesViewSet
from .api.payments.views import PaymentLotsViewSet, PaymentOptionsViewSet, PaymentsViewSet, PotentialPaymentsViewSet
from .api.periods import PeriodsViewSet
from .api.permissions.permissions import PermissionsViewSet
from .api.planning_configs.views import PlanningConfigViewSet
from .api.profiles.views import ProfilesViewSet
from .api.projects import ProjectsViewSet
from .api.promptness_stats.views import PromptnessStatsViewSet
from .api.reports import ReportsViewSet
from .api.setup_account.views import SetupAccountViewSet
from .api.source_versions import SourceVersionViewSet
from .api.stocks.views import (
    StockItemRuleViewSet,
    StockItemViewSet,
    StockKeepingUnitViewSet,
    StockLedgerItemViewSet,
    StockRulesVersionViewSet,
)
from .api.stocks.views_mobile import (
    StockKeepingUnitMobileViewSet,
    StockLedgerItemMobileViewSet,
    StockRulesVersionMobileViewSet,
)
from .api.storage import StorageBlacklistedViewSet, StorageLogViewSet, StorageViewSet, logs_per_device
from .api.superset import SupersetTokenViewSet
from .api.tasks.create.apply_stock_rules import ApplyStockRulesViewSet
from .api.tasks.create.export_mobile_setup import ExportMobileSetupViewSet
from .api.tasks.create.import_gpkg import ImportGPKGViewSet
from .api.tasks.create.instance_bulk_gps_push import InstanceBulkGpsPushViewSet
from .api.tasks.create.org_unit_bulk_location_set import OrgUnitsBulkLocationSet
from .api.tasks.views import TaskSourceViewSet
from .api.teams.views import TeamViewSet
from .api.user_roles import UserRolesViewSet
from .api.validation_workflow_instances.views import ValidationWorkflowInstanceViewSet
from .api.validation_workflows.views import ValidationWorkflowViewSet
from .api.validation_workflows_node_templates.views import ValidationNodeTemplatesView
from .api.validation_workflows_nodes.views import ValidationNodeViewSet
from .api.workflows.changes import WorkflowChangeViewSet
from .api.workflows.followups import WorkflowFollowupViewSet
from .api.workflows.import_export import export_workflow, import_workflow
from .api.workflows.mobile import MobileWorkflowViewSet
from .api.workflows.versions import WorkflowVersionViewSet
from .dhis2.authentication import dhis2_callback  # type: ignore


URL = Union[URLPattern, URLResolver]
URLList = list[URL]

router = ExtendedDefaultRouter()
router.register(
    r"mobile/orgunits/changes/configs",
    MobileOrgUnitChangeRequestConfigurationViewSet,
    basename="mobileorgunitschangesconfigs",
)
router.register(
    r"orgunits/changes/configs", OrgUnitChangeRequestConfigurationViewSet, basename="orgunitschangesconfigs"
)
router.register(r"orgunits/changes", OrgUnitChangeRequestViewSet, basename="orgunitschanges")
router.register(r"mobile/orgunits/changes", MobileOrgUnitChangeRequestViewSet, basename="mobileorgunitschanges")
router.register(r"orgunits/tree", OrgUnitTreeViewSet, basename="orgunitstree")
router.register(r"orgunits", OrgUnitViewSet, basename="orgunits")
router.register(r"orgunittypes", OrgUnitTypeViewSet, basename="orgunittypes")
router.register(r"v2/orgunittypes", OrgUnitTypeViewSetV2, basename="orgunittypes")
router.register(r"apps", AppsViewSet, basename="apps")
router.register(r"projects", ProjectsViewSet, basename="projects")
router.register(r"potential_payments", PotentialPaymentsViewSet, basename="potential_payments")
router.register(r"payments/lots", PaymentLotsViewSet, basename="paymentslots")
router.register(r"payments/options", PaymentOptionsViewSet, basename="paymentsoptions")
router.register(r"payments", PaymentsViewSet, basename="payments")
router.register(r"instances", InstancesViewSet, basename="instances")
router.register(r"mobile/instances", InstancesMobileViewSet, basename="mobile_instances")
router.register(r"diff/instances/(?P<instance_id>\d+)", InstanceDiffViewSet, basename="instances_diff")
router.register(r"forms", FormsViewSet, basename="forms")
router.register(r"mobile/forms", MobileFormViewSet, basename="formsmobile")
router.register(r"pages", PagesViewSet, basename="pages")
router.register(r"formversions", FormVersionsViewSet, basename="formversions")
router.register(r"formattachments", FormAttachmentsViewSet, basename="formattachments")
router.register(r"formpredefinedfilters", FormPredefinedFiltersViewSet, basename="formpredefinedfilters")
router.register(r"periods", PeriodsViewSet, basename="periods")
router.register(r"devices", DevicesViewSet, basename="devices")
router.register(r"devicespositions?", DevicesPositionViewSet, basename="devicesposition")
router.register(r"mobile/devices/sync", DeviceLogsViewSet, basename="mobile_devices_sync")
router.register(r"datasources/sync", DataSourceVersionsSynchronizationViewSet, basename="datasources_synchronization")
router.register(r"datasources", DataSourceViewSet, basename="datasources")
router.register(r"accounts", AccountViewSet, basename="accounts")
router.register(
    r"organizations/(?P<organization_pk>\d+)/accounts", OrganizationAccountViewSet, basename="organization-accounts"
)
router.register(r"account-feature-flags", AccountFeatureFlagViewSet, basename="account_feature_flags")
router.register(r"apitoken", APITokenViewSet, basename="apitoken")
router.register(r"sourceversions", SourceVersionViewSet, basename="sourceversion")
router.register(r"links", LinkViewSet, basename="links")
router.register(r"logs", LogsViewSet, basename="logs")
router.register(r"profiles", ProfilesViewSet, basename="profiles")
router.register(r"algorithms", AlgorithmsViewSet, basename="algorithms")
router.register(r"algorithmsruns", AlgorithmsRunsViewSet, basename="algorithmsruns")
router.register(r"groups", GroupsViewSet, basename="groups")
router.register(r"group_sets", GroupSetsViewSet, basename="group_sets")
router.register(r"mobile/groups", MobileGroupsViewSet, basename="groupsmobile")
router.register(r"mobile/group_sets", MobileGroupSetsViewSet, basename="groupsetsmobile")
router.register(r"completeness", CompletenessViewSet, basename="completeness")
router.register(r"v2/completeness_stats", CompletenessStatsV2ViewSet, basename="completeness_stats")
router.register(r"promptness_stats", PromptnessStatsViewSet, basename="promptness_stats")
router.register(r"exportrequests", ExportRequestsViewSet, basename="exportrequests")
router.register(r"mappingversions", MappingVersionsViewSet, basename="mappingversions")
router.register(r"permissions", PermissionsViewSet, basename="permissions")
router.register(r"derivedinstances", DerivedInstancesViewSet, basename="derivedinstances")
router.register(r"mobile/orgunits", MobileOrgUnitViewSet, basename="orgunitsmobile")
router.register(r"featureflags", FeatureFlagViewSet, basename="featureflags")
router.register(r"mobile/checkversion", CheckVersionViewSet, basename="checkversion")
router.register(r"copyversion", CopyVersionViewSet, basename="copyversion")
router.register(r"dhis2ouimporter", Dhis2OuImporterViewSet, basename="dhis2ouimporter")
router.register(r"setupaccount", SetupAccountViewSet, basename="setupaccount")
router.register(r"tasks/create/applystockrules", ApplyStockRulesViewSet, basename="applystockrules")
router.register(r"tasks/create/orgunitsbulkupdate", OrgUnitsBulkUpdate, basename="orgunitsbulkupdate")
router.register(r"tasks/create/paymentsbulkupdate", PaymentsBulkUpdate, basename="paymentsbulkupdate")
router.register(r"tasks/create/profilesbulkupdate", ProfilesBulkUpdate, basename="profilesbulkupdate")
router.register(r"tasks/create/orgunitsbulklocationset", OrgUnitsBulkLocationSet, basename="orgunitsbulklocationset")
router.register(r"tasks/create/importgpkg", ImportGPKGViewSet, basename="importgpkg")
router.register(r"tasks/create/exportmobilesetup", ExportMobileSetupViewSet, basename="exportmobilesetup")
router.register(r"tasks/create/instancebulkgpspush", InstanceBulkGpsPushViewSet, basename="instancebulkgpspush")
router.register(
    r"tasks/create/instancereferencebulklink", InstanceReferenceBulkLinkViewSet, basename="instancebulkgpspush"
)
router.register(r"tasks", TaskSourceViewSet, basename="tasks")
router.register(r"comments", CommentViewSet, basename="comments")
router.register(r"entities", EntityViewSet, basename="entity")
router.register(r"mobile/entities/deleted", MobileEntityDeletedViewSet, basename="entitiesdeleted")
router.register(r"mobile/entities", MobileEntityViewSet, basename="entities")
router.register(r"entitytypes", EntityTypeViewSet, basename="entitytype")
router.register(r"mobile/entitytypes?", MobileEntityTypesViewSet, basename="entitytype")
router.register(r"entityduplicates", EntityDuplicateViewSet, basename="entityduplicates")
router.register(r"entityduplicates_analyzes", EntityDuplicateAnalyzisViewSet, basename="entityduplicates_analyzes")
router.register(r"bulkcreateuser", BulkCreateUserFromCsvViewSet, basename="bulkcreateuser")
router.register(r"teams", TeamViewSet, basename="teams")
router.register(r"microplanning/missions", MissionViewSet, basename="missions")
planning_routes = router.register(r"microplanning/plannings", PlanningViewSet, basename="planning")
planning_routes.register(
    r"orgunits",
    PlanningOrgUnitsViewSet,
    basename="planning-orgunits",
    parents_query_lookups=["pk"],
)
planning_routes.register(
    r"assignments",
    PlanningNestedAssignmentViews,
    basename="planning-nested-assignments",
    parents_query_lookups=["pk"],
)
router.register(r"microplanning/planning-configs", PlanningConfigViewSet, basename="planning_configs")
router.register(r"microplanning/assignments", AssignmentViewSet, basename="assignments")
router.register(r"microplanning/samplings", PlanningSamplingResultViewSet, basename="planning-sampling-results")
router.register(r"mobile/plannings", MobilePlanningViewSet, basename="mobileplanning")
router.register(r"v2/mobile/plannings", MobilePlanningV2ViewSet, basename="v2_mobileplanning")
router.register(r"storages", StorageViewSet, basename="storage")
router.register(r"mobile/storages?/logs", StorageLogViewSet, basename="storagelogs")
router.register(r"mobile/storages?/blacklisted", StorageBlacklistedViewSet, basename="storageblacklisted")
router.register(r"mobile/storages?/passwords", MobileStoragePasswordViewSet, basename="storagepasswords")

router.register(r"workflowversions", WorkflowVersionViewSet, basename="workflowversions")

router.register(r"workflowfollowups", WorkflowFollowupViewSet, basename="workflowfollowups")
router.register(r"workflowchanges", WorkflowChangeViewSet, basename="workflowchanges")
router.register(r"mobile/workflows", MobileWorkflowViewSet, basename="mobileworkflows")
router.register(r"reports", ReportsViewSet, basename="report")
router.register(r"mobile/reports", MobileReportsViewSet, basename="report")
router.register(r"userroles", UserRolesViewSet, basename="userroles")
router.register(r"userlogs", ProfileLogsViewSet, basename="userlogs")

router.register(r"datastore", DataStoreViewSet, basename="datastore")
router.register(r"validationstatus", ValidationStatusViewSet, basename="validationstatus")

router.register(r"mobile/metadata/lastupdates", LastUpdatesViewSet, basename="lastupdates")
router.register(r"modules", ModulesViewSet, basename="modules")
router.register(r"configs", ConfigViewSet, basename="jsonconfigs")
router.register(r"mobile/bulkupload", MobileBulkUploadsViewSet, basename="mobilebulkupload")
router.register(r"superset/token", SupersetTokenViewSet, basename="supersettoken")
router.register(r"metrictypes", MetricTypeViewSet, basename="metrictypes")
router.register(r"metricvalues", MetricValueViewSet, basename="metricvalues")
router.register(r"metricorgunits", MetricOrgUnitsViewSet, basename="metricorgunits")
router.register(r"openhexa/pipelines", OpenHexaPipelinesViewSet, basename="openhexa-pipelines")

router.register(r"stockkeepingunits", StockKeepingUnitViewSet, basename="stockkeepingunits")
router.register(r"stockitems", StockItemViewSet, basename="stockitems")
router.register(r"stockledgeritems", StockLedgerItemViewSet, basename="stockledgeritems")
router.register(r"stockitemrules", StockItemRuleViewSet, basename="stockitemrules")
router.register(r"stockrulesversions", StockRulesVersionViewSet, basename="stockrulesversions")
router.register(r"mobile/stockkeepingunits", StockKeepingUnitMobileViewSet, basename="mobilestockkeepingunits")
router.register(r"mobile/stockledgeritems", StockLedgerItemMobileViewSet, basename="mobilestocklegeritems")
router.register(r"mobile/stockrulesversions", StockRulesVersionMobileViewSet, basename="mobilestockrulesversions")
router.register(r"api_import", APIImportViewSet, basename="api_import")
router.register(r"notifications", NotificationViewSet, basename="notifications")

router.register(
    r"validation-workflows/instance", ValidationWorkflowInstanceViewSet, basename="validation_workflow_instances"
)

router.register(r"validation-workflows", ValidationWorkflowViewSet, basename="validation_workflows").register(
    r"node-templates",
    ValidationNodeTemplatesView,
    basename="validation_node_templates",
    parents_query_lookups=["workflow__slug"],
)
router.register(
    r"validation-workflows/instance/(?P<instance_id>\d+)/nodes",
    ValidationNodeViewSet,
    basename="validation_workflow_nodes",
)
router.register(r"mobile/validation-workflows", ValidationWorkflowMobileViewSet, basename="mobile_validation_workflows")
router.register(r"fhir/Location", FHIRLocationViewSet, basename="fhir-location")
router.registry.extend(plugins_router.registry)

if settings.TEST_MODE:
    router.register(r"ft-helpers", FunctionalTestHelperViewSet, basename="ft_helpers")


urlpatterns: URLList = [
    path(
        "fill/<form_uuid>/<org_unit_id>/<period>",
        view=enketo_public_launch,
        name="enketo_public_launch",
    ),
    path("webforms/<str:token>/", view=WebFormDefinitionView.as_view(), name="webforms-definition"),
    path(
        "webforms/<str:token>/attachments/<str:file_name>",
        view=WebFormAttachmentView.as_view(),
        name="webforms-attachment",
    ),
    path(
        "webforms/<str:token>/instance_files/<str:file_name>",
        view=WebFormInstanceFileView.as_view(),
        name="webforms-instance-file",
    ),
    path("webforms/<str:token>/submission/", view=WebFormSubmissionView.as_view(), name="webforms-submission"),
    path(
        "webforms/<str:token>/orgunits/tree/",
        view=WebFormOrgUnitTreeViewSet.as_view({"get": "list"}),
        name="webforms-org-units-tree",
    ),
    # the picker calls tree/search without a trailing slash
    re_path(
        r"^webforms/(?P<token>[^/]+)/orgunits/tree/search/?$",
        view=WebFormOrgUnitTreeViewSet.as_view({"get": "search"}),
        name="webforms-org-units-tree-search",
    ),
    path(
        "webforms/<str:token>/orgunits/<int:org_unit_id>/",
        view=WebFormOrgUnitView.as_view(),
        name="webforms-org-unit",
    ),
    path("enketo/create/", view=enketo_create_url, name="enketo-create-url"),
    path("enketo/public_create_url/", view=enketo_public_create_url, name="enketo_public_create_url"),
    path("enketo/edit/<instance_uuid>/", view=enketo_edit_url, name="enketo-edit-url"),
    path("enketo/formList", view=enketo_form_list, name="enketo-form-list"),
    path("enketo/formDownload/", view=enketo_form_download, name="enketo_form_download"),
    path("enketo/submission", view=EnketoSubmissionAPIView.as_view(), name="enketo-submission"),
    path(
        "enketo/instance_files/<instance_file_id>/<file_name>", view=enketo_instance_files, name="enketo-instance-files"
    ),
    path("logout-iaso", auth.views.LogoutView.as_view(next_page="login"), name="logout-iaso"),
    path("captcha/", include("captcha.urls")),
]


def append_datasources_subresource(viewset, resource_name, urlpatterns):
    urlpatterns.append(
        path(
            "datasources/<datasource_id>/" + resource_name + "/",
            view=viewset.as_view({"get": "list"}),
            name=resource_name,
        )
    )
    urlpatterns.append(
        path(
            "datasources/<datasource_id>/" + resource_name + ".<format>",
            view=viewset.as_view({"get": "list"}),
            name=resource_name,
        )
    )


if not settings.DISABLE_PASSWORD_LOGINS:
    urlpatterns = [
        *urlpatterns,
        path("token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    ]

urlpatterns = [
    *urlpatterns,
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("storages/<str:storage_type>/<str:storage_id>/logs", logs_per_device),
    path("workflows/export/<workflow_id>/", export_workflow, name="export_workflow"),
    path("workflows/import/", import_workflow, name="import_workflow"),
    path("colors/", colors_list, name="colors"),
    path("form_ai/", form_ai_chat, name="form_ai_chat"),
    path("form_ai/load/<int:form_id>/", form_ai_load_form, name="form_ai_load_form"),
    path("form_ai/download/<str:form_uuid>/", form_ai_download, name="form_ai_download"),
    path("form_ai/save/", form_ai_save, name="form_ai_save"),
    path("", include(router.urls)),
]
# External Auth
urlpatterns = [
    *urlpatterns,
    path("dhis2/<dhis2_slug>/login/", dhis2_callback, name="dhis2_callback"),
    path("token_auth/", token_auth),
]

for dhis2_resource in DHIS2_VIEWSETS:
    append_datasources_subresource(dhis2_resource, dhis2_resource.resource, urlpatterns)

append_datasources_subresource(HesabuDescriptorsViewSet, HesabuDescriptorsViewSet.resource, urlpatterns)
