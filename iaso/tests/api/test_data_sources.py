import socket

from unittest.mock import Mock, patch

from django.contrib.auth.models import Permission
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework import status

from iaso import models as m
from iaso.permissions.core_permissions import (
    CORE_MAPPINGS_PERMISSION,
    CORE_ORG_UNITS_READ_PERMISSION,
    CORE_SOURCE_CAN_CHANGE_DEFAULT_VERSION_PERMISSION,
    CORE_SOURCE_PERMISSION,
    CORE_SOURCE_WRITE_PERMISSION,
)
from iaso.test import APITestCase


class DataSourcesAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account, cls.data_source, cls.source_version, cls.project = cls.create_account_datasource_version_project(
            source_name="Data source", account_name="Global Health Initiative", project_name="Data collection"
        )
        _, cls.data_source2, cls.source_version2, cls.project2 = cls.create_account_datasource_version_project(
            source_name="Pyramid", account_name="Important Health Player", project_name="Campaign"
        )
        cls.project2.account = cls.account
        cls.data_source2.account = cls.account
        cls.project2.save()
        cls.data_source2.save()
        # read perms
        cls.jane = cls.create_user_with_profile(
            username="janedoe", account=cls.account, permissions=[CORE_MAPPINGS_PERMISSION]
        )
        # write perms
        cls.joe = cls.create_user_with_profile(
            username="joe", account=cls.account, permissions=[CORE_SOURCE_WRITE_PERMISSION]
        )
        # no perms
        cls.jim = cls.create_user_with_profile(username="jimdoe", account=cls.account)
        # with read but no write perms
        cls.john = cls.create_user_with_profile(
            username="johnny", account=cls.account, permissions=[CORE_SOURCE_PERMISSION]
        )

    def test_datasource_list_without_auth(self):
        """GET /datasources/ without auth should result in a 401"""

        response = self.client.get("/api/datasources/")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_datasource_list_with_auth_no_permissions(self):
        """GET /projects/ with auth should result in a 403 as no permission"""
        self.client.force_authenticate(self.jim)

        response = self.client.get("/api/datasources/")
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_datasource_list_with_auth_ok(self):
        """GET /datasource/ with auth should result in a 200"""
        # if the user has one perms
        self.client.force_authenticate(self.jane)

        with self.assertNumQueries(5):
            response = self.client.get("/api/datasources/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_datasource_list_no_duplicates_when_multiple_projects(self):
        """A DataSource linked to multiple projects in the same account must not produce inflated org unit counts."""
        self.data_source.default_version = self.source_version
        self.data_source.save()

        m.OrgUnit.objects.create(name="OU1", version=self.source_version)
        m.OrgUnit.objects.create(name="OU2", version=self.source_version)
        m.OrgUnit.objects.create(name="OU3", version=self.source_version)

        extra_project = m.Project.objects.create(name="Extra project", app_id="extra.app", account=self.account)
        self.data_source.projects.add(extra_project)

        self.client.force_authenticate(self.jane)

        with self.assertNumQueries(5):
            response = self.client.get("/api/datasources/")

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        source_ids = [s["id"] for s in data["sources"]]
        self.assertEqual(len(source_ids), len(set(source_ids)), "Duplicate DataSource entries found in response")

        ds_entry = next(s for s in data["sources"] if s["id"] == self.data_source.pk)
        self.assertEqual(
            ds_entry["default_version"]["org_units_count"],
            3,
            "Org unit count is inflated by multi-project JOIN",
        )

    def test_datasource_post_with_all_params(self):
        """POST /datasource/ with all params should work OK"""
        self.client.force_authenticate(self.joe)

        response = self.client.post(
            "/api/datasources/",
            format="json",
            data={
                "name": "test_name",
                "read_only": True,
                "description": "test_description",
                "credentials": {
                    "dhis_name": "test_name",
                    "dhis_login": "test_login",
                    "dhis_url": "test_url",
                    "dhis_password": "test_password",
                },
                "project_ids": [self.project.pk],
            },
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(m.DataSource.objects.get(name="test_name").organization, self.account.organization)

    def test_datasource_post_without_credentials(self):
        """POST /datasource/ without credentials should NOT fail"""
        self.client.force_authenticate(self.joe)

        response = self.client.post(
            "/api/datasources/",
            format="json",
            data={
                "name": "test_name",
                "read_only": True,
                "description": "test_description",
                "project_ids": [self.project.pk],
            },
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

    def test_datasource_post_without_project_ids(self):
        """POST /datasource/ without project_ids should NOT fail"""
        self.client.force_authenticate(self.joe)

        response = self.client.post(
            "/api/datasources/",
            format="json",
            data={
                "name": "test_name",
                "read_only": True,
                "description": "test_description",
                "credentials": {
                    "dhis_name": "test_name",
                    "dhis_login": "test_login",
                    "dhis_url": "test_url",
                    "dhis_password": "test_password",
                },
            },
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

    def test_datasource_post_with_read_but_no_write_perms(self):
        """Can not create the data source with no write permission"""

        self.client.force_authenticate(self.john)
        response = self.client.post(
            "/api/datasources/",
            format="json",
            data={
                "name": "test_name",
                "read_only": True,
                "description": "test_description",
                "project_ids": [self.project.id],
                "credentials": {
                    "dhis_name": "test_name",
                    "dhis_login": "test_login",
                    "dhis_url": "test_url",
                    "dhis_password": "test_password",
                },
            },
        )
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_datasource_create_delete_fail_ok(self):
        """Create, read, delete fail, delete ok"""

        self.client.force_authenticate(self.joe)
        response = self.client.post(
            "/api/datasources/",
            format="json",
            data={
                "name": "test_name",
                "read_only": True,
                "description": "test_description",
                "project_ids": [self.project.id],
                "credentials": {
                    "dhis_name": "test_name",
                    "dhis_login": "test_login",
                    "dhis_url": "test_url",
                    "dhis_password": "test_password",
                },
            },
        )
        j = self.assertJSONResponse(response, status.HTTP_201_CREATED)

        source_id = j["id"]
        response = self.client.get(f"/api/datasources/{source_id}/")
        j = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(j["name"], "test_name")

        # read but not write
        self.client.force_authenticate(self.jane)
        response = self.client.get(f"/api/datasources/{source_id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        response = self.client.delete(f"/api/datasources/{source_id}/")
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

        # user with write
        self.client.force_authenticate(self.joe)
        response = self.client.delete(f"/api/datasources/{source_id}/")
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)
        self.assertEqual(m.DataSource.objects.filter(id=source_id).count(), 1)

        response = self.client.get(f"/api/datasources/{source_id}/")
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_datasource_update(self):
        self.client.force_authenticate(self.joe)
        data = {
            "id": self.data_source.id,
            "name": "New Name",
            "read_only": False,
            "credentials": None,
            "description": "Lorem ipsum dolor sit amet",
            "created_at": None,
            "updated_at": None,
            "default_version": None,
            "tree_config_status_fields": self.data_source.tree_config_status_fields,
            "projects": None,
            "versions": None,
            "url": None,
        }

        response = self.client.put(f"/api/datasources/{self.data_source.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.data_source.refresh_from_db()
        self.assertEqual(self.data_source.name, data["name"])
        self.assertEqual(self.data_source.read_only, data["read_only"])
        self.assertEqual(self.data_source.description, data["description"])

    def test_datasource_update_projects_keeps_other_accounts_links(self):
        _, _, _, other_account_project = self.create_account_datasource_version_project(
            source_name="Other source", account_name="Other account", project_name="Other project"
        )
        self.data_source.projects.add(self.project2, other_account_project)
        self.client.force_authenticate(self.joe)

        response = self.client.put(
            f"/api/datasources/{self.data_source.id}/",
            format="json",
            data={"name": self.data_source.name, "project_ids": [self.project2.id]},
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertCountEqual(self.data_source.projects.all(), [self.project2, other_account_project])

    def test_datasource_update_projects_ignores_other_accounts_project_ids(self):
        _, _, _, other_account_project = self.create_account_datasource_version_project(
            source_name="Other source", account_name="Other account", project_name="Other project"
        )
        self.client.force_authenticate(self.joe)

        response = self.client.put(
            f"/api/datasources/{self.data_source.id}/",
            format="json",
            data={"name": self.data_source.name, "project_ids": [self.project2.id, other_account_project.id]},
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertCountEqual(self.data_source.projects.all(), [self.project2])

    def test_datasource_update_default_version(self):
        self.client.force_authenticate(self.joe)

        self.assertIsNone(self.data_source.default_version)
        new_default_version_id = self.data_source.versions.first().pk

        data = {
            "id": self.data_source.id,
            "name": self.data_source.name,
            "read_only": False,
            "credentials": None,
            "description": self.data_source.description,
            "created_at": None,
            "updated_at": None,
            "default_version": None,
            "tree_config_status_fields": self.data_source.tree_config_status_fields,
            "projects": None,
            "versions": None,
            "url": None,
            # Non serializer fields… they should have been part of the serializer.
            "default_version_id": new_default_version_id,
            "project_ids": None,
        }

        response = self.client.put(f"/api/datasources/{self.data_source.id}/", format="json", data=data)
        json_response = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            ["User doesn't have the permission to change the default version of a data source."], json_response
        )

        perm = Permission.objects.get(codename=CORE_SOURCE_CAN_CHANGE_DEFAULT_VERSION_PERMISSION.codename)
        self.joe.user_permissions.add(perm)
        del self.joe._perm_cache
        del self.joe._user_perm_cache
        self.assertTrue(self.joe.has_perm(CORE_SOURCE_CAN_CHANGE_DEFAULT_VERSION_PERMISSION.full_name()))

        response = self.client.put(f"/api/datasources/{self.data_source.id}/", format="json", data=data)
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.data_source.refresh_from_db()
        self.assertEqual(self.data_source.default_version_id, new_default_version_id)

    def test_datasource_filters(self):
        self.client.force_authenticate(self.joe)

        response = self.client.get("/api/datasources/?name=Data")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(data["sources"]), 1)
        self.assertEqual(data["sources"][0]["id"], self.data_source.pk)
        response = self.client.get("/api/datasources/?name=Pyra")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(data["sources"]), 1)
        self.assertEqual(data["sources"][0]["id"], self.data_source2.pk)
        response = self.client.get(f"/api/datasources/?project_ids={self.project.pk}")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(data["sources"]), 1)
        self.assertEqual(data["sources"][0]["id"], self.data_source.pk)

    def test_dropdown_datasource(self):
        self.client.force_authenticate(self.joe)
        response = self.client.get("/api/datasources/dropdown/?order=name")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["id"], self.data_source.pk)
        self.assertEqual(data[0]["name"], self.data_source.name)
        self.assertEqual(data[0]["projects"], [self.project.pk])

    def test_dropdown_datasource_without_user_authentication(self):
        response = self.client.get("/api/datasources/dropdown/?order=name")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_dropdown_datasource_with_user_without_permission(self):
        self.client.force_authenticate(self.jim)
        response = self.client.get("/api/datasources/dropdown/?order=name")
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_datasource_update_can_unset_read_only(self):
        self.client.force_authenticate(self.joe)
        self.data_source.read_only = True
        self.data_source.save()
        data = {
            "id": self.data_source.id,
            "name": self.data_source.name,
            "read_only": False,
            "credentials": None,
            "description": self.data_source.description,
            "created_at": None,
            "updated_at": None,
            "default_version": None,
            "tree_config_status_fields": self.data_source.tree_config_status_fields,
            "projects": None,
            "versions": None,
            "url": None,
        }

        response = self.client.put(f"/api/datasources/{self.data_source.id}/", format="json", data=data)
        json_response = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertFalse(json_response["read_only"])
        self.data_source.refresh_from_db()
        self.assertFalse(self.data_source.read_only)

        response = self.client.get(f"/api/datasources/{self.data_source.id}/")
        json_response = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertFalse(json_response["read_only"])

    def test_datasource_update_without_read_only_does_not_alter_it(self):
        self.client.force_authenticate(self.joe)
        self.data_source.read_only = True
        self.data_source.save()

        data = {
            "id": self.data_source.id,
            "name": self.data_source.name,
            "credentials": None,
            "description": self.data_source.description,
            "created_at": None,
            "updated_at": None,
            "default_version": None,
            "tree_config_status_fields": self.data_source.tree_config_status_fields,
            "projects": None,
            "versions": None,
            "url": None,
        }

        response = self.client.put(f"/api/datasources/{self.data_source.id}/", format="json", data=data)
        json_response = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertTrue(json_response["read_only"])
        self.data_source.refresh_from_db()
        self.assertTrue(self.data_source.read_only)


class CheckDhis2APITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account, cls.data_source, _, cls.project = cls.create_account_datasource_version_project(
            source_name="Belgium DHIS2", account_name="Belgium", project_name="Belgium project"
        )
        cls.writer = cls.create_user_with_profile(
            username="be-writer", account=cls.account, permissions=[CORE_SOURCE_WRITE_PERMISSION]
        )
        cls.reader = cls.create_user_with_profile(
            username="be-reader", account=cls.account, permissions=[CORE_SOURCE_PERMISSION]
        )
        cls.other_account = m.Account.objects.create(name="France")
        cls.other_project = m.Project.objects.create(
            name="France project", app_id="fr.check.dhis2", account=cls.other_account
        )
        cls.other_credentials = m.ExternalCredentials.objects.create(
            account=cls.other_account,
            name="France DHIS2",
            login="admin",
            password="secret-password",
            url="https://dhis.example.org/demo",
        )
        cls.other_source = m.DataSource.objects.create(name="France DHIS2", credentials=cls.other_credentials)
        cls.other_source.projects.add(cls.other_project)

    def _post(self, url, **extra):
        body = {
            "dhis2_url": url,
            "dhis2_login": "probe",
            "dhis2_password": "probe",
            "data_source": None,
        }
        body.update(extra)
        return self.client.post("/api/datasources/check_dhis2/", data=body, format="json")

    def test_check_dhis2_requires_write_permission(self):
        response = self._post("https://8.8.8.8")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(self.reader)
        response = self._post("https://8.8.8.8")
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    @patch("iaso.api.data_sources.public_http_get")
    @patch("iaso.api.data_sources.get_api")
    def test_check_dhis2_rejects_loopback_and_metadata_without_calling_out(self, get_api, public_http_get):
        self.client.force_authenticate(self.writer)
        for url in ("http://127.0.0.1:8000", "http://169.254.169.254", "http://10.0.0.1"):
            with self.subTest(url=url):
                response = self._post(url)
                body = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(body, {"dhis2_url": ["dhis2ServerConnectionError"]})
        get_api.assert_not_called()
        public_http_get.assert_not_called()

    @patch("iaso.api.data_sources.public_http_get")
    @patch("iaso.api.data_sources.get_api")
    @patch(
        "iaso.dhis2.url_safety.socket.getaddrinfo",
        return_value=[(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))],
    )
    def test_check_dhis2_bounds_the_request_and_does_not_follow_redirects(self, _getaddrinfo, get_api, public_http_get):
        api = Mock()
        get_api.return_value = api
        public_http_get.return_value.json.return_value = {
            "contextPath": "https://dhis.example.org/demo",
            "version": "2.40",
        }
        self.client.force_authenticate(self.writer)

        response = self._post("https://dhis.example.org/demo")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        get_api.assert_called_once_with("https://dhis.example.org/demo", "probe", "probe", follow_redirects=False)
        api.get.assert_called_once_with("system/info", timeout=(15, 10))
        public_http_get.assert_called_once_with(
            "https://dhis.example.org/demo/api/system/info",
            auth=("probe", "probe"),
            timeout=(15, 10),
            follow_redirects=False,
        )

    @patch("iaso.api.data_sources.get_api")
    @patch(
        "iaso.dhis2.url_safety.socket.getaddrinfo",
        return_value=[(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))],
    )
    def test_check_dhis2_does_not_reuse_another_accounts_password(self, _getaddrinfo, get_api):
        self.client.force_authenticate(self.writer)
        response = self._post(
            "https://dhis.example.org/demo",
            dhis2_password="",
            data_source=self.other_source.id,
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("data_source", response.json())
        self.assertNotIn(b"secret-password", response.content)
        get_api.assert_not_called()

    def _give_stored_credentials_to_data_source(self):
        self.data_source.credentials = m.ExternalCredentials.objects.create(
            account=self.account,
            name="Belgium DHIS2",
            login="admin",
            password="stored-password",
            url="https://dhis.example.org/demo",
        )
        self.data_source.save()

    @patch("iaso.api.data_sources.public_http_get")
    @patch("iaso.api.data_sources.get_api")
    @patch(
        "iaso.dhis2.url_safety.socket.getaddrinfo",
        return_value=[(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))],
    )
    def test_check_dhis2_reuses_the_stored_password_for_the_same_url(self, _getaddrinfo, get_api, public_http_get):
        self._give_stored_credentials_to_data_source()
        public_http_get.return_value.json.return_value = {
            "contextPath": "https://dhis.example.org/demo",
            "version": "2.40",
        }
        self.client.force_authenticate(self.writer)

        response = self._post("https://dhis.example.org/demo/", dhis2_password="", data_source=self.data_source.id)

        self.assertJSONResponse(response, status.HTTP_200_OK)
        get_api.assert_called_once_with(
            "https://dhis.example.org/demo", "probe", "stored-password", follow_redirects=False
        )

    @patch("iaso.api.data_sources.public_http_get")
    @patch("iaso.api.data_sources.get_api")
    @patch(
        "iaso.dhis2.url_safety.socket.getaddrinfo",
        return_value=[(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))],
    )
    def test_check_dhis2_does_not_send_the_stored_password_to_another_url(self, _getaddrinfo, get_api, public_http_get):
        self._give_stored_credentials_to_data_source()
        self.client.force_authenticate(self.writer)

        response = self._post("https://attacker.example.net/dhis", dhis2_password="", data_source=self.data_source.id)

        body = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(body, {"dhis2_password": ["dhis2PasswordBlankError"]})
        get_api.assert_not_called()
        public_http_get.assert_not_called()


