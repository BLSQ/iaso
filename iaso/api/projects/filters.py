import django_filters

from django.db.models import Q

from iaso.models import Project


class ProjectsFilter(django_filters.rest_framework.FilterSet):
    app_id = django_filters.CharFilter(field_name="app_id", lookup_expr="exact")
    search = django_filters.CharFilter(method="filter_search", label="Search by project name or app ID")

    class Meta:
        model = Project
        fields = []

    def filter_search(self, queryset, _name, value):
        return queryset.filter(Q(name__icontains=value) | Q(app_id__icontains=value))
