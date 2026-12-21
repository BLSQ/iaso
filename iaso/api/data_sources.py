import json
import logging

import dhis2
import requests

from django.db.models import Count, Exists, IntegerField, OuterRef, Prefetch, Subquery
from django.db.models.functions import Coalesce
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from dynamic_fields.serializer import DynamicFieldsModelSerializerBackwardCompatible
from iaso.dhis2.client import DHIS2_CHECK_TIMEOUT, public_http_get
from iaso.dhis2.url_safety import Dhis2UrlRejected, assert_public_dhis2_url
from iaso.models import DataSource, ExternalCredentials, OrgUnit, SourceVersion
from iaso.permissions.core_permissions import (
    CORE_LINKS_PERMISSION,
    CORE_MAPPINGS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION,
    CORE_ORG_UNITS_READ_PERMISSION,
    CORE_SOURCE_CAN_CHANGE_DEFAULT_VERSION_PERMISSION,
    CORE_SOURCE_PERMISSION,
    CORE_SOURCE_WRITE_PERMISSION,
)

from ..dhis2.url_helper import clean_url
from ..tasks.dhis2_ou_importer import get_api
from ..utils.doc import format_doc
from .common import ModelViewSet
from .common.utils import is_field_referenced


class DataSourceSerializer(DynamicFieldsModelSerializerBackwardCompatible):
    """`?fields=` keeps only the requested keys; without `org_units_count` in it, the version counts are null."""

    credentials = serializers.SerializerMethodField()
    default_version = serializers.SerializerMethodField()
    projects = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()
    versions = serializers.SerializerMethodField()

    class Meta:
        model = DataSource
        fields = [
            "id",
            "name",
            "read_only",
            "credentials",
            "description",
            "created_at",
            "updated_at",
            "default_version",
            "tree_config_status_fields",
            "projects",
            "versions",
            "url",
        ]

    @staticmethod
    def get_credentials(obj: DataSource):
        return obj.credentials.as_dict() if obj.credentials else None

    @staticmethod
    def get_url(obj: DataSource):
        return obj.credentials.url if obj.credentials else None

    @property
    def with_org_units_count(self):
        return self.context.get("with_org_units_count", True)

    def get_versions(self, obj: DataSource):
        return [
            version.as_dict_without_data_source(
                org_units_count=getattr(version, "annotated_org_units_count", None),
                with_org_units_count=self.with_org_units_count,
            )
            for version in obj.versions.all()
        ]

    def get_default_version(self, obj: DataSource):
        if not obj.default_version:
            return None
        return obj.default_version.as_dict_without_data_source(
            org_units_count=getattr(obj, "annotated_org_units_count", None),
            with_org_units_count=self.with_org_units_count,
        )

    @staticmethod
    def get_projects(obj: DataSource):
        return ([v.as_dict() for v in obj.projects.all()],)

    def create(self, validated_data):
        # TO-DO use credentials serializer as https://github.com/BLSQ/iaso/blob/development/iaso/api/forms.py
        credentials = self.context["request"].data.get("credentials", None)
        account = self.context["request"].user.iaso_profile.account
        ds = DataSource(**validated_data, organization=account.organization)
        if credentials:
            new_credentials = ExternalCredentials()
            new_credentials.account = account
            new_credentials.name = credentials["dhis_name"]
            new_credentials.login = credentials["dhis_login"]
            new_credentials.password = credentials["dhis_password"]
            new_credentials.url = clean_url(credentials["dhis_url"])
            new_credentials.save()
            ds.credentials = new_credentials

        ds.save()
        projects = account.project_set.filter(id__in=self.context["request"].data.get("project_ids", []))
        if projects is not None:
            for project in projects:
                ds.projects.add(project)
        return ds

    def update(self, data_source, validated_data):
        request = self.context["request"]

        credentials = request.data.get("credentials")
        account = request.user.iaso_profile.account

        if credentials:
            if data_source.credentials:
                new_credentials = get_object_or_404(ExternalCredentials, pk=data_source.credentials.pk)
            else:
                new_credentials = ExternalCredentials()
                new_credentials.account = account

            new_credentials.name = credentials["dhis_name"]
            new_credentials.login = credentials["dhis_login"]
            if credentials["dhis_password"]:
                new_credentials.password = credentials["dhis_password"]
            if credentials["dhis_url"] != new_credentials.url and not credentials["dhis_password"]:
                # Don't keep old password if we change the dhis2 url so the password can't be ex-filtrated.
                new_credentials.password = ""

            new_credentials.url = clean_url(credentials["dhis_url"])
            new_credentials.save()
            data_source.credentials = new_credentials

        name = validated_data.get("name")
        if name:
            data_source.name = name

        read_only = validated_data.get("read_only")
        if read_only is not None:
            data_source.read_only = read_only

        description = validated_data.get("description")
        if description:
            data_source.description = description

        # TODO: `default_version_id` should be part of the serializer.
        default_version_id = request.data.get("default_version_id")
        if default_version_id:
            source_version = get_object_or_404(data_source.versions, id=default_version_id)

            new_default_version: bool = data_source.default_version_id != source_version.id
            if new_default_version and not request.user.has_perm(
                CORE_SOURCE_CAN_CHANGE_DEFAULT_VERSION_PERMISSION.full_name()
            ):
                raise serializers.ValidationError(
                    "User doesn't have the permission to change the default version of a data source."
                )

            data_source.default_version = source_version
        else:
            data_source.default_version = None

        data_source.save()

        # TODO: `project_ids` should be part of the serializer.
        project_ids = request.data.get("project_ids")
        if project_ids:
            projects = account.project_set.filter(id__in=project_ids)
            if projects:
                # Only the caller's account links change: other accounts' projects using the source keep their link.
                data_source.projects.remove(*data_source.projects.filter(account=account).exclude(id__in=projects))
                data_source.projects.add(*projects)

        return data_source


