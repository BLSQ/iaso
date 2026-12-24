import json
import logging
import os
import tempfile

from copy import deepcopy
from datetime import datetime, timezone
from time import gmtime, strftime
from typing import Union

from django.conf import settings
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
from django.http import Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils.text import format_lazy
from django.utils.translation import gettext as _, gettext_lazy
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from dynamic_fields.filter_backends import DynamicFieldsFilterBackendBackwardCompatible
from hat.api.export_utils import Echo, generate_xlsx, iter_items
from hat.audit import models as audit_models
from iaso.api.common import CONTENT_TYPE_CSV, CONTENT_TYPE_XLSX, is_field_referenced, safe_api_import
from iaso.api.common.utils import translate_export_columns
from iaso.api.org_unit_search import annotate_query, build_org_units_queryset
from iaso.api.permission_checks import AuthenticationEnforcedPermission
from iaso.api.serializers import OrgUnitSearchSerializer, OrgUnitSmallSearchSerializer, OrgUnitTreeSearchSerializer
from iaso.exports import CleaningFileResponse, parquet
from iaso.gpkg import org_units_to_gpkg_bytes
from iaso.models import DataSource, Form, Group, Instance, InstanceFile, OrgUnit, OrgUnitType, Project, SourceVersion
from iaso.models.microplanning import Assignment
from iaso.permissions.core_permissions import (
    CORE_FORMS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION,
    CORE_SUBMISSIONS_PERMISSION,
)
from iaso.utils import geojson_queryset
from iaso.utils.gis import parse_geom, simplify_geom

from ...utils.doc import format_doc
from ...utils.models.common import get_creator_name, get_org_unit_parents_ref
from .permissions import HasCreateOrgUnitPermission, HasOrgUnitPermission
from .utils import import_org_units


logger = logging.getLogger(__name__)


def organization_org_unit_types(profile):
    # Types without organization stay usable until the organization is required on them (B1)
    organization = profile.account.organization
    return OrgUnitType.objects.filter(Q(organization=organization) | Q(organization__isnull=True))