class DataSourcesListAPITestCase(APITestCase):
    """GET /api/datasources/ as used by the org units filters (filter_empty_versions=true)."""

    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Belgium")
        cls.project_health = m.Project.objects.create(name="Health", app_id="be.health", account=cls.account)
        cls.project_wash = m.Project.objects.create(name="Wash", app_id="be.wash", account=cls.account)

        # 2 projects x 2 versions: the joins used to multiply rows and counts.
        cls.credentials = m.ExternalCredentials.objects.create(
            account=cls.account, name="DHIS2 Belgium", login="admin", password="secret", url="https://dhis2.be"
        )
        cls.pyramid = m.DataSource.objects.create(name="Belgium pyramid", credentials=cls.credentials)
        cls.pyramid.projects.set([cls.project_health, cls.project_wash])
        cls.pyramid_v1 = m.SourceVersion.objects.create(data_source=cls.pyramid, number=1)
        cls.pyramid_v2 = m.SourceVersion.objects.create(data_source=cls.pyramid, number=2)
        cls.pyramid.default_version = cls.pyramid_v2
        cls.pyramid.save()
        for name in ["Antwerp", "Brussels"]:
            m.OrgUnit.objects.create(name=name, version=cls.pyramid_v1)
        for name in ["Antwerp", "Brussels", "Ghent"]:
            m.OrgUnit.objects.create(name=name, version=cls.pyramid_v2)

        # One version, no org units, no default version.
        cls.draft = m.DataSource.objects.create(name="Belgium draft")
        cls.draft.projects.set([cls.project_health])
        cls.draft_v1 = m.SourceVersion.objects.create(data_source=cls.draft, number=1)

        # No version at all: hidden by filter_empty_versions=true.
        cls.empty = m.DataSource.objects.create(name="Belgium empty")
        cls.empty.projects.set([cls.project_health])

        # Another account: never listed.
        cls.other_account = m.Account.objects.create(name="France")
        cls.other_project = m.Project.objects.create(name="Health", app_id="fr.health", account=cls.other_account)
        cls.other_source = m.DataSource.objects.create(name="France pyramid")
        cls.other_source.projects.set([cls.other_project])
        cls.other_version = m.SourceVersion.objects.create(data_source=cls.other_source, number=1)
        m.OrgUnit.objects.create(name="Paris", version=cls.other_version)

        cls.user = cls.create_user_with_profile(
            username="belgian", account=cls.account, permissions=[CORE_ORG_UNITS_READ_PERMISSION]
        )

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    @staticmethod
    def version_state(version):
        if version is None:
            return None
        return {"id": version["id"], "number": version["number"], "org_units_count": version["org_units_count"]}

    def source_state(self, source):
        return {
            "id": source["id"],
            "name": source["name"],
            "default_version": self.version_state(source["default_version"]),
            # SourceVersion has no default ordering
            "versions": sorted((self.version_state(v) for v in source["versions"]), key=lambda v: v["number"]),
            "projects": sorted(p["id"] for p in source["projects"][0]),
            "credentials": source["credentials"],
            "url": source["url"],
        }

    def test_list_filter_empty_versions(self):
        response = self.client.get("/api/datasources/?filter_empty_versions=true")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(
            [self.source_state(source) for source in data["sources"]],
            [
                {
                    "id": self.draft.id,
                    "name": "Belgium draft",
                    "default_version": None,
                    "versions": [{"id": self.draft_v1.id, "number": 1, "org_units_count": 0}],
                    "projects": [self.project_health.id],
                    "credentials": None,
                    "url": None,
                },
                {
                    "id": self.pyramid.id,
                    "name": "Belgium pyramid",
                    "default_version": {"id": self.pyramid_v2.id, "number": 2, "org_units_count": 3},
                    "versions": [
                        {"id": self.pyramid_v1.id, "number": 1, "org_units_count": 2},
                        {"id": self.pyramid_v2.id, "number": 2, "org_units_count": 3},
                    ],
                    "projects": sorted([self.project_health.id, self.project_wash.id]),
                    "credentials": {
                        "id": self.credentials.id,
                        "name": "DHIS2 Belgium",
                        "login": "admin",
                        "url": "https://dhis2.be",
                        "is_valid": True,
                    },
                    "url": "https://dhis2.be",
                },
            ],
        )

    def test_list_response_keys(self):
        response = self.client.get("/api/datasources/?filter_empty_versions=true")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        pyramid = next(source for source in data["sources"] if source["id"] == self.pyramid.id)
        self.assertEqual(
            sorted(pyramid.keys()),
            sorted(
                [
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
            ),
        )
        version_keys = ["created_at", "description", "id", "number", "org_units_count", "updated_at"]
        self.assertEqual(sorted(pyramid["default_version"].keys()), version_keys)
        for version in pyramid["versions"]:
            self.assertEqual(sorted(version.keys()), version_keys)

    def test_dropdown(self):
        response = self.client.get("/api/datasources/dropdown/?order=name")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(
            [{**source, "projects": sorted(source["projects"])} for source in data],
            [
                {"id": self.draft.id, "name": "Belgium draft", "projects": [self.project_health.id]},
                {"id": self.empty.id, "name": "Belgium empty", "projects": [self.project_health.id]},
                {
                    "id": self.pyramid.id,
                    "name": "Belgium pyramid",
                    "projects": sorted([self.project_health.id, self.project_wash.id]),
                },
            ],
        )

    def test_dropdown_query_count(self):
        # 1-2. user and group permissions
        # 3. sources, no org units count
        # 4. projects prefetch
        with CaptureQueriesContext(connection) as queries, self.assertNumQueries(4):
            response = self.client.get("/api/datasources/dropdown/?order=name")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertFalse(
            [query["sql"] for query in queries.captured_queries if '"iaso_orgunit"' in query["sql"]],
            "org units counted for the dropdown",
        )

    def test_list_without_filter_includes_sources_without_versions(self):
        response = self.client.get("/api/datasources/")
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(
            [source["id"] for source in data["sources"]],
            [self.draft.id, self.empty.id, self.pyramid.id],
        )

    def test_list_filter_empty_versions_query_count(self):
        # 1-2. user and group permissions
        # 3. sources, with the default version org units count
        # 4. projects prefetch
        # 5. versions prefetch, with their org units count
        with self.assertNumQueries(5):
            response = self.client.get("/api/datasources/?filter_empty_versions=true")
        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_list_with_fields_skips_org_units_count(self):
        response = self.client.get(
            "/api/datasources/?filter_empty_versions=true&fields=id,name,versions,default_version"
        )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(
            [sorted(source.keys()) for source in data["sources"]],
            [["default_version", "id", "name", "versions"]] * 2,
        )
        self.assertEqual(
            [
                {
                    "id": source["id"],
                    "name": source["name"],
                    "default_version": self.version_state(source["default_version"]),
                    "versions": sorted((self.version_state(v) for v in source["versions"]), key=lambda v: v["number"]),
                }
                for source in data["sources"]
            ],
            [
                {
                    "id": self.draft.id,
                    "name": "Belgium draft",
                    "default_version": None,
                    "versions": [{"id": self.draft_v1.id, "number": 1, "org_units_count": None}],
                },
                {
                    "id": self.pyramid.id,
                    "name": "Belgium pyramid",
                    "default_version": {"id": self.pyramid_v2.id, "number": 2, "org_units_count": None},
                    "versions": [
                        {"id": self.pyramid_v1.id, "number": 1, "org_units_count": None},
                        {"id": self.pyramid_v2.id, "number": 2, "org_units_count": None},
                    ],
                },
            ],
        )

    def test_list_with_fields_and_org_units_count(self):
        response = self.client.get(
            "/api/datasources/?filter_empty_versions=true&fields=id,versions,default_version,org_units_count"
        )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        pyramid = next(source for source in data["sources"] if source["id"] == self.pyramid.id)
        self.assertEqual(sorted(pyramid.keys()), ["default_version", "id", "versions"])
        self.assertEqual(self.version_state(pyramid["default_version"])["org_units_count"], 3)
        self.assertEqual(
            sorted((v["number"], v["org_units_count"]) for v in pyramid["versions"]),
            [(1, 2), (2, 3)],
        )

    def test_list_with_fields_query_count(self):
        # 1-2. user and group permissions
        # 3. sources, with the default version
        # 4. versions prefetch
        with CaptureQueriesContext(connection) as queries, self.assertNumQueries(4):
            response = self.client.get(
                "/api/datasources/?filter_empty_versions=true&fields=id,name,versions,default_version"
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        # The account filter reads iaso_project, the projects prefetch would be a 5th query.
        for table in ["iaso_orgunit", "iaso_externalcredentials"]:
            self.assertFalse(
                [query["sql"] for query in queries.captured_queries if f'"{table}"' in query["sql"]],
                f"{table} queried although its fields were not requested",
            )