class TestCredentialSerializer(serializers.Serializer):
    dhis2_url = serializers.CharField()
    dhis2_login = serializers.CharField()
    dhis2_password = serializers.CharField(required=False, allow_blank=True)
    data_source = serializers.PrimaryKeyRelatedField(
        queryset=DataSource.objects.none(), required=False, allow_null=True
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        profile = getattr(user, "iaso_profile", None)
        account = getattr(profile, "account", None)
        if account is not None:
            self.fields["data_source"].queryset = DataSource.objects.filter(projects__account=account).distinct()

    def raise_exception(self, field):
        message = "dhis2InvalideUserOrPasswordError" if field == "dhis2_password" else "dhis2ServerConnectionError"
        raise serializers.ValidationError({field: [message]})

    def test_api(self):
        self.is_valid(raise_exception=True)
        data = self.validated_data

        password = data.get("dhis2_password") or ""
        dhis2_login = data["dhis2_login"]
        requested_url = clean_url(data["dhis2_url"])
        try:
            dhis2_url = assert_public_dhis2_url(requested_url)
        except Dhis2UrlRejected:
            self.raise_exception("dhis2_url")
        dhis2_system_info_api = dhis2_url + "/api/system/info"
        # Since we obviously don't send password to front but may want to test an
        # existing setup, if url is same we reuse the current password
        ds: DataSource = data.get("data_source")
        if not password and ds and ds.credentials and clean_url(ds.credentials.url) == requested_url:
            password = ds.credentials.password

        if not password:
            raise serializers.ValidationError({"dhis2_password": ["dhis2PasswordBlankError"]})

        api = get_api(dhis2_url, dhis2_login, password, follow_redirects=False)

        # check the authentication on the dhis2
        try:
            rep = api.get("system/info", timeout=DHIS2_CHECK_TIMEOUT)
        except dhis2.exceptions.RequestException as err:
            if err.code == 404:
                self.raise_exception("dhis2_url")
            if err.code == 401:
                self.raise_exception("dhis2_password")
            self.raise_exception("dhis2_url")
        except (requests.exceptions.RequestException, Dhis2UrlRejected):
            self.raise_exception("dhis2_url")
        except Exception as err:
            logging.exception(err)
            raise

        # check the url authenticity throught the dhis2 api
        try:
            response = public_http_get(
                dhis2_system_info_api,
                auth=(dhis2_login, password),
                timeout=DHIS2_CHECK_TIMEOUT,
                follow_redirects=False,
            ).json()
            # dependending on the version the field url is not always the same
            if "contextPath" in response:
                if response["contextPath"] != dhis2_url:
                    self.raise_exception("dhis2_url")
            elif "instanceBaseUrl" in response and response["instanceBaseUrl"] != dhis2_url:
                self.raise_exception("dhis2_url")
            # just in case both fields are empty, at least verify that we have a version field
            if "version" not in response:
                self.raise_exception("dhis2_url")

        except (json.decoder.JSONDecodeError, requests.exceptions.RequestException, Dhis2UrlRejected):
            self.raise_exception("dhis2_url")
        return rep


class DataSourcePermission(permissions.BasePermission):
    def has_permission(self, request, view):
        # see permission logic on view
        read_perms = (
            CORE_MAPPINGS_PERMISSION,
            CORE_ORG_UNITS_PERMISSION,
            CORE_ORG_UNITS_READ_PERMISSION,
            CORE_LINKS_PERMISSION,
            CORE_SOURCE_PERMISSION,
        )
        write_perms = (CORE_SOURCE_WRITE_PERMISSION,)

        if (
            request.method in permissions.SAFE_METHODS
            and request.user
            and any(request.user.has_perm(perm.full_name()) for perm in read_perms)
        ):
            return True
        if request.method == "DELETE":
            return False
        return request.user and any(request.user.has_perm(perm.full_name()) for perm in write_perms)


class DataSourceDropdownSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataSource
        fields = ["id", "name", "projects"]
        read_only_fields = ["id", "name", "projects"]


@extend_schema(tags=["Data sources"])
@format_doc(
    CORE_SOURCE_PERMISSION=CORE_SOURCE_PERMISSION,
    CORE_MAPPINGS_PERMISSION=CORE_MAPPINGS_PERMISSION,
    CORE_ORG_UNITS_PERMISSION=CORE_ORG_UNITS_PERMISSION,
    CORE_ORG_UNITS_READ_PERMISSION=CORE_ORG_UNITS_READ_PERMISSION,
    CORE_LINKS_PERMISSION=CORE_LINKS_PERMISSION,
)
class DataSourceViewSet(ModelViewSet):
    """Data source API

    This API is restricted to authenticated users:
    Read permission are restricted to user with at least one of the "{CORE_SOURCE_PERMISSION}",
        "{CORE_MAPPINGS_PERMISSION}","{CORE_ORG_UNITS_PERMISSION}","{CORE_ORG_UNITS_READ_PERMISSION}" and "{CORE_LINKS_PERMISSION}" permissions
    Write permission are restricted to user having the "{CORE_SOURCE_PERMISSION}" permissions.

    GET /api/datasources/
    GET /api/datasources/<id>
    """

    permission_classes = [DataSourcePermission]  # type: ignore

    serializer_class = DataSourceSerializer
    results_key = "sources"
    queryset = DataSource.objects.all()
    http_method_names = ["get", "post", "put", "head", "options", "trace"]

    def get_requested_fields(self):
        if self.action == "dropdown":
            return ",".join(DataSourceDropdownSerializer.Meta.fields)
        return self.request.GET.get("fields")

    def is_field_requested(self, field_name):
        order = self.request.GET.get("order", "name").split(",")
        return is_field_referenced(field_name, self.get_requested_fields(), order)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "with_org_units_count": self.is_field_requested("org_units_count")}

    def get_queryset(self):
        linked_to = self.kwargs.get("linkedTo", None)
        profile = self.request.user.iaso_profile
        order = self.request.GET.get("order", "name").split(",")
        filter_empty_versions = self.request.GET.get("filter_empty_versions", "false").lower() == "true"
        project_ids = self.request.GET.get("project_ids")
        name = self.request.GET.get("name", None)

        account_projects = DataSource.projects.through.objects.filter(
            datasource=OuterRef("pk"), project__account=profile.account
        )
        sources = DataSource.objects.filter(Exists(account_projects))
        sources = self.add_requested_relations(sources)

        if filter_empty_versions:
            sources = sources.filter(Exists(SourceVersion.objects.filter(data_source=OuterRef("pk"))))
        if name:
            sources = sources.filter(name__icontains=name)
        if project_ids:
            linked_projects = DataSource.projects.through.objects.filter(
                datasource=OuterRef("pk"), project__in=project_ids.split(",")
            )
            sources = sources.filter(Exists(linked_projects))
        if linked_to:
            org_unit = OrgUnit.objects.get(pk=linked_to)
            useful_sources = org_unit.source_set.values_list("algorithm_run__version_2__data_source_id", flat=True)
            sources = sources.filter(id__in=useful_sources)
        return sources.order_by(*order)

    def add_requested_relations(self, sources):
        """Joins, prefetches and org unit counts only for the fields in the response."""
        with_org_units_count = self.is_field_requested("org_units_count")

        if self.is_field_requested("credentials") or self.is_field_requested("url"):
            sources = sources.select_related("credentials")
        if self.is_field_requested("projects"):
            sources = sources.prefetch_related("projects")

        if self.is_field_requested("versions"):
            versions = SourceVersion.objects.all()
            if with_org_units_count:
                # Each version is counted once: no join on projects or versions in these queries.
                version_org_units_subquery = (
                    OrgUnit.objects.filter(version=OuterRef("pk")).values("version").annotate(c=Count("id")).values("c")
                )
                versions = versions.annotate(
                    annotated_org_units_count=Coalesce(
                        Subquery(version_org_units_subquery, output_field=IntegerField()), 0
                    )
                )
            sources = sources.prefetch_related(Prefetch("versions", queryset=versions))

        if self.is_field_requested("default_version"):
            sources = sources.select_related("default_version")
            if with_org_units_count:
                default_version_org_units_subquery = (
                    OrgUnit.objects.filter(version=OuterRef("default_version"))
                    .values("version")
                    .annotate(c=Count("id"))
                    .values("c")
                )
                sources = sources.annotate(
                    annotated_org_units_count=Coalesce(
                        Subquery(default_version_org_units_subquery, output_field=IntegerField()), 0
                    )
                )
        return sources

    @action(methods=["POST"], detail=False, serializer_class=TestCredentialSerializer)
    def check_dhis2(self, request):
        serializer = TestCredentialSerializer(data=request.data, context=self.get_serializer_context())
        serializer.test_api()

        return Response({"test": "ok"})

    @action(methods=["GET"], detail=False, serializer_class=DataSourceDropdownSerializer)
    def dropdown(self, request, *args):
        """To be used in dropdowns (filters)

        * Read only
        """

        queryset = self.get_queryset()
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