@extend_schema(tags=["Org units"])
@format_doc(
    CORE_FORMS_PERMISSION=CORE_FORMS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION=CORE_ORG_UNITS_PERMISSION,
    CORE_SUBMISSIONS_PERMISSION=CORE_SUBMISSIONS_PERMISSION,
)
class OrgUnitViewSet(viewsets.ViewSet):
    """Org units API

    This API is open to anonymous users for actions that are not org unit-specific (see create method for nuance in
    projects that require authentication). Actions on specific org units are restricted to authenticated users with the
    "{CORE_FORMS_PERMISSION}", "{CORE_ORG_UNITS_PERMISSION}" or "{CORE_SUBMISSIONS_PERMISSION}" permissions.

    GET /api/orgunits/
    GET /api/orgunits/<id>
    POST /api/orgunits/ Create org units, used by mobile app
    POST /api/orgunits/create_org_unit Create org unit, used by web app
    PATCH /api/orgunits/<id>
    """

    # this HasOrgUnitPermission bypass UserAccessPermission and allow anonymous access
    # except if AuthenticationEnforcedPermission is enabled
    permission_classes = [AuthenticationEnforcedPermission, HasOrgUnitPermission]
    filter_backends = [DjangoFilterBackend, DynamicFieldsFilterBackendBackwardCompatible]
    dynamic_fields_serializer_class = OrgUnitSearchSerializer

    def get_queryset(self):
        return OrgUnit.objects.filter_for_user_and_app_id(self.request.user, self.request.query_params.get("app_id"))

    def list(self, request):
        """Power the almighty Search function, and export

        This endpoint supports various parameters for filtering and searching org units:

        Search Parameters:
        - search: Text search in name and aliases
        - searches: JSON array of search objects for multiple searches
        - validation_status: Filter by validation status (comma-separated list or "all")
        - hasInstances: Filter by presence of instances ("true", "false", "duplicates")
        - dateFrom: Filter instances created after this date
        - dateTo: Filter instances created before this date
        - orgUnitTypeId: Filter by org unit type ID (comma-separated list)
        - sourceId: Filter by source ID
        - withShape: Filter by presence of shape ("true", "false")
        - withLocation: Filter by presence of location ("true", "false")
        - geography: Filter by geography type ("location", "shape", "none", "any")
        - parent_id: Filter by parent ID (use "0" for root org units)
        - source: Filter by source
        - project: Filter by project
        - group: Filter by group (comma-separated list)
        - version: Filter by version
        - defaultVersion: Use default version of the user account("true")
        - onlyDirectChildren: Filter direct children only ("true", "false")
        - orgUnitParentId: Filter by parent ID in hierarchy
        - orgUnitParentIds: Filter by multiple parent IDs (comma-separated)
        - excludedOrgUnitParentIds: Filter by excluded parent IDs (comma-separated)
        - linkedTo: Filter by linked org unit
        - linkValidated: Filter by link validation status
        - linkSource: Filter by link source
        - linkVersion: Filter by link version
        - rootsForUser: Filter roots for user ("true")
        - ignoreEmptyNames: Ignore empty names ("true")
        - orgUnitTypeCategory: Filter by org unit type category
        - depth: Filter by path depth
        - opening_date: Filter by opening date (format: DD-MM-YYYY)
        - closed_date: Filter by closing date (format: DD-MM-YYYY)

        Output Format Parameters:
        - limit: Number of results per page
        - page: Page number
        - order: Order by field(s) (comma-separated)
        - withShapes: Include shapes in output
        - asLocation: Return as location format
        - smallSearch: Return simplified output
        - csv: Export as CSV
        - xlsx: Export as Excel
        - gpkg: Export as GeoPackage

        Special Search Formats:
        - ids:search: Search by IDs (e.g. "ids:1,2,3")
        - refs:search: Search by references (e.g. "refs:ref1,ref2")
        - codes:search: Search by codes (e.g. "codes:code1,code2")

        Example Response Formats:
        * Simple JSON (default) -> as_dict_for_mobile
        * Paginated JSON (if a `limit` is passed) -> OrgUnitSearchSerializer
        * Paginated JSON with less info (if both `limit` and `smallSearch` are passed) -> OrgUnitSmallSearchSerializer
        * GeoJson with the geo info (if `withShapes` is passed` ) -> as_dict
        * Paginated GeoJson (if `asLocation` is passed) Note: Don't respect the page setting -> as_location
        * GeoPackage format (if `gpkg` is passed)
        * Excel XLSX  (if `xslx` is passed)
        * CSV (if `csv` is passed)
        """
        queryset = self.get_queryset().defer("geom").select_related("parent__org_unit_type")
        forms = Form.objects.filter_for_user_and_app_id(
            self.request.user, self.request.query_params.get("app_id")
        ).distinct()
        limit = request.GET.get("limit", None)
        page_offset = request.GET.get("page", 1)
        order = request.GET.get("order", "name").split(",")

        csv_format = bool(request.query_params.get("csv"))
        xlsx_format = bool(request.query_params.get("xlsx"))
        gpkg_format = bool(request.query_params.get("gpkg"))
        parquet_format = request.GET.get("parquet", None)
        is_export = any([csv_format, xlsx_format, gpkg_format])

        with_shapes = request.GET.get("withShapes", None)
        as_location = request.GET.get("asLocation", None)
        small_search = request.GET.get("smallSearch", None)

        if as_location:
            queryset = queryset.filter(Q(location__isnull=False) | Q(simplified_geom__isnull=False))

        requested_fields = request.query_params.get("fields", None)

        order = request.query_params.get("order", "name").split(",")
        # Annotate number of instance per org unit to sort by it
        if requested_fields is None:
            count_instances = True
        else:
            count_instances = is_export or is_field_referenced("instances_count", requested_fields, order)

        if parquet_format:
            error_response = self.validate_parquet_request(request, order)
            if error_response:
                return error_response

        if with_shapes or as_location or parquet_format:
            count_instances = False
        count_per_form = csv_format or xlsx_format
        # add annotation(s) if needed
        account = None if request.user.is_anonymous else request.user.iaso_profile.account
        queryset = annotate_query(queryset, count_instances, count_per_form, forms, account)

        profile = request.user.iaso_profile if not request.user.is_anonymous else None

        searches = request.GET.get("searches", None)
        counts = []
        queryset = queryset.select_related("parent__org_unit_type")
        if searches:
            base_queryset = queryset
            queryset = OrgUnit.objects.none()
            for search_index, search in enumerate(json.loads(searches)):
                sub_queryset = build_org_units_queryset(base_queryset, search, profile).annotate(
                    search_index=Value(search_index, IntegerField())
                )
                counts.append({"index": search_index, "count": sub_queryset.count()})
                queryset = queryset.union(sub_queryset)
        else:
            queryset = build_org_units_queryset(queryset, request.GET, profile)

        # Handle assignment-related ordering to avoid duplicates from soft-deleted assignments
        processed_order = []
        for order_field in order:
            if order_field.startswith("assignment__") and not order_field.startswith("assignment__deleted_at"):
                if "user__username" in order_field:
                    # Use subquery to only consider non-deleted assignments
                    is_desc = order_field.startswith("-")
                    annotation_name = f"assignment_username_{'desc' if is_desc else 'asc'}"

                    subquery = Subquery(
                        Assignment.objects.filter(org_unit=OuterRef("pk"))
                        .order_by(order_field.replace("assignment__", ""))
                        .values("user__username")[:1]
                    )
                    queryset = queryset.annotate(**{annotation_name: subquery})
                    processed_order.append(f"{'-' if is_desc else ''}{annotation_name}")
                else:
                    processed_order.append(order_field)
            else:
                processed_order.append(order_field)

        queryset = queryset.order_by(*processed_order)

        if parquet_format:
            return self.anwser_with_parquet_file(request, queryset, profile)

        if not is_export:
            if limit and not as_location:
                limit = int(limit)
                page_offset = int(page_offset)
                paginator = Paginator(queryset, limit)

                if page_offset > paginator.num_pages:
                    page_offset = paginator.num_pages
                page = paginator.page(page_offset)

                serializer = OrgUnitSmallSearchSerializer if small_search else OrgUnitSearchSerializer
                res = {
                    "count": paginator.count,
                    "counts": counts,
                    "orgunits": serializer(
                        page.object_list,
                        many=True,
                        context={"request": request},
                    ).data,
                    "has_next": page.has_next(),
                    "has_previous": page.has_previous(),
                    "page": page_offset,
                    "pages": paginator.num_pages,
                    "limit": limit,
                }

                return Response(res)
            if with_shapes:
                org_units = []
                for unit in queryset:
                    temp_org_unit = unit.as_dict()
                    temp_org_unit["geo_json"] = None
                    if temp_org_unit["has_geo_json"] is True:
                        shape_queryset = queryset.filter(id=temp_org_unit["id"])
                        temp_org_unit["geo_json"] = geojson_queryset(shape_queryset, geometry_field="simplified_geom")
                    org_units.append(temp_org_unit)
                return Response({"orgUnits": org_units})
            if as_location:
                limit = int(limit)
                paginator = Paginator(queryset, limit)
                page = paginator.page(1)
                org_units = []

                org_units_ids = (item.id for item in page.object_list)
                org_units_for_geojson = OrgUnit.objects.filter(id__in=org_units_ids).only("id", "simplified_geom")
                geo_json = geojson_queryset(org_units_for_geojson, geometry_field="simplified_geom")

                for unit in page.object_list:
                    temp_org_unit = unit.as_location(with_parents=request.GET.get("withParents", None))
                    unit_geo_json = next((item for item in geo_json["features"] if item["id"] == unit.id), None)
                    temp_org_unit["geo_json"] = (
                        {
                            "type": "FeatureCollection",
                            "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
                            "features": [unit_geo_json],
                        }
                        if unit_geo_json
                        else None
                    )
                    org_units.append(temp_org_unit)

                return Response(org_units)
            queryset = queryset.select_related("org_unit_type")
            return Response({"orgUnits": [unit.as_dict_for_mobile() for unit in queryset]})
        if gpkg_format:
            user_account_name = profile.account.name if profile else ""
            environment = settings.ENVIRONMENT
            filename = "org_units"
            filename = "{}-{}-{}-{}".format(
                environment, user_account_name, filename, strftime("%Y-%m-%d-%H-%M", gmtime())
            )
            return self.list_to_gpkg(queryset, filename)
        # When filtering the org units by group, the values_list will return the groups also filtered.
        #  In order to get the all groups independently of filters, we should get the groups
        # based on the org_unit FK.

        org_ids = queryset.order_by("pk").values_list("pk", flat=True)
        groups = Group.objects.filter(org_units__id__in=set(org_ids)).only("id", "name").distinct("id")

        columns = [
            {"title": "ID", "translated_title": gettext_lazy("ID"), "width": 10},
            {"title": "Nom", "translated_title": gettext_lazy("Name"), "width": 25},
            {"title": "Type", "translated_title": gettext_lazy("Type"), "width": 15},
            {"title": "Latitude", "translated_title": gettext_lazy("Latitude"), "width": 15},
            {"title": "Longitude", "translated_title": gettext_lazy("Longitude"), "width": 15},
            {"title": "Code", "translated_title": gettext_lazy("Code"), "width": 15},
            {"title": "Date d'ouverture", "translated_title": gettext_lazy("Opening date"), "width": 20},
            {"title": "Date de fermeture", "translated_title": gettext_lazy("Closing date"), "width": 20},
            {"title": "Date de création", "translated_title": gettext_lazy("Creation date"), "width": 20},
            {"title": "Date de modification", "translated_title": gettext_lazy("Modification date"), "width": 20},
            {"title": "Créé par", "translated_title": gettext_lazy("Created by"), "width": 20},
            {"title": "Source", "translated_title": gettext_lazy("Source"), "width": 20},
            {"title": "Validé", "translated_title": gettext_lazy("Validation status"), "width": 15},
            {"title": "Référence externe", "translated_title": gettext_lazy("External reference"), "width": 17},
            {"title": "parent 1", "translated_title": gettext_lazy("Parent 1"), "width": 20},
            {"title": "parent 2", "translated_title": gettext_lazy("Parent 2"), "width": 20},
            {"title": "parent 3", "translated_title": gettext_lazy("Parent 3"), "width": 20},
            {"title": "parent 4", "translated_title": gettext_lazy("Parent 4"), "width": 20},
            {"title": "Ref Ext parent 1", "translated_title": gettext_lazy("Parent 1 external reference"), "width": 20},
            {"title": "Ref Ext parent 2", "translated_title": gettext_lazy("Parent 2 external reference"), "width": 20},
            {"title": "Ref Ext parent 3", "translated_title": gettext_lazy("Parent 3 external reference"), "width": 20},
            {"title": "Ref Ext parent 4", "translated_title": gettext_lazy("Parent 4 external reference"), "width": 20},
        ]
        counts_by_forms = []
        for frm in forms:
            columns.append(
                {
                    "title": "Total de soumissions " + frm.name,
                    "translated_title": format_lazy(gettext_lazy("Total submissions {form_name}"), form_name=frm.name),
                    "width": 15,
                }
            )
            counts_by_forms.append("form_" + str(frm.id) + "_instances")
        columns.append(
            {"title": "Total de soumissions", "translated_title": gettext_lazy("Total submissions"), "width": 15}
        )

        for group in groups:
            # a set: each row looks up its org unit in every group
            group.org_units__ids = set(group.org_units.values_list("id", flat=True))
            columns.append({"title": group.name, "width": 20})

        columns = translate_export_columns(columns, request.GET.get("lang"))

        parent_field_names = ["parent__" * i + "name" for i in range(1, 5)]
        parent_source_ref_name = ["parent__" * i + "source_ref" for i in range(1, 5)]
        parent_field_ids = ["parent__" * i + "id" for i in range(1, 5)]

        queryset = queryset.values(
            "id",
            "name",
            "org_unit_type__name",
            "version__data_source__name",
            "validation_status",
            "source_ref",
            "created_at",
            "updated_at",
            "creator__username",
            "creator__first_name",
            "creator__last_name",
            "location",
            *parent_field_names,
            *parent_source_ref_name,
            *parent_field_ids,
            *counts_by_forms,
            "instances_count",
            "opening_date",
            "closed_date",
            "code",
        )

        user_account_name = profile.account.name if profile else ""
        environment = settings.ENVIRONMENT
        filename = "org_units"
        filename = "{}-{}-{}-{}".format(environment, user_account_name, filename, strftime("%Y-%m-%d-%H-%M", gmtime()))

        def get_row(org_unit, **kwargs):
            location = org_unit.get("location", None)
            creator = get_creator_name(
                None,
                org_unit.get("creator__username", None),
                org_unit.get("creator__first_name", None),
                org_unit.get("creator__last_name", None),
            )
            source_ref = org_unit.get("source_ref") if org_unit.get("source_ref") else f"iaso:{org_unit.get('id')}"

            parents_source_ref = [
                get_org_unit_parents_ref(field_name, org_unit, parent_source_ref_name, parent_field_ids)
                for field_name in parent_source_ref_name
            ]

            code = org_unit.get("code") if org_unit.get("code") != "" else None

            org_unit_values = [
                org_unit.get("id"),
                org_unit.get("name"),
                org_unit.get("org_unit_type__name"),
                location.y if location else None,
                location.x if location else None,
                code,
                (
                    org_unit.get("opening_date").strftime("%Y-%m-%d")
                    if org_unit.get("opening_date") is not None
                    else None
                ),
                org_unit.get("closed_date").strftime("%Y-%m-%d") if org_unit.get("closed_date") else None,
                org_unit.get("created_at").strftime("%Y-%m-%d %H:%M"),
                org_unit.get("updated_at").strftime("%Y-%m-%d %H:%M"),
                creator,
                org_unit.get("version__data_source__name"),
                org_unit.get("validation_status"),
                source_ref,
                *[org_unit.get(field_name) for field_name in parent_field_names],
                *parents_source_ref,
                *[org_unit.get(count_field_name) for count_field_name in counts_by_forms],
                org_unit.get("instances_count"),
                *[int(org_unit.get("id") in group.org_units__ids) for group in groups],
            ]
            return org_unit_values

        if xlsx_format:
            filename = filename + ".xlsx"
            response = HttpResponse(
                generate_xlsx("Forms", columns, queryset, get_row),
                content_type=CONTENT_TYPE_XLSX,
            )
        if csv_format:
            response = StreamingHttpResponse(
                streaming_content=(iter_items(queryset, Echo(), columns, get_row)), content_type=CONTENT_TYPE_CSV
            )
            filename = filename + ".csv"
        response["Content-Disposition"] = f"attachment; filename={filename}"
        return response

    def list_to_gpkg(self, queryset, filename):
        response = HttpResponse(org_units_to_gpkg_bytes(queryset), content_type="application/octet-stream")
        filename = f"{filename}.gpkg"
        response["Content-Disposition"] = f"attachment; filename={filename}"

        return response

    def validate_parquet_request(self, request, order):
        """Returns an error response if the request can't be served as a parquet export, None otherwise.

        Only looks at the request, so it can be called before building the (potentially expensive) queryset.
        """
        # validate no unsupported/extra params is passed
        allowed_params = {"parquet", "order", "searches", "extra_fields"}
        received_params = set(request.GET.keys())

        unknown = received_params - allowed_params
        if unknown:
            return JsonResponse(
                {
                    "error": f"Unsupported query parameters for parquet exports: {', '.join(unknown)}. Allowed parameters {', '.join(sorted(allowed_params))}"
                },
                status=status.HTTP_409_CONFLICT,
            )

        extra_fields = [x for x in request.GET.get("extra_fields", "").split(",") if x]

        possible_extra_fields = [
            "geom_geojson",
            "location_geojson",
            "simplified_geom_geojson",
            "biggest_polygon_geojson",
            "groups_exploded",
            "groups_exploded_code",
            "groups_json",
            ":all",
        ]

        unknown_extra_fields = set(extra_fields) - set(possible_extra_fields)

        if unknown_extra_fields:
            return JsonResponse(
                {
                    "error": f"Unknown extra_fields for parquet exports: {', '.join(unknown_extra_fields)}, only supported {', '.join(possible_extra_fields)}."
                },
                status=status.HTTP_409_CONFLICT,
            )

        if any(field.lstrip("-") == "instances_count" for field in order):
            # the instances aren't counted for the parquet export (too expensive on all the org units)
            return JsonResponse(
                {"error": "Ordering by instances_count is not supported for parquet exports"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if len(json.loads(request.GET.get("searches", "[]"))) > 1:
            # the searches are combined with a union, which the parquet export can't annotate
            return JsonResponse(
                {"error": "Multiple searches are not supported for parquet exports"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return None

    def anwser_with_parquet_file(self, request, queryset, profile):
        user_account_name = profile.account.name if profile else ""
        environment = settings.ENVIRONMENT
        filename = "org_units"
        filename = "{}-{}-{}-{}".format(environment, user_account_name, filename, strftime("%Y-%m-%d-%H-%M", gmtime()))
        extra_fields = [x for x in request.GET.get("extra_fields", "").split(",") if x]

        try:
            export_queryset = parquet.build_pyramid_queryset(queryset, extra_fields)
        except ValueError as e:
            return JsonResponse({"error": str(e)}, status=status.HTTP_409_CONFLICT)

        tmp = tempfile.NamedTemporaryFile(suffix=".parquet", delete=False)  # noqa: SIM115
        parquet.export_django_query_to_parquet_via_duckdb(export_queryset, tmp.name)

        response = CleaningFileResponse(tmp.name, as_attachment=True, filename=filename + ".parquet")
        # for the download progress in the UI: Content-Length is removed when the response is gzipped
        response["X-File-Size"] = os.path.getsize(tmp.name)
        return response

    @action(methods=["GET"], detail=False)
    def treesearch(self, request, **kwargs):
        """
        TODO: delete this route when it's been replaced by `OrgUnitTreeViewSet`.
        """
        queryset = self.get_queryset().order_by("name")
        params = request.GET
        parent_id = params.get("parent_id")
        validation_statuses = params.get("validation_status")
        roots_for_user = params.get("rootsForUser", None)
        source = params.get("source", None)
        version = params.get("version", None)
        ignore_empty_names = params.get("ignoreEmptyNames", False)
        default_version = params.get("defaultVersion", None)
        profile = request.user.iaso_profile if not request.user.is_anonymous else None

        if source:
            source = DataSource.objects.get(id=source)
            if source.default_version:
                queryset = queryset.filter(version=source.default_version)
            else:
                queryset = queryset.filter(version__data_source_id=source)

        if version:
            queryset = queryset.filter(version=version)

        if default_version == "true" and profile is not None:
            queryset = queryset.filter(version=profile.account.default_version)

        if roots_for_user:
            org_unit_for_profile = request.user.iaso_profile.org_units.only("id")
            if org_unit_for_profile and not request.user.is_superuser:
                queryset = queryset.filter(id__in=org_unit_for_profile)
            else:
                queryset = queryset.filter(parent__isnull=True)

        if parent_id:
            get_object_or_404(self.get_queryset().only("id"), id=parent_id)
            queryset = queryset.filter(parent=parent_id)

        if validation_statuses != "all":
            validation_statuses_list = validation_statuses.split(",")
            queryset = queryset.filter(validation_status__in=validation_statuses_list)
        if ignore_empty_names:
            queryset = queryset.filter(~Q(name=""))

        queryset = queryset.only("id", "name", "validation_status", "version", "org_unit_type", "parent")
        queryset = queryset.annotate(children_count=Count("orgunit__id"))
        org_units = OrgUnitTreeSearchSerializer(queryset, many=True).data
        response = Response({"orgunits": org_units})
        return response

    def partial_update(self, request, pk=None):
        errors = []
        org_unit = get_object_or_404(self.get_queryset(), id=pk)
        profile = request.user.iaso_profile
        can_edit_shape = profile.account.feature_flags.filter(code="ALLOW_SHAPE_EDITION").exists()

        self.check_object_permissions(request, org_unit)

        if org_unit.org_unit_type and not profile.has_org_unit_write_permission(org_unit.org_unit_type.pk):
            errors.append(
                {
                    "errorKey": "org_unit_type_id",
                    "errorMessage": _("You cannot create or edit an Org unit of this type"),
                }
            )

        original_copy = deepcopy(org_unit)

        if org_unit_name := request.data.get("name"):
            org_unit.name = org_unit_name.strip()
        if "source_ref" in request.data:
            org_unit.source_ref = request.data["source_ref"]
        if "short_name" in request.data:
            org_unit.short_name = request.data["short_name"]
        if "source" in request.data:
            org_unit.source = request.data["source"]
        if "validation_status" in request.data:
            validation_status = request.data["validation_status"]
            # TODO: this should come from , OrgUnit.VALIDATION_STATUS_CHOICES
            valid_validations_status = ["NEW", "VALID", "REJECTED", "CLOSED"]

            org_unit.validation_status = validation_status

            if validation_status not in valid_validations_status:
                errors.append(
                    {
                        "errorKey": "validation_status",
                        "errorMessage": _("Invalid validation status : {validation_status}").format(
                            validation_status=validation_status
                        ),
                    }
                )

        if "code" in request.data:
            # Warning: this could cause an error with the model constraint when saving below
            org_unit.code = request.data["code"]

        if "geom" in request.data:
            parsed = parse_geom(request.data["geom"])
            if not parsed.is_valid:
                errors.append({"errorKey": "geom", "errorMessage": _("Can't parse geom")})
            elif parsed.geom is None:
                # Empty value clears the shape; keep geom and simplified geom consistent.
                org_unit.geom = None
                org_unit.simplified_geom = None
            else:
                try:
                    # Keep geom and simplified geom consistent.
                    org_unit.geom = parsed.geom
                    org_unit.simplified_geom = simplify_geom(parsed.geom)
                except Exception:
                    errors.append({"errorKey": "geom", "errorMessage": _("Can't parse geom")})
        elif "simplified_geom" in request.data:
            # Parse and validate; an empty value clears the geometry (parsed to None).
            parsed = parse_geom(request.data["simplified_geom"])
            if parsed.is_valid:
                org_unit.simplified_geom = parsed.geom
            else:
                errors.append({"errorKey": "simplified_geom", "errorMessage": _("Can't parse simplified_geom")})

        geo_json = request.data.get("geo_json")
        if geo_json and can_edit_shape:
            try:
                geometry = geo_json["features"][0]["geometry"] if geo_json else None
                coordinates = geometry["coordinates"] if geometry else None
                if coordinates:
                    multi_polygon = MultiPolygon(*[Polygon(*coord) for coord in coordinates])
                    # Keep geom and simplified geom consistent.
                    org_unit.geom = multi_polygon
                    org_unit.simplified_geom = simplify_geom(multi_polygon)
            except Exception:
                errors.append({"errorKey": "geo_json", "errorMessage": _("Can't parse geo_json")})

        if "catchment" in request.data:
            catchment = request.data["catchment"]
            try:
                if (
                    catchment
                    and catchment["features"][0]["geometry"]
                    and catchment["features"][0]["geometry"]["coordinates"]
                ):
                    org_unit.catchment = MultiPolygon(
                        *[Polygon(*coord) for coord in catchment["features"][0]["geometry"]["coordinates"]]
                    )
                else:
                    org_unit.catchment = None
            except Exception:
                errors.append({"errorKey": "catchment", "errorMessage": _("Can't parse catchment")})

        if "latitude" in request.data and "longitude" in request.data:
            latitude = request.data["latitude"]
            longitude = request.data["longitude"]
            altitude = request.data["altitude"]
            if latitude is not None and longitude is not None:
                org_unit.location = Point(x=longitude, y=latitude, z=altitude, srid=4326)
            else:
                org_unit.location = None

        # doing reassignment below to avoid a test fail. Assigning a default value doesn't prevent the test to fail
        if "aliases" in request.data:
            aliases = request.data.get("aliases")
            if aliases is None:
                aliases = []
            org_unit.aliases = list(filter(lambda x: x != "", aliases))

        if "org_unit_type_id" in request.data:
            org_unit_type_id = request.data["org_unit_type_id"]
            org_unit_type = get_object_or_404(organization_org_unit_types(profile), id=org_unit_type_id)
            org_unit.org_unit_type = org_unit_type

        if "reference_instance_id" in request.data and "reference_instance_action" in request.data:
            instance = get_object_or_404(Instance, pk=request.data["reference_instance_id"], org_unit=org_unit)
            if request.data["reference_instance_action"] == Instance.REFERENCE_FLAG_CODE:
                try:
                    instance.flag_reference_instance(org_unit)
                except ValidationError as e:
                    errors.append(
                        {
                            "errorKey": "reference_instances",
                            "errorMessage": e.messages[0],
                        }
                    )
            elif request.data["reference_instance_action"] == Instance.REFERENCE_UNFLAG_CODE:
                instance.unflag_reference_instance(org_unit)

        if "parent_id" in request.data:
            parent_id = request.data["parent_id"]
            if parent_id != org_unit.parent_id:
                # This check is a fix for when a user is restricted to certain org units hierarchy.
                # When a user want to modify his "root" orgunit, the parent_id is included by the frontend even if
                # not modified (the field is not present but the front send all fields)
                #  Since the can't access the parent it 404ed
                if parent_id:
                    parent_org_unit = get_object_or_404(self.get_queryset(), id=parent_id)
                    # The path of the new parent contains the org unit if it is the org unit or one of its descendants
                    if str(org_unit.pk) in (parent_org_unit.path or []):
                        errors.append(
                            {
                                "errorKey": "parent_id",
                                "errorMessage": _("An org unit cannot be moved under itself or one of its descendants"),
                            }
                        )
                    else:
                        org_unit.parent = parent_org_unit
                else:
                    # User that are restricted to parts of the hierarchy cannot create root orgunit
                    if profile.org_units.all():
                        errors.append(
                            {
                                "errorKey": "parent_id",
                                "errorMessage": _("You cannot create an Org Unit without a parent"),
                            }
                        )
                    org_unit.parent = None

        new_groups = None
        if "groups" in request.data:
            new_groups = []
            groups = request.data["groups"]
            current_groups_ids = list(org_unit.groups.all().values_list("id", flat=True))
            for group_id in groups:
                temp_group = get_object_or_404(Group, id=group_id)
                #  fix bug where if an org unit was already in a group it failed
                if group_id not in current_groups_ids and (
                    temp_group.source_version and temp_group.source_version != org_unit.version
                ):
                    errors.append({"errorKey": "groups", "errorMessage": _("Group must be in the same source version")})
                    continue
                new_groups.append(temp_group)

        if "default_image_id" in request.data:
            default_image_id = request.data["default_image_id"]
            if default_image_id is not None:
                try:
                    default_image = InstanceFile.objects.get(id=default_image_id)
                    org_unit.default_image = default_image
                except InstanceFile.DoesNotExist:
                    errors.append(
                        {
                            "errorKey": "default_image",
                            "errorMessage": _("InstanceFile with id {} does not exist").format(default_image_id),
                        }
                    )
            else:
                org_unit.default_image = None
        if "opening_date" in request.data:
            org_unit.opening_date = self.get_date(request.data.get("opening_date"))
        if "closed_date" in request.data:
            org_unit.closed_date = self.get_date(request.data.get("closed_date"))

        if not errors:
            try:
                org_unit.save()
                if new_groups is not None:
                    org_unit.groups.set(new_groups)

                audit_models.log_modification(
                    original_copy, org_unit, source=audit_models.ORG_UNIT_API, user=request.user
                )

                requested_fields = request.query_params.get("fields")
                if requested_fields:
                    serializer = OrgUnitSearchSerializer(
                        org_unit, fields=requested_fields.split(","), context={"request": request}
                    )
                    return Response(serializer.data)

                res = org_unit.as_dict_with_parents()
                res["geo_json"] = None
                res["catchment"] = None

                if org_unit.geom or org_unit.simplified_geom or org_unit.catchment:
                    geo_queryset = self.get_queryset().filter(id=org_unit.id)

                    if can_edit_shape and org_unit.geom:
                        res["geo_json"] = geojson_queryset(geo_queryset, geometry_field="geom")
                    elif org_unit.simplified_geom:
                        res["geo_json"] = geojson_queryset(geo_queryset, geometry_field="simplified_geom")

                    if org_unit.catchment:
                        res["catchment"] = geojson_queryset(geo_queryset, geometry_field="catchment")

                res["reference_instances"] = org_unit.get_reference_instances_details_for_api(request.user)
                return Response(res)
            except IntegrityError:
                errors.append(
                    {
                        "errorKey": "code",
                        "errorMessage": _(
                            "Another valid OrgUnit already exists with the code '{}' in this version"
                        ).format(request.data["code"]),
                    }
                )

        return Response(errors, status=400)

    def get_date(self, date: str) -> Union[datetime.date, None]:
        date_input_formats = ["%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d"]
        for date_input_format in date_input_formats:
            try:
                return datetime.strptime(date, date_input_format).replace(tzinfo=timezone.utc).date()
            except (ValueError, TypeError):
                pass
        return None

    @action(
        detail=False, methods=["POST"], permission_classes=[permissions.IsAuthenticated, HasCreateOrgUnitPermission]
    )
    def create_org_unit(self, request):
        """This endpoint is used by the React frontend"""
        errors = []
        org_unit = OrgUnit()

        profile = request.user.iaso_profile
        if request.user:
            org_unit.creator = request.user

        name = request.data.get("name")
        if name:
            name = name.strip()
        else:
            errors.append({"errorKey": "name", "errorMessage": _("Org unit name is required")})

        org_unit.name = name

        version_id = request.data.get("version_id", None)
        if version_id:
            authorized_ids = list(
                SourceVersion.objects.filter(data_source__projects__account=profile.account).values_list(
                    "id", flat=True
                )
            )
            if version_id in authorized_ids:
                org_unit.version_id = version_id
            else:
                errors.append(
                    {
                        "errorKey": "version_id",
                        "errorMessage": _("Unauthorized version id")
                        + ": "
                        + str(version_id)
                        + " | authorized ones are "
                        + str(authorized_ids),
                    }
                )
        else:
            org_unit.version = profile.account.default_version

        if org_unit.version.data_source.read_only:
            errors.append(
                {"errorKey": "name", "errorMessage": "Creation of org unit not authorized on read only data source"}
            )

        source_ref = request.data.get("source_ref", None)
        org_unit.source_ref = source_ref

        org_unit.short_name = request.data.get("short_name", "")
        org_unit.source = request.data.get("source", "")
        org_unit.code = request.data.get("code", "")  # This could raise an IntegrityError if not unique

        opening_date = request.data.get("opening_date", None)
        closed_date = request.data.get("closed_date", None)

        if opening_date:
            org_unit.opening_date = datetime.strptime(opening_date, "%d-%m-%Y").replace(tzinfo=timezone.utc).date()

        if closed_date:
            org_unit.closed_date = datetime.strptime(closed_date, "%d-%m-%Y").replace(tzinfo=timezone.utc).date()
            if org_unit.opening_date > org_unit.closed_date:
                errors.append(
                    {"errorKey": "closed_date", "errorMessage": _("Opening date must be anterior to closed date")}
                )

        validation_status = request.data.get("validation_status", None)
        if validation_status is None:
            org_unit.validation_status = OrgUnit.VALIDATION_NEW
        else:
            org_unit.validation_status = validation_status

        reference_instance_id = request.data.get("reference_instance_id", None)

        parent_id = request.data.get("parent_id", None)
        groups = request.data.get("groups", [])

        org_unit.aliases = list(filter(lambda x: x != "", request.data.get("aliases", [])))

        parsed = parse_geom(request.data.get("geom"))
        if not parsed.is_valid:
            errors.append({"errorKey": "geom", "errorMessage": _("Can't parse geom")})
        elif parsed.geom is not None:
            try:
                org_unit.geom = parsed.geom
                org_unit.simplified_geom = simplify_geom(parsed.geom)
            except Exception:
                errors.append({"errorKey": "geom", "errorMessage": _("Can't parse geom")})

        latitude = request.data.get("latitude")
        longitude = request.data.get("longitude")
        altitude = request.data.get("altitude", 0)
        if latitude and longitude:
            org_unit.location = Point(x=longitude, y=latitude, z=altitude, srid=4326)

        org_unit_type_id = request.data.get("org_unit_type_id", None)

        if not org_unit_type_id:
            errors.append({"errorKey": "org_unit_type_id", "errorMessage": _("Org unit type is required")})

        if not profile.has_org_unit_write_permission(org_unit_type_id):
            errors.append(
                {
                    "errorKey": "org_unit_type_id",
                    "errorMessage": _("You cannot create or edit an Org unit of this type"),
                }
            )

        if parent_id:
            parent_org_unit = get_object_or_404(self.get_queryset(), id=parent_id)
            if org_unit.version_id != parent_org_unit.version_id:
                errors.append({"errorKey": "parent_id", "errorMessage": _("Parent is not in the same version")})
            org_unit.parent = parent_org_unit
        else:
            # User that are restricted to parts of the hierarchy cannot create root orgunit
            if profile.org_units.all():
                errors.append(
                    {"errorKey": "parent_id", "errorMessage": _("You cannot create an Org Unit without a parent")}
                )

        new_groups = []
        for group in groups:
            temp_group = get_object_or_404(Group, id=group)

            if temp_group.source_version != org_unit.version:
                errors.append({"errorKey": "groups", "errorMessage": _("Group must be in the same source version")})
                continue
            new_groups.append(temp_group)

        if errors:
            return Response(errors, status=400)

        org_unit_type = get_object_or_404(organization_org_unit_types(profile), id=org_unit_type_id)
        org_unit.org_unit_type = org_unit_type

        try:
            org_unit.save()
        except IntegrityError:
            errors.append(
                {
                    "errorKey": "code",
                    "errorMessage": _("Another valid OrgUnit already exists with the code '{}' in this version").format(
                        org_unit.code
                    ),
                }
            )
            return Response(errors, status=400)

        org_unit.groups.set(new_groups)

        if reference_instance_id and org_unit_type:
            instance = Instance.objects.get(pk=reference_instance_id)
            instance.flag_reference_instance(org_unit)

        audit_models.log_modification(None, org_unit, source=audit_models.ORG_UNIT_API, user=request.user)

        res = org_unit.as_dict_with_parents()
        return Response(res)

    @safe_api_import("orgUnit")
    def create(self, _, request):
        """This endpoint is used by mobile app"""
        try:
            new_org_units = import_org_units(request.data, request.user, request.query_params.get("app_id"))
        except Project.DoesNotExist as e:
            raise Http404 from e
        return Response([org_unit.as_dict() for org_unit in new_org_units])

    def retrieve(self, request, pk=None):
        prefetch_args = ["reference_instances", "org_unit_type__sub_unit_types", "groups"]
        related_args = ["parent", "org_unit_type", "version__data_source__credentials"]

        org_unit: OrgUnit = get_object_or_404(
            self.get_queryset().select_related(*related_args).prefetch_related(*prefetch_args),
            pk=pk,
        )
        # Count instances for the Org unit and its descendants. For a high-level org unit (e.g. a
        # country) this walks essentially the whole account's org unit tree and can take seconds, so
        # mirror the `fields=` opt-in already used by list(): only compute it when explicitly asked
        # for. `fields` absent keeps the historical (expensive) default, for callers that don't send
        # it (e.g. the mobile app).
        requested_fields = request.query_params.get("fields")
        if is_field_referenced("instances_count", requested_fields, []):
            org_unit.instances_count = org_unit.descendants().aggregate(Count("instance"))["instance__count"]

        self.check_object_permissions(request, org_unit)

        # Fetch all ancestors in a single query to avoid N+1 problems.
        ancestors = list(org_unit.ancestors().select_related(*related_args).prefetch_related(*prefetch_args))
        ancestors_dict = {ancestor.id: ancestor for ancestor in ancestors}
        org_unit._prefetched_ancestors = ancestors_dict

        res = org_unit.as_dict_with_parents(light=False, light_parents=False)

        # Had first geojson of parent, so we can add it to map. Caution: we stop after the first
        ancestor = org_unit.parent
        ancestor_dict = res["parent"]
        while ancestor:
            if ancestor.simplified_geom:
                geo_queryset = self.get_queryset().filter(id=ancestor.id)
                ancestor_dict["geo_json"] = geojson_queryset(geo_queryset, geometry_field="simplified_geom")
                break
            ancestor = ancestors_dict.get(ancestor.parent_id) if ancestor.parent_id else None
            ancestor_dict = ancestor_dict["parent"]

        res["geo_json"] = None
        res["catchment"] = None

        # `or org_unit.catchment is not None` (rather than plain truthiness): `MultiPolygonField`
        # values are `GeometryCollection`s, which define `__len__`, so a non-null but empty
        # MultiPolygon is falsy -- using truthiness here would skip this whole block (and so skip
        # serializing that empty catchment below) even when it's the only populated geometry field.
        if org_unit.geom or org_unit.simplified_geom or org_unit.catchment is not None:
            can_edit_shape = False
            if request.user.is_authenticated:
                can_edit_shape = request.user.iaso_profile.account.feature_flags.filter(
                    code="ALLOW_SHAPE_EDITION"
                ).exists()

            geo_queryset = self.get_queryset().filter(id=org_unit.id)

            if can_edit_shape and org_unit.geom:
                res["geo_json"] = geojson_queryset(geo_queryset, geometry_field="geom")
            elif org_unit.simplified_geom:
                res["geo_json"] = geojson_queryset(geo_queryset, geometry_field="simplified_geom")

            # Catchment geometry serialization can be expensive (large polygon) and, like
            # instances_count above, isn't always needed by the caller -- skip it unless asked for.
            # `is not None` (not truthiness): an empty MultiPolygon is falsy but still a real,
            # explicitly-requestable value -- see the comment above on the outer `if`.
            if is_field_referenced("catchment", requested_fields, []) and org_unit.catchment is not None:
                res["catchment"] = geojson_queryset(geo_queryset, geometry_field="catchment")

        res["reference_instances"] = org_unit.get_reference_instances_details_for_api(request.user)

        # `fields=` also trims the response to just the requested top-level keys (in addition to
        # skipping the `instances_count`/`catchment` computations above when they're not among
        # them). This is a response-shaping step only: every value above is still computed/fetched
        # unconditionally (prefetch_related/select_related, ancestors, geo_json, reference_instances)
        # regardless of `fields` -- only the two known-expensive computations are actually skipped,
        # and only the returned dict is narrowed here. `:all` (same sentinel as elsewhere, e.g.
        # /api/group_sets/) opts back into the full response.
        if requested_fields:
            wanted_fields = set(requested_fields.split(","))
            if ":all" not in wanted_fields:
                res = {key: value for key, value in res.items() if key in wanted_fields}

        return Response(res)
