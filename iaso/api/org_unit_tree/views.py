import django_filters

from django.db.models import Count, Q, QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import filters, permissions, serializers, viewsets
from rest_framework.decorators import action

from iaso.api.org_unit_tree.filters import OrgUnitTreeFilter
from iaso.api.org_unit_tree.pagination import OrgUnitTreePagination
from iaso.api.org_unit_tree.serializers import OrgUnitTreeSerializer
from iaso.api.permission_checks import AuthenticationEnforcedPermission
from iaso.models import OrgUnit


class OrgUnitTreeQuerystringSerializer(serializers.Serializer):
    force_full_tree = serializers.BooleanField(required=False)
    parent_id = serializers.IntegerField(required=False)
    validation_status = serializers.MultipleChoiceField(choices=OrgUnit.VALIDATION_STATUS_CHOICES)


@extend_schema(tags=["Org units"])
class OrgUnitTreeViewSet(viewsets.ModelViewSet):
    """
    This viewset is a bit unusual because it serves two purposes:

    1. explore the OrgUnit tree level by level (list view)
    2. search the OrgUnit tree with the same parameters (search view)
    """

    filter_backends = [filters.OrderingFilter, django_filters.rest_framework.DjangoFilterBackend]
    filterset_class = OrgUnitTreeFilter
    http_method_names = ["get", "options", "head", "trace"]
    ordering_fields = ["id", "name"]
    pagination_class = None  # Since results are displayed level by level, results are not paginated in the list view.
    permission_classes = [AuthenticationEnforcedPermission, permissions.AllowAny]
    serializer_class = OrgUnitTreeSerializer

    def get_queryset(self):
        """
        The filtering logic is splitted between `get_queryset()` and `OrgUnitTreeFilter`.
        I wish it was simpler but the filtering logic is quite complex.
        """
        querystring = OrgUnitTreeQuerystringSerializer(data=self.request.query_params)
        querystring.is_valid(raise_exception=True)
        force_full_tree = querystring.validated_data.get("force_full_tree")
        parent_id = querystring.validated_data.get("parent_id")
        validation_status = querystring.validated_data.get("validation_status", set())

        qs = self.get_scoped_queryset(force_full_tree)

        display_root_level = not parent_id

        if display_root_level and self.action == "list":
            qs = self.filter_root_level(qs, force_full_tree)

        qs = qs.only("id", "name", "validation_status", "version", "org_unit_type", "parent")
        qs = qs.order_by("name")
        qs = qs.select_related("org_unit_type", "parent__org_unit_type")

        if validation_status == {OrgUnit.VALIDATION_VALID}:
            exclude_filter = ~Q(orgunit__validation_status__in=[OrgUnit.VALIDATION_REJECTED, OrgUnit.VALIDATION_NEW])
            children_count = Count("orgunit", filter=exclude_filter)
        else:
            children_count = Count("orgunit")
        qs = qs.annotate(children_count=children_count)

        return qs

    def get_scoped_queryset(self, force_full_tree: bool) -> QuerySet:
        """The org units the request can see"""
        user = self.request.user
        if user.is_anonymous:
            return OrgUnit.objects.all()
        if user.is_superuser or force_full_tree:
            qs = OrgUnit.objects.filter(version__data_source__projects__account=user.iaso_profile.account)
            qs = qs.select_related("version__data_source")
            return qs.prefetch_related("version__data_source__projects__account")
        return OrgUnit.objects.filter_for_user(user)

    def filter_root_level(self, qs: QuerySet, force_full_tree: bool) -> QuerySet:
        """The first level of the tree"""
        user = self.request.user
        force_full_tree = force_full_tree or user.is_superuser
        if not force_full_tree and user.is_authenticated and user.iaso_profile.org_units.exists():
            # Root level of the tree for this user (the user may be restricted to a subpart of the tree).
            return qs.filter(id__in=user.iaso_profile.org_units.all())
        return qs.filter(parent__isnull=True)

    @action(detail=False, methods=["get"])
    def search(self, request):
        """
        Search the OrgUnit tree.

        ```
        /api/orgunits/tree/search/?search=congo&page=2&limit=10
        ```
        """
        org_units = self.get_queryset()
        filtered_org_units = self.filter_queryset(org_units)
        paginator = OrgUnitTreePagination()
        paginated_org_units = paginator.paginate_queryset(filtered_org_units, request)
        serializer = OrgUnitTreeSerializer(paginated_org_units, many=True, context={"request": request})
        return paginator.get_paginated_response(serializer.data)
