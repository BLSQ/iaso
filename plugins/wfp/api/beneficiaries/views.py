"""JSON API of the beneficiaries page of the dashboard (Entities > WFP beneficiaries) and of its xlsx exports."""

from django.db.models.fields.json import KeyTextTransform
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from iaso.api.common import HasPermission, Paginator
from iaso.models import EntityType, Group, OrgUnit
from plugins.wfp.api.beneficiaries.filters import CATEGORIES, BeneficiaryFilter, FacilityFilter, ordering_from_param
from plugins.wfp.api.beneficiaries.outcomes import outcome_options
from plugins.wfp.api.beneficiaries.serializers import (
    BeneficiaryDetailsSerializer,
    BeneficiarySerializer,
    EligibleExportParamsSerializer,
    ExtractionExportParamsSerializer,
    SubmissionFieldsSerializer,
    VisitPeriodSerializer,
)
from plugins.wfp.models import NUTRITION_PROGRAMMES, Beneficiary
from plugins.wfp.permissions import WFP_BENEFICIARY_EXPORT_PERMISSION, WFP_BENEFICIARY_EXTRACTION_PERMISSION
from plugins.wfp.utils.beneficiaries import attach_journeys, with_counts
from plugins.wfp.utils.details import beneficiary_details, submission_details
from plugins.wfp.utils.exports import KIND_CODA, KIND_ELIGIBLE, KIND_RAW, export_response


_UNSET = object()


class HasProfile(permissions.BasePermission):
    def has_permission(self, request, view):
        return hasattr(request.user, "iaso_profile")


class BeneficiaryPaginator(Paginator):
    page_size = 20


def page_permissions(*perms):
    """The permission classes of a user of the pages having one of `perms`."""
    return [permissions.IsAuthenticated, HasProfile, HasPermission(*perms)]


# The actions of one of the two pages only
EXPORT_PAGE_PERMISSIONS = page_permissions(WFP_BENEFICIARY_EXPORT_PERMISSION)
EXTRACTION_PAGE_PERMISSIONS = page_permissions(WFP_BENEFICIARY_EXTRACTION_PERMISSION)


class BeneficiaryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Beneficiaries computed by the ETL for the account of the user, with their journeys and visits.

    Filters: `entity_type`, `programme`, `org_unit_group` (the cooperation partner: only the visits made in the org
    units of its group), `facility` (one integrated nutrition facility of that group), `search` (entity id, start of the
    UUID or start of the progress id), `visit_date_after` / `visit_date_before` (beneficiaries visited in the
    period for a journey they didn't exit yet: a 400 keyed by the field to correct when a date is invalid, see
    `VisitPeriodSerializer`) and `category` (one or several, separated by commas: `new_admissions`: admitted in the period without any followup in it, or
    `existing_followups`: with at least one followup visit in the period, both for a journey they didn't exit yet, or
    `exited`: exited a journey in the period, without any journey still ongoing). Users restricted to some org units only see the visits made there.
    `order` sorts the beneficiaries and `visits_order` (`date`, `-date`, `number` or `-number`) the visits of each
    journey, by date by default.
    The `export/coda/`, `export/raw/` and `export/eligible/` actions download the xlsx exports of the same selection.
    The CODA and raw exports require both dates of the visit period (a 400 keyed by the missing date otherwise).

    Two pages use this API, with their own permission: "Beneficiary Export" (the eligible beneficiaries export) and
    "Beneficiary Extraction" (the raw data and CODA 2.0 exports and the data of each beneficiary). The list and the
    choices of its filters are shared by both pages.
    """

    # shared by both pages, the actions of one page only have their own `permission_classes`
    permission_classes = page_permissions(WFP_BENEFICIARY_EXPORT_PERMISSION, WFP_BENEFICIARY_EXTRACTION_PERMISSION)
    pagination_class = BeneficiaryPaginator
    filter_backends = [DjangoFilterBackend]
    filterset_class = BeneficiaryFilter
    # The visit scope is computed by `BeneficiaryFilter` and handed to the view when the beneficiaries are filtered.
    _visit_scope = _UNSET

    def get_queryset(self):
        return (
            Beneficiary.objects.filter(entity__account=self.request.user.iaso_profile.account)
            .select_related("entity__entity_type")
            .annotate(progress_id=KeyTextTransform("progress_id", "entity__attributes__json"))
        )

    def set_visit_scope(self, org_units):
        """Called by `BeneficiaryFilter` when filtering, with the org units of the scope"""
        self._visit_scope = org_units

    def get_visit_scope(self):
        """
        Only available once the beneficiaries are filtered (`self.filter_queryset`), which sets it.
        """
        if self._visit_scope is _UNSET:
            raise RuntimeError("The visit scope is set by BeneficiaryFilter: call `filter_queryset` first")
        return self._visit_scope

    def filter_queryset(self, queryset):
        if self.filterset_class is BeneficiaryFilter:
            # check the period first, so that each error is on the date field to correct
            serializer_class = {
                "export_eligible": EligibleExportParamsSerializer,
                "export_coda": ExtractionExportParamsSerializer,
                "export_raw": ExtractionExportParamsSerializer,
            }.get(self.action, VisitPeriodSerializer)
            serializer_class(data=self.request.query_params).is_valid(raise_exception=True)
        return super().filter_queryset(queryset)

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        org_units = self.get_visit_scope()
        queryset = with_counts(queryset, org_units).order_by(
            *ordering_from_param(request.query_params.get("order", ""))
        )
        page = self.paginate_queryset(queryset)
        attach_journeys(page, org_units, request.query_params.get("visits_order", ""))
        return self.get_paginated_response(BeneficiarySerializer(page, many=True).data)

    @action(detail=False, methods=["get"])
    def options(self, request):
        """Choices of the filters of the page.

        `home_visits` and `referrals` (by programme, to choose from the selected `programme`) are only shown by the
        Beneficiary Extraction page: the `BeneficiaryStatus` of the account (see `outcomes.outcome_options`).
        """
        account = request.user.iaso_profile.account
        entity_types = EntityType.objects.filter(account=account).order_by("name")
        groups = (
            Group.objects.filter_for_user(request.user)
            .select_related("source_version__data_source")
            .order_by("name", "id")
        )
        return Response(
            {
                "entity_types": [{"value": entity_type.id, "label": entity_type.name} for entity_type in entity_types],
                "programmes": [{"value": value, "label": str(label)} for value, label in NUTRITION_PROGRAMMES],
                "categories": [{"value": value, "label": str(label)} for value, label in CATEGORIES],
                "org_unit_groups": [
                    {
                        "value": group.id,
                        "label": (
                            f"{group.name} ({group.source_version.data_source.name} - {group.source_version.number})"
                            if group.source_version
                            else group.name
                        ),
                    }
                    for group in groups
                ],
                **outcome_options(account),
            }
        )

    @action(detail=False, methods=["get"], filterset_class=FacilityFilter)
    def facilities(self, request):
        """Facilities of the cooperation partner given by `org_unit_group`, to choose the `facility` filter."""
        org_units = self.filter_queryset(OrgUnit.objects.filter_for_user(request.user)).order_by("name", "id")
        return Response({"facilities": [{"value": org_unit.id, "label": org_unit.name} for org_unit in org_units]})

    @action(detail=False, methods=["get"], url_path="export/coda", permission_classes=EXTRACTION_PAGE_PERMISSIONS)
    def export_coda(self, request):
        """The selection in the "CODA 2.0 Full data fields" format."""
        beneficiaries = self.filter_queryset(self.get_queryset())
        return export_response(request.user, KIND_CODA, beneficiaries, self.get_visit_scope())

    @action(detail=False, methods=["get"], url_path="export/raw", permission_classes=EXTRACTION_PAGE_PERMISSIONS)
    def export_raw(self, request):
        """The ETL tables and the submissions of the selection, one sheet per form."""
        beneficiaries = self.filter_queryset(self.get_queryset())
        return export_response(request.user, KIND_RAW, beneficiaries, self.get_visit_scope())

    @action(
        detail=False,
        methods=["get"],
        url_path="export/eligible",
        serializer_class=EligibleExportParamsSerializer,
        permission_classes=EXPORT_PAGE_PERMISSIONS,
    )
    def export_eligible(self, request):
        """The beneficiaries of the selection with an ongoing journey, with the colour of its programme at their last
        visit of the period: Green for BSFP and NSEP, Yellow for TSFP, Red for OTP (see `eligible_export`).

        One sheet per programme and entity type (and per physiology status for women), as their columns differ: the
        programmes of each entity type of the account, as configured for its country in `programmes_by_country` (a
        sheet with "No data" when there is none), or only the selected ones. The period is given by `visit_date_after`
        and `visit_date_before` (YYYY-MM-DD, both included), by default from the 26th of last month to the 25th.
        """
        # filtered first: the filters (e.g. `programme`, `entity_type`) are validated by then
        beneficiaries = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return export_response(
            request.user,
            KIND_ELIGIBLE,
            beneficiaries,
            self.get_visit_scope(),
            programme=request.query_params.get("programme") or None,
            entity_type_id=request.query_params.get("entity_type") or None,
            **serializer.validated_data,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path=r"(?P<entity_id>\d+)/data",
        permission_classes=EXTRACTION_PAGE_PERMISSIONS,
    )
    def data(self, request, entity_id):
        """All the data of the entity: ETL beneficiary, reference form and every submission linked to it."""
        details = beneficiary_details(request.user, request.user.iaso_profile.account, entity_id)
        return Response(BeneficiaryDetailsSerializer(details).data)

    @action(
        detail=False,
        methods=["get"],
        url_path=r"submissions/(?P<instance_id>\d+)/fields",
        permission_classes=EXTRACTION_PAGE_PERMISSIONS,
    )
    def submission_fields(self, request, instance_id):
        """All the fields of a submission of the account."""
        details = submission_details(request.user, request.user.iaso_profile.account, instance_id)
        return Response(SubmissionFieldsSerializer(details).data)
