import re

from datetime import timedelta
from unittest import mock
from urllib.parse import urlencode, urlparse

import responses

from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from hat.audit.models import Modification
from iaso import models as m
from iaso.permissions.core_permissions import (
    CORE_FORMS_PERMISSION,
    CORE_SUBMISSIONS_UPDATE_PERMISSION,
    CORE_WEBFORMS_PERMISSION,
)
from iaso.test import APITestCase
from iaso.tests.api.test_enketo import enketo_test_settings
from iaso.tests.webforms.test_xml import PICKER_FORM_XML
from iaso.webforms.session import WEBFORMS_FEATURE_FLAG, WebFormSession, uses_webforms


RETURN_URL = "https://belgium.example.org/dashboard/registry"
SUBMISSION_PAGE = "/dashboard/webforms/submissions/"

FORM_XML = """<?xml version="1.0"?>
<h:html xmlns="http://www.w3.org/2002/xforms" xmlns:h="http://www.w3.org/1999/xhtml"
        xmlns:jr="http://openrosa.org/javarosa" xmlns:orx="http://openrosa.org/xforms">
  <h:head>
    <h:title>Belgium survey</h:title>
    <model>
      <instance>
        <data id="belgium_survey" version="2">
          <name/>
          <current_ou_name/>
          <photo/>
          <meta><instanceID/></meta>
        </data>
      </instance>
      <bind nodeset="/data/name" type="string"/>
      <bind nodeset="/data/current_ou_name" type="string" calculate="'unknown'"/>
      <bind nodeset="/data/photo" type="binary"/>
      <bind nodeset="/data/meta/instanceID" type="string" readonly="true()" jrm:preload="uid"
            xmlns:jrm="http://openrosa.org/javarosa"/>
    </model>
  </h:head>
  <h:body><input ref="/data/name"><label>Name</label></input></h:body>
</h:html>
"""


FORM_DESCRIPTOR = {
    "type": "survey",
    "name": "data",
    "id_string": "belgium_survey",
    "version": "2",
    "children": [
        {"type": "text", "name": "name", "label": "Name"},
        {"type": "calculate", "name": "current_ou_name"},
        {"type": "image", "name": "photo", "label": "Photo"},
        {
            "control": {"bodyless": True},
            "type": "group",
            "name": "meta",
            "children": [{"type": "calculate", "name": "instanceID"}],
        },
    ],
}

PICK_OU_INTENT = "ex:org.bluesquare.iaso.action.pick_ou(map='id:ou_id;name:ou_name',ou_type='Health facility')"
# as pyxform stores an intent group: on the group and in its control
PICKER_FORM_DESCRIPTOR = {
    **FORM_DESCRIPTOR,
    "children": [
        *FORM_DESCRIPTOR["children"],
        {
            "type": "group",
            "name": "facility",
            "intent": PICK_OU_INTENT,
            "control": {"intent": PICK_OU_INTENT},
            "children": [{"type": "text", "name": "ou_id"}, {"type": "text", "name": "ou_name"}],
        },
    ],
}


def submission_xml(uuid, name, photo="", deprecated_uuid=None):
    deprecated = f"<deprecatedID>uuid:{deprecated_uuid}</deprecatedID>" if deprecated_uuid else ""
    return (
        f'<data xmlns:jr="http://openrosa.org/javarosa" id="belgium_survey" version="2">'
        f"<name>{name}</name><current_ou_name>Brussels</current_ou_name><photo>{photo}</photo>"
        f"<meta><instanceID>uuid:{uuid}</instanceID>{deprecated}</meta></data>"
    ).encode()


class WebFormsTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="Belgium")
        cls.webforms_flag, _ = m.AccountFeatureFlag.objects.get_or_create(code=WEBFORMS_FEATURE_FLAG)
        cls.account.feature_flags.add(cls.webforms_flag)
        source = m.DataSource.objects.create(name="Belgium pyramid")
        version = m.SourceVersion.objects.create(data_source=source, number=1)
        cls.account.default_version = version
        cls.account.save()
        cls.project = m.Project.objects.create(name="Belgium project", app_id="be.survey", account=cls.account)
        source.projects.add(cls.project)
        cls.org_unit = m.OrgUnit.objects.create(name="Brussels", source_ref="BE-BRU", version=version)
        cls.form = m.Form.objects.create(
            name="Belgium survey", form_id="belgium_survey", single_per_period=True, period_type="QUARTER"
        )
        cls.form.projects.add(cls.project)
        m.FormVersion.objects.create(
            form=cls.form,
            version_id="2",
            file=SimpleUploadedFile("belgium_survey.xml", FORM_XML.encode()),
            form_descriptor=FORM_DESCRIPTOR,
        )
        cls.user = cls.create_user_with_profile(
            username="belgian",
            account=cls.account,
            permissions=[CORE_FORMS_PERMISSION, CORE_SUBMISSIONS_UPDATE_PERMISSION],
        )

        cls.other_account = m.Account.objects.create(name="France")
        cls.other_project = m.Project.objects.create(
            name="France project", app_id="fr.survey", account=cls.other_account
        )
        cls.other_form = m.Form.objects.create(name="France survey", form_id="france_survey")
        cls.other_form.projects.add(cls.other_project)
        other_source = m.DataSource.objects.create(name="France pyramid")
        other_source.projects.add(cls.other_project)
        cls.other_org_unit = m.OrgUnit.objects.create(
            name="Paris",
            source_ref="FR-PAR",
            version=m.SourceVersion.objects.create(data_source=other_source, number=1),
        )

    def setUp(self):
        super().setUp()
        # the page embeds the org unit picker bundle, whose tags come from bundle-stats.json (not built in CI)
        bundle_tags = mock.patch("iaso.frontend_bundles.utils.get_as_tags", return_value=[])
        bundle_tags.start()
        self.addCleanup(bundle_tags.stop)

    def create_instance(self, name="Belgium answer", period="2026Q4"):
        uuid = f"uuid-{name.replace(' ', '-')}"
        instance = m.Instance.objects.create(
            form=self.form,
            project=self.project,
            org_unit=self.org_unit,
            period=period,
            uuid=uuid,
            created_by=self.user,
            file=SimpleUploadedFile(f"{uuid}.xml", submission_xml(uuid, name)),
        )
        instance.get_and_save_json_of_xml()
        return instance

    def create_version_3(self):
        """A newer version of the form: existing submissions (version 2) no longer match the latest"""
        return m.FormVersion.objects.create(
            form=self.form,
            version_id="3",
            file=SimpleUploadedFile("belgium_survey_3.xml", FORM_XML.replace('version="2"', 'version="3"').encode()),
            form_descriptor={**FORM_DESCRIPTOR, "version": "3"},
        )

    def session_from_url(self, url, user=None) -> WebFormSession:
        """The session of a link to the web-forms page: in the signed link itself, or put in the page by the
        readable address (opened by user, self.user by default)"""
        self.assertIn("/dashboard/webforms/", url)
        if SUBMISSION_PAGE not in url:
            return WebFormSession.load(url.rstrip("/").split("/dashboard/webforms/")[1])
        self.client.force_login(user or self.user)
        response = self.client.get(url.removeprefix("http://testserver"))
        self.client.logout()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        token = re.search(r'data-api-url="/api/webforms/([^/"]+)/"', response.content.decode()).group(1)
        return WebFormSession.load(token)

    def uuid_of_page(self, url) -> str:
        return urlparse(url).path.split(SUBMISSION_PAGE)[1].rstrip("/")

    def post_submission(self, session, xml, **files):
        payload = {"xml_submission_file": SimpleUploadedFile("submission.xml", xml, content_type="text/xml")}
        payload.update(files)
        return self.client.post(f"/api/webforms/{session.sign()}/submission/", payload, format="multipart")


class WebFormSessionTestCase(WebFormsTestCase):
    def test_sign_and_load_round_trip(self):
        session = WebFormSession(form_id=1, org_unit_id=2, period="2026Q4", user_id=3, to_export=True)

        self.assertEqual(WebFormSession.load(session.sign()), session)

    def test_tampered_token_is_rejected(self):
        token = WebFormSession(form_id=1).sign()

        with self.assertRaises(signing.BadSignature):
            WebFormSession.load(token[:-2] + "xx")

    @override_settings(WEBFORMS_SESSION_MAX_AGE=-1)
    def test_expired_token_is_rejected(self):
        token = WebFormSession(form_id=1).sign()

        with self.assertRaises(signing.SignatureExpired):
            WebFormSession.load(token)


class ReturnUrlTestCase(WebFormsTestCase):
    """The form page sends the browser to return_url after submit: the endpoints that make its link refuse anything
    but an http(s) url, with Enketo as with web-forms"""

    REFUSED_RETURN_URLS = [
        "javascript:alert(document.cookie)",
        "data:text/html,<script>alert(1)</script>",
        "//belgium.example.org/dashboard",
        "/dashboard/registry",
        "https:belgium.example.org",
    ]

    def setUp(self):
        super().setUp()
        self.instance = self.create_instance()

    def link_responses(self, return_url):
        """endpoint -> response of each endpoint making a link to the form page"""
        self.client.force_authenticate(self.user)
        create = self.client.post(
            "/api/enketo/create/",
            {"form_id": self.form.id, "org_unit_id": self.org_unit.id, "return_url": return_url},
            format="json",
        )
        edit = self.client.get(f"/api/enketo/edit/{self.instance.uuid}/", {"return_url": return_url})
        self.client.force_authenticate(None)
        public_create = self.client.get(
            "/api/enketo/public_create_url/",
            {
                "token": self.project.external_token,
                "form_id": self.form.form_id,
                "external_org_unit_id": self.org_unit.source_ref,
                "period": "2026Q4",
                "return_url": return_url,
            },
        )
        return {"create": create, "edit": edit, "public_create_url": public_create}

    def assertReturnUrlRefused(self, return_url):
        for endpoint, response in self.link_responses(return_url).items():
            with self.subTest(endpoint=endpoint, return_url=return_url):
                result = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(result, {"error": "return_url must be an http(s) url"})
        self.assertEqual(m.Instance.objects.count(), 1, "no Enketo instance created for a refused link")

    def test_web_forms_links_refuse_a_return_url_other_than_http_or_https(self):
        for return_url in self.REFUSED_RETURN_URLS:
            self.assertReturnUrlRefused(return_url)

    def test_enketo_links_refuse_a_return_url_other_than_http_or_https(self):
        self.account.feature_flags.remove(self.webforms_flag)
        for return_url in self.REFUSED_RETURN_URLS:
            self.assertReturnUrlRefused(return_url)

    def test_web_forms_links_keep_an_http_or_https_return_url(self):
        # http: a DHIS2 server or a self-hosted dashboard served without TLS
        for return_url in [RETURN_URL, "http://dhis2.belgium.example.org/dhis-web-dataentry/index.action"]:
            for endpoint, response in self.link_responses(return_url).items():
                with self.subTest(endpoint=endpoint, return_url=return_url):
                    result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
                    session = self.session_from_url(result.get("edit_url") or result["url"])
                    self.assertEqual(session.return_url, return_url)


class EnketoEndpointsDispatchTestCase(WebFormsTestCase):
    """With the WEBFORMS flag, the existing Enketo endpoints return a web-forms url instead"""

    def test_dashboard_create_returns_web_forms_url_without_creating_instance(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/enketo/create/",
            {"form_id": self.form.id, "org_unit_id": self.org_unit.id, "period": "2026Q4", "return_url": RETURN_URL},
            format="json",
        )

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(
            self.session_from_url(result["edit_url"]),
            WebFormSession(
                form_id=self.form.id,
                org_unit_id=self.org_unit.id,
                period="2026Q4",
                project_id=self.project.id,
                user_id=self.user.id,
                return_url=RETURN_URL,
                instance_uuid=self.uuid_of_page(result["edit_url"]),
            ),
        )
        self.assertFalse(m.Instance.objects.exists(), "the instance is only created on submission")

    def test_dashboard_create_rejects_form_of_another_account(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/enketo/create/", {"form_id": self.other_form.id, "org_unit_id": self.org_unit.id}, format="json"
        )

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_dashboard_create_keeps_enketo_without_flag_nor_permission(self):
        self.account.feature_flags.remove(self.webforms_flag)
        self.client.force_authenticate(self.user)
        responses.add(
            responses.POST,
            "https://enketo_url.host.test/api_v2/instance",
            json={"edit_url": "https://enketo_url.host.test/edit/belgium"},
        )

        response = self.client.post(
            "/api/enketo/create/", {"form_id": self.form.id, "org_unit_id": self.org_unit.id}, format="json"
        )

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(result, {"edit_url": "https://enketo_url.host.test/edit/belgium"})
        self.assertEqual(m.Instance.objects.count(), 1, "the Enketo flow creates the instance upfront")

    def test_dashboard_create_and_edit_use_web_forms_for_a_tester_without_flag(self):
        self.account.feature_flags.remove(self.webforms_flag)
        tester = self.create_user_with_profile(
            username="belgian_tester",
            account=self.account,
            permissions=[CORE_FORMS_PERMISSION, CORE_SUBMISSIONS_UPDATE_PERMISSION, CORE_WEBFORMS_PERMISSION],
        )
        instance = self.create_instance()
        self.client.force_authenticate(tester)

        create = self.client.post(
            "/api/enketo/create/", {"form_id": self.form.id, "org_unit_id": self.org_unit.id}, format="json"
        )
        edit = self.client.get(f"/api/enketo/edit/{instance.uuid}/")

        self.assertEqual(
            self.session_from_url(self.assertJSONResponse(create, status.HTTP_201_CREATED)["edit_url"], tester).user_id,
            tester.id,
        )
        self.assertEqual(
            self.session_from_url(
                self.assertJSONResponse(edit, status.HTTP_201_CREATED)["edit_url"], tester
            ).instance_id,
            instance.id,
        )
        self.assertFalse(m.Instance.objects.exclude(id=instance.id).exists(), "no Enketo instance created upfront")

    def test_dashboard_edit_returns_web_forms_url(self):
        instance = self.create_instance()
        self.client.force_authenticate(self.user)

        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/", {"return_url": RETURN_URL})

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        session = self.session_from_url(result["edit_url"])
        self.assertEqual(session.instance_id, instance.id)
        self.assertEqual(session.user_id, self.user.id)
        self.assertEqual(session.return_url, RETURN_URL)

    def test_public_create_url_with_external_user_edits_the_existing_single_per_period_submission(self):
        instance = self.create_instance()

        response = self.client.get(
            "/api/enketo/public_create_url/",
            {
                "token": self.project.external_token,
                "form_id": self.form.form_id,
                "period": "2026Q4",
                "external_org_unit_id": self.org_unit.source_ref,
                "external_user_id": "dhis2-user-be",
                "to_export": "true",
            },
        )

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        session = self.session_from_url(result["url"])
        external_profile = m.Profile.objects.get(external_user_id="dhis2-user-be")
        self.assertEqual(session.instance_id, instance.id)
        self.assertEqual(session.user_id, external_profile.user_id)
        self.assertTrue(session.to_export)

    def test_public_create_url_without_existing_submission_is_an_anonymous_create(self):
        response = self.client.get(
            "/api/enketo/public_create_url/",
            {
                "token": self.project.external_token,
                "form_id": self.form.form_id,
                "period": "2026Q4",
                "external_org_unit_id": self.org_unit.source_ref,
            },
        )

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        session = self.session_from_url(result["url"])
        self.assertIsNone(session.instance_id)
        self.assertIsNone(session.user_id)
        self.assertEqual(session.project_id, self.project.id)

    def test_public_fill_link_redirects_to_web_forms_page(self):
        response = self.client.get(f"/api/fill/{self.form.uuid}/{self.org_unit.id}/2026Q4")

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        session = self.session_from_url(response["Location"])
        self.assertEqual(
            (session.form_id, session.org_unit_id, session.period), (self.form.id, self.org_unit.id, "2026Q4")
        )
        self.assertIsNone(session.user_id)


class DashboardCreateOrgUnitTestCase(WebFormsTestCase):
    """/api/enketo/create/ only accepts an org unit the user can see: their account, their part of the tree"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        version = cls.org_unit.version
        cls.ixelles = m.OrgUnit.objects.create(name="Ixelles", parent=cls.org_unit, version=version)
        cls.antwerp = m.OrgUnit.objects.create(name="Antwerp", version=version)
        cls.user.iaso_profile.org_units.add(cls.org_unit)

    def create(self, org_unit_id):
        self.client.force_authenticate(self.user)
        return self.client.post(
            "/api/enketo/create/", {"form_id": self.form.id, "org_unit_id": org_unit_id}, format="json"
        )

    def assertOrgUnitRefused(self, org_unit_id):
        result = self.assertJSONResponse(self.create(org_unit_id), status.HTTP_404_NOT_FOUND)
        self.assertEqual(result, {"error": "No such org unit or not allowed"})
        self.assertFalse(m.Instance.objects.exists(), "no empty Enketo instance for a refused org unit")

    def test_org_unit_in_the_user_tree_is_accepted(self):
        result = self.assertJSONResponse(self.create(self.ixelles.id), status.HTTP_201_CREATED)

        self.assertEqual(self.session_from_url(result["edit_url"]).org_unit_id, self.ixelles.id)

    def test_org_unit_of_another_account_is_refused_with_web_forms_and_enketo(self):
        self.assertOrgUnitRefused(self.other_org_unit.id)
        self.account.feature_flags.remove(self.webforms_flag)
        self.assertOrgUnitRefused(self.other_org_unit.id)

    def test_org_unit_outside_the_user_tree_is_refused_with_web_forms_and_enketo(self):
        self.assertOrgUnitRefused(self.antwerp.id)
        self.account.feature_flags.remove(self.webforms_flag)
        self.assertOrgUnitRefused(self.antwerp.id)

    def test_unknown_or_invalid_org_unit_id_is_refused(self):
        for org_unit_id in [0, "Brussels"]:
            with self.subTest(org_unit_id=org_unit_id):
                self.assertOrgUnitRefused(org_unit_id)


class PublicFillLinkOrgUnitTestCase(WebFormsTestCase):
    """/api/fill/ is anonymous: no user tree to restrict to, but the org unit must be in the form's account pyramid"""

    def test_org_unit_of_another_account_is_not_found_with_web_forms(self):
        response = self.client.get(f"/api/fill/{self.form.uuid}/{self.other_org_unit.id}/2026Q4")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_org_unit_of_another_account_is_not_found_with_enketo(self):
        self.account.feature_flags.remove(self.webforms_flag)

        response = self.client.get(f"/api/fill/{self.form.uuid}/{self.other_org_unit.id}/2026Q4")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(m.Instance.objects.exists(), "no empty Enketo instance for a refused org unit")

    def test_org_unit_of_any_version_of_the_account_pyramid_is_accepted(self):
        previous_version = m.SourceVersion.objects.create(data_source=self.org_unit.version.data_source, number=0)
        old_brussels = m.OrgUnit.objects.create(name="Brussels (old)", version=previous_version)

        response = self.client.get(f"/api/fill/{self.form.uuid}/{old_brussels.id}/2026Q4")

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(self.session_from_url(response["Location"]).org_unit_id, old_brussels.id)

    def test_org_unit_of_a_pyramid_shared_by_several_projects_is_accepted(self):
        second_project = m.Project.objects.create(
            name="Belgium second project", app_id="be.second", account=self.account
        )
        self.org_unit.version.data_source.projects.add(second_project)
        self.form.projects.add(second_project)

        response = self.client.get(f"/api/fill/{self.form.uuid}/{self.org_unit.id}/2026Q4")

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)


class UsesWebFormsTestCase(WebFormsTestCase):
    """Opt-in: the account's WEBFORMS flag, or a user given the permission explicitly (internal testing)"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.account.feature_flags.remove(cls.webforms_flag)

    def test_account_with_the_flag(self):
        self.account.feature_flags.add(self.webforms_flag)

        self.assertTrue(uses_webforms(self.account))
        self.assertTrue(uses_webforms(self.account, self.user))

    def test_account_without_the_flag_keeps_enketo(self):
        self.assertFalse(uses_webforms(self.account))
        self.assertFalse(uses_webforms(self.account, self.user))

    def test_user_given_the_permission(self):
        tester = self.create_user_with_profile(
            username="belgian_tester", account=self.account, permissions=[CORE_WEBFORMS_PERMISSION]
        )

        self.assertTrue(uses_webforms(self.account, tester))
        self.assertFalse(uses_webforms(self.account), "public links don't follow a user's permission")

    def test_user_given_the_permission_through_a_user_role(self):
        group = Group.objects.create(name="Belgium web-forms testers")
        group.permissions.add(Permission.objects.get(codename=CORE_WEBFORMS_PERMISSION.codename))
        m.UserRole.objects.create(group=group, account=self.account)
        self.user.groups.add(group)

        self.assertTrue(uses_webforms(self.account, self.user))

    def test_superuser_without_explicit_permission_keeps_enketo(self):
        admin = self.create_user_with_profile(username="belgian_admin", account=self.account, is_superuser=True)

        self.assertTrue(admin.has_perm(CORE_WEBFORMS_PERMISSION.full_name()), "a superuser has every permission")
        self.assertFalse(uses_webforms(self.account, admin))

    def test_anonymous_user_follows_the_account(self):
        self.assertFalse(uses_webforms(self.account, AnonymousUser()))


class EditFormVersionTestCase(WebFormsTestCase):
    """Edit with the latest version by default, another version of the same form on request"""

    def test_edit_link_uses_latest_version_by_default(self):
        instance = self.create_instance()
        self.client.force_authenticate(self.user)

        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/")

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertIsNone(self.session_from_url(result["edit_url"]).form_version_id)

    def test_edit_link_can_pin_the_submission_version(self):
        instance = self.create_instance()
        self.create_version_3()
        self.client.force_authenticate(self.user)

        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/", {"form_version_id": instance.form_version_id})

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(self.session_from_url(result["edit_url"]).form_version_id, instance.form_version_id)

    def test_edit_link_rejects_a_version_of_another_form_or_not_an_id(self):
        instance = self.create_instance()
        other_version = m.FormVersion.objects.create(
            form=self.other_form, version_id="1", file=SimpleUploadedFile("france.xml", FORM_XML.encode())
        )
        self.client.force_authenticate(self.user)

        for form_version_id in (other_version.id, "latest"):
            with self.subTest(form_version_id=form_version_id):
                response = self.client.get(f"/api/enketo/edit/{instance.uuid}/", {"form_version_id": form_version_id})

                self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

    def test_definition_warns_when_editing_with_another_version(self):
        instance = self.create_instance()
        self.create_version_3()
        latest = WebFormSession(form_id=self.form.id, instance_id=instance.id)
        own = WebFormSession(form_id=self.form.id, instance_id=instance.id, form_version_id=instance.form_version_id)

        latest_result = self.assertJSONResponse(self.client.get(f"/api/webforms/{latest.sign()}/"), status.HTTP_200_OK)
        own_result = self.assertJSONResponse(self.client.get(f"/api/webforms/{own.sign()}/"), status.HTTP_200_OK)

        self.assertEqual(latest_result["version_mismatch"], {"submission_version": "2", "form_version": "3"})
        self.assertIn('version="3"', latest_result["instance_xml"])
        self.assertIsNone(own_result["version_mismatch"])
        self.assertIn('version="2"', own_result["form_xml"])
        self.assertIn('version="2"', own_result["instance_xml"])

    def test_definition_rejects_a_version_of_another_form(self):
        other_version = m.FormVersion.objects.create(
            form=self.other_form, version_id="1", file=SimpleUploadedFile("france.xml", FORM_XML.encode())
        )
        session = WebFormSession(form_id=self.form.id, form_version_id=other_version.id)

        response = self.client.get(f"/api/webforms/{session.sign()}/")

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)


class WebFormDefinitionTestCase(WebFormsTestCase):
    def test_create_prefills_injectables_and_drops_their_constant_calculation(self):
        session = WebFormSession(form_id=self.form.id, org_unit_id=self.org_unit.id)

        response = self.client.get(f"/api/webforms/{session.sign()}/")

        result = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertIn("<current_ou_name>Brussels</current_ou_name>", result["form_xml"])
        self.assertNotIn("calculate=\"'unknown'\"", result["form_xml"])
        self.assertIsNone(result["instance_xml"])
        self.assertFalse(result["is_edit"])

    def test_edit_returns_the_submission_and_its_files(self):
        instance = self.create_instance()
        m.InstanceFile.objects.create(instance=instance, name="photo.jpg", file=SimpleUploadedFile("photo.jpg", b"jpg"))
        m.InstanceFile.objects.create(
            instance=instance, name="old.jpg", file=SimpleUploadedFile("old.jpg", b"jpg"), deleted=True
        )
        session = WebFormSession(form_id=self.form.id, instance_id=instance.id)

        response = self.client.get(f"/api/webforms/{session.sign()}/")

        result = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertIn("<name>Belgium answer</name>", result["instance_xml"])
        self.assertIn("<current_ou_name>Brussels</current_ou_name>", result["instance_xml"])
        self.assertEqual(result["instance_files"], ["photo.jpg"])
        self.assertTrue(result["is_edit"])

    def test_preview_only_for_an_account_without_the_flag(self):
        session = WebFormSession(form_id=self.form.id, project_id=self.project.id).sign()

        with_flag = self.assertJSONResponse(self.client.get(f"/api/webforms/{session}/"), status.HTTP_200_OK)
        self.account.feature_flags.remove(self.webforms_flag)
        tester_preview = self.assertJSONResponse(self.client.get(f"/api/webforms/{session}/"), status.HTTP_200_OK)

        self.assertFalse(with_flag["is_preview"])
        self.assertTrue(tester_preview["is_preview"])

    def test_invalid_token_is_forbidden(self):
        response = self.client.get("/api/webforms/not-a-token/")

        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_instance_file_is_only_served_to_the_session_of_its_submission(self):
        instance = self.create_instance()
        other_instance = self.create_instance(name="Other answer", period="2026Q3")
        m.InstanceFile.objects.create(instance=instance, name="photo.jpg", file=SimpleUploadedFile("photo.jpg", b"jpg"))
        own_session = WebFormSession(form_id=self.form.id, instance_id=instance.id).sign()
        other_session = WebFormSession(form_id=self.form.id, instance_id=other_instance.id).sign()

        own = self.client.get(f"/api/webforms/{own_session}/instance_files/photo.jpg")
        other = self.client.get(f"/api/webforms/{other_session}/instance_files/photo.jpg")

        self.assertEqual(own.status_code, status.HTTP_200_OK)
        self.assertEqual(b"".join(own.streaming_content), b"jpg")
        self.assertEqual(other.status_code, status.HTTP_404_NOT_FOUND)

    def assertServedAsDownload(self, response, file_name, content_type, content):
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(b"".join(response.streaming_content), content)
        self.assertEqual(response["Content-Type"], content_type, f"{file_name} content type")
        self.assertEqual(response["Content-Disposition"], f'attachment; filename="{file_name}"')
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Content-Security-Policy"], "sandbox")

    def test_instance_files_are_downloads_and_only_media_keep_their_content_type(self):
        instance = self.create_instance()
        files = {
            "photo.jpg": "image/jpeg",
            "voice.mp3": "audio/mpeg",
            "page.html": "application/octet-stream",
            "drawing.svg": "application/octet-stream",
            "data.xml": "application/octet-stream",
            "no_extension": "application/octet-stream",
        }
        for name in files:
            m.InstanceFile.objects.create(instance=instance, name=name, file=SimpleUploadedFile(name, name.encode()))
        session = WebFormSession(form_id=self.form.id, instance_id=instance.id).sign()

        for name, content_type in files.items():
            with self.subTest(file=name):
                response = self.client.get(f"/api/webforms/{session}/instance_files/{name}")
                self.assertServedAsDownload(response, name, content_type, name.encode())

    def test_form_attachment_is_a_download(self):
        m.FormAttachment.objects.create(
            form=self.form, name="villages.csv", md5="belgium", file=SimpleUploadedFile("villages.csv", b"name\nGhent")
        )
        session = WebFormSession(form_id=self.form.id).sign()

        response = self.client.get(f"/api/webforms/{session}/attachments/villages.csv")

        self.assertServedAsDownload(response, "villages.csv", "application/octet-stream", b"name\nGhent")

    def test_page_renders_the_form_container(self):
        session = WebFormSession(form_id=self.form.id)

        response = self.client.get(f"/dashboard/webforms/{session.sign()}/")

        self.assertContains(response, f'data-api-url="/api/webforms/{session.sign()}/"')

    def test_page_with_invalid_token_shows_an_error(self):
        response = self.client.get("/dashboard/webforms/not-a-token/")

        self.assertContains(response, "Invalid link.", status_code=status.HTTP_403_FORBIDDEN)


class WebFormOrgUnitPickerTestCase(WebFormsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        version = cls.account.default_version
        valid = m.OrgUnit.VALIDATION_VALID
        cls.region_type = m.OrgUnitType.objects.create(name="Region", short_name="REG")
        cls.facility_type = m.OrgUnitType.objects.create(name="Health facility", short_name="HF")
        for org_unit_type in [cls.region_type, cls.facility_type]:
            org_unit_type.projects.add(cls.project)
        cls.flanders = m.OrgUnit.objects.create(
            name="Flanders", org_unit_type=cls.region_type, version=version, validation_status=valid
        )
        cls.wallonia = m.OrgUnit.objects.create(
            name="Wallonia", org_unit_type=cls.region_type, version=version, validation_status=valid
        )
        cls.ghent = m.OrgUnit.objects.create(
            name="Ghent health centre",
            org_unit_type=cls.facility_type,
            parent=cls.flanders,
            version=version,
            validation_status=valid,
        )
        cls.namur = m.OrgUnit.objects.create(
            name="Namur health centre",
            org_unit_type=cls.facility_type,
            parent=cls.wallonia,
            version=version,
            validation_status=valid,
        )
        m.OrgUnit.objects.create(
            name="Liege health centre (new)",
            org_unit_type=cls.facility_type,
            parent=cls.wallonia,
            version=version,
            validation_status=m.OrgUnit.VALIDATION_NEW,
        )
        cls.form.form_versions.update(form_descriptor=PICKER_FORM_DESCRIPTOR)
        france_version = cls.other_org_unit.version
        cls.other_account.default_version = france_version
        cls.other_account.save()
        m.OrgUnit.objects.create(
            name="Lille health centre",
            org_unit_type=cls.facility_type,
            version=france_version,
            validation_status=valid,
        )

    def get(self, path, session=None, **params):
        session = session or WebFormSession(form_id=self.form.id, project_id=self.project.id)
        response = self.client.get(f"/api/webforms/{session.sign()}/orgunits/{path}", params)
        return self.assertJSONResponse(response, status.HTTP_200_OK)

    def names(self, org_units) -> list:
        return [org_unit["name"] for org_unit in org_units]

    def user_session(self, *org_units) -> WebFormSession:
        self.user.iaso_profile.org_units.set(org_units)
        return WebFormSession(form_id=self.form.id, project_id=self.project.id, user_id=self.user.id)

    def test_tree_roots_are_the_account_roots(self):
        with self.assertNumQueries(3):
            # form version descriptor (has a picker), project + account, root org units with their children count
            roots = self.get("tree/", validation_status="VALID")

        self.assertEqual(self.names(roots), ["Flanders", "Wallonia"])  # Brussels is NEW
        self.assertEqual(
            roots[0],
            {
                "id": self.flanders.id,
                "name": "Flanders",
                "validation_status": "VALID",
                "has_children": True,
                "org_unit_type_id": self.region_type.id,
                "org_unit_type_short_name": "REG",
            },
        )

    def test_tree_children_only_valid_ones(self):
        children = self.get("tree/", parent_id=self.wallonia.id, validation_status="VALID")

        self.assertEqual(self.names(children), ["Namur health centre"])

    def test_tree_roots_of_a_user_are_their_org_units(self):
        roots = self.get("tree/", self.user_session(self.wallonia), validation_status="VALID")

        self.assertEqual(self.names(roots), ["Wallonia"])

    def test_tree_of_the_form_account_without_project_in_the_session(self):
        roots = self.get("tree/", WebFormSession(form_id=self.form.id), validation_status="VALID")

        self.assertEqual(self.names(roots), ["Flanders", "Wallonia"])  # Brussels is NEW

    def test_search_in_the_account_only(self):
        results = self.get("tree/search", search="health", validation_status="VALID")["results"]

        self.assertEqual(self.names(results), ["Ghent health centre", "Namur health centre"])

    def test_search_within_the_user_org_units(self):
        results = self.get("tree/search/", self.user_session(self.wallonia), search="health")["results"]

        self.assertEqual(self.names(results), ["Liege health centre (new)", "Namur health centre"])

    def test_org_unit_with_its_ancestors(self):
        org_unit = self.get(f"{self.ghent.id}/")

        self.assertEqual(
            org_unit,
            {
                "id": self.ghent.id,
                "name": "Ghent health centre",
                "validation_status": "VALID",
                "org_unit_type_id": self.facility_type.id,
                "org_unit_type_name": "Health facility",
                "parent": {
                    "id": self.flanders.id,
                    "name": "Flanders",
                    "validation_status": "VALID",
                    "org_unit_type_id": self.region_type.id,
                    "org_unit_type_name": "Region",
                    "parent": None,
                },
            },
        )

    def test_org_unit_out_of_the_session_scope_is_not_found(self):
        lille = m.OrgUnit.objects.get(name="Lille health centre")
        session = WebFormSession(form_id=self.form.id, project_id=self.project.id).sign()

        other_account = self.client.get(f"/api/webforms/{session}/orgunits/{lille.id}/")
        outside_user_org_units = self.client.get(
            f"/api/webforms/{self.user_session(self.wallonia).sign()}/orgunits/{self.ghent.id}/"
        )

        self.assertJSONResponse(other_account, status.HTTP_404_NOT_FOUND)
        self.assertJSONResponse(outside_user_org_units, status.HTTP_404_NOT_FOUND)

    def assertOrgUnitEndpointsNotFound(self, session):
        for path in ["tree/", "tree/search/?search=health", f"{self.ghent.id}/"]:
            with self.subTest(path=path):
                response = self.client.get(f"/api/webforms/{session.sign()}/orgunits/{path}")

                self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_form_without_picker_lists_no_org_unit(self):
        self.form.form_versions.update(form_descriptor=FORM_DESCRIPTOR)

        self.assertOrgUnitEndpointsNotFound(WebFormSession(form_id=self.form.id))

    def test_form_version_of_the_session_decides(self):
        without_picker = m.FormVersion.objects.create(
            form=self.form,
            version_id="1",
            file=SimpleUploadedFile("belgium_survey_v1.xml", FORM_XML.encode()),
            form_descriptor=FORM_DESCRIPTOR,
        )
        m.FormVersion.objects.filter(id=without_picker.id).update(created_at=timezone.now() - timedelta(days=30))

        self.assertOrgUnitEndpointsNotFound(WebFormSession(form_id=self.form.id, form_version_id=without_picker.id))
        self.get("tree/", WebFormSession(form_id=self.form.id))  # the latest version has the picker

    def test_invalid_token_is_forbidden(self):
        for path in ["tree/", "tree/search", f"{self.ghent.id}/"]:
            with self.subTest(path=path):
                response = self.client.get(f"/api/webforms/not-a-token/orgunits/{path}")

                self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_definition_lists_the_pickers_and_barcodes(self):
        form_version = self.form.form_versions.get()
        form_version.file = SimpleUploadedFile("belgium_referral.xml", PICKER_FORM_XML)
        form_version.save()
        session = WebFormSession(form_id=self.form.id)

        result = self.assertJSONResponse(self.client.get(f"/api/webforms/{session.sign()}/"), status.HTTP_200_OK)

        self.assertEqual(result["barcode_questions"], ["/data/card"])
        self.assertEqual(
            result["org_unit_pickers"],
            [
                {
                    "ref": "/data/site/facility",
                    "action": "org.bluesquare.iaso.action.pick_ou",
                    "fields": {"id": "ou_id", "name": "ou_name"},
                    "ou_types": ["Health facility"],
                    "excluded_ou_types": [],
                    "allowed_type_ids": [self.facility_type.id],
                }
            ],
        )


class WebFormSubmissionTestCase(WebFormsTestCase):
    def test_create_saves_the_submission_with_session_context(self):
        session = WebFormSession(
            form_id=self.form.id,
            org_unit_id=self.org_unit.id,
            period="2026Q4",
            project_id=self.project.id,
            user_id=self.user.id,
        )

        response = self.post_submission(
            session,
            submission_xml("new-uuid", "Belgium answer", photo="photo.jpg"),
            **{"photo.jpg": SimpleUploadedFile("photo.jpg", b"jpg")},
        )

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        instance = m.Instance.objects.get(id=result["instance_id"])
        self.assertEqual(result["return_url"], f"/dashboard/forms/submission/instanceId/{instance.id}")
        self.assertEqual(
            (instance.uuid, instance.org_unit, instance.period, instance.project, instance.created_by),
            ("new-uuid", self.org_unit, "2026Q4", self.project, self.user),
        )
        self.assertEqual(instance.json["name"], "Belgium answer")
        self.assertEqual(list(instance.instancefile_set.values_list("name", flat=True)), ["photo.jpg"])
        self.assertEqual(Modification.objects.filter(object_id=str(instance.id)).count(), 1)

    def test_anonymous_create_has_no_author_and_no_return_url(self):
        session = WebFormSession(form_id=self.form.id, org_unit_id=self.org_unit.id, project_id=self.project.id)

        response = self.post_submission(session, submission_xml("anonymous-uuid", "Anonymous answer"))

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertIsNone(result["return_url"])
        self.assertIsNone(m.Instance.objects.get(id=result["instance_id"]).created_by)

    def test_create_refuses_a_second_submission_for_a_single_per_period_form(self):
        self.create_instance(period="2026Q4")
        session = WebFormSession(form_id=self.form.id, org_unit_id=self.org_unit.id, period="2026Q4")

        response = self.post_submission(session, submission_xml("duplicate-uuid", "Duplicate"))

        self.assertJSONResponse(response, status.HTTP_409_CONFLICT)
        self.assertFalse(m.Instance.objects.filter(uuid="duplicate-uuid").exists())

    def test_edit_updates_answers_and_soft_deletes_replaced_files(self):
        instance = self.create_instance()
        old_photo = m.InstanceFile.objects.create(
            instance=instance, name="old.jpg", file=SimpleUploadedFile("old.jpg", b"jpg")
        )
        editor = self.create_user_with_profile(username="belgian_editor", account=self.account)
        session = WebFormSession(
            form_id=self.form.id, instance_id=instance.id, user_id=editor.id, return_url=RETURN_URL
        )

        response = self.post_submission(
            session,
            submission_xml("edited-uuid", "Edited answer", photo="new.jpg", deprecated_uuid=instance.uuid),
            **{"new.jpg": SimpleUploadedFile("new.jpg", b"jpg")},
        )

        result = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(result, {"instance_id": instance.id, "return_url": RETURN_URL})
        instance.refresh_from_db()
        old_photo.refresh_from_db()
        self.assertEqual(instance.json["name"], "Edited answer")
        self.assertEqual((instance.created_by, instance.last_modified_by), (self.user, editor))
        self.assertTrue(old_photo.deleted)
        self.assertTrue(instance.instancefile_set.filter(name="new.jpg", deleted=False).exists())
        modification = Modification.objects.get(object_id=str(instance.id))
        self.assertEqual(modification.past_value[0]["fields"]["json"]["name"], "Belgium answer")

    def test_edit_of_a_deleted_submission_is_not_found(self):
        instance = self.create_instance()
        instance.soft_delete()
        session = WebFormSession(form_id=self.form.id, instance_id=instance.id)

        response = self.post_submission(session, submission_xml("edited-uuid", "Edited answer"))

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_submission_without_xml_is_a_bad_request(self):
        session = WebFormSession(form_id=self.form.id)

        response = self.client.post(f"/api/webforms/{session.sign()}/submission/", {}, format="multipart")

        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)


class WebFormSubmissionPageTestCase(WebFormsTestCase):
    """/dashboard/webforms/submissions/<uuid>/: readable address for logged-in users, creates the submission with
    this uuid once, then edits it"""

    NEW_UUID = "0b5c3f4e-8d2a-4c1e-9f6b-2a7d8e9c1b3a"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        version = cls.org_unit.version
        cls.health_facility = m.OrgUnitType.objects.create(name="Health facility", short_name="HF")
        cls.ixelles = m.OrgUnit.objects.create(
            name="Ixelles", parent=cls.org_unit, version=version, org_unit_type=cls.health_facility
        )
        cls.antwerp = m.OrgUnit.objects.create(name="Antwerp", version=version, org_unit_type=cls.health_facility)
        cls.brussels_user = cls.create_user_with_profile(
            username="brussels", account=cls.account, permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION]
        )
        cls.brussels_user.iaso_profile.org_units.add(cls.org_unit)
        cls.reader = cls.create_user_with_profile(username="reader", account=cls.account, permissions=[])

    def open_page(self, instance_uuid, user=None, **params):
        self.client.force_login(user or self.user)
        return self.client.get(f"{SUBMISSION_PAGE}{instance_uuid}/", params)

    def page_session(self, response) -> WebFormSession:
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        token = re.search(r'data-api-url="/api/webforms/([^/"]+)/"', response.content.decode()).group(1)
        return WebFormSession.load(token)

    def assertPageError(self, response, status_code, message):
        self.assertContains(response, message, status_code=status_code)
        self.assertNotContains(response, "data-api-url", status_code=status_code)

    def create_params(self, **params):
        return {"form_id": self.form.id, "org_unit_id": self.org_unit.id, "period": "2026Q4", **params}

    def test_new_uuid_opens_a_create_with_this_uuid(self):
        session = self.page_session(self.open_page(self.NEW_UUID, **self.create_params(return_url=RETURN_URL)))

        self.assertEqual(
            session,
            WebFormSession(
                form_id=self.form.id,
                org_unit_id=self.org_unit.id,
                period="2026Q4",
                project_id=self.project.id,
                user_id=self.user.id,
                return_url=RETURN_URL,
                instance_uuid=self.NEW_UUID,
            ),
        )
        self.assertFalse(m.Instance.objects.exists(), "the instance is only created on submission")

    def test_sending_twice_saves_one_submission_with_the_page_uuid(self):
        self.form.single_per_period = False  # only the uuid tells it's the same submission
        self.form.save()
        session = self.page_session(self.open_page(self.NEW_UUID, **self.create_params()))

        first = self.post_submission(session, submission_xml("uuid-of-web-forms", "Belgium answer"))
        second = self.post_submission(session, submission_xml("uuid-of-web-forms", "Belgium answer"))

        instance = m.Instance.objects.get(id=self.assertJSONResponse(first, status.HTTP_201_CREATED)["instance_id"])
        self.assertEqual(
            self.assertJSONResponse(second, status.HTTP_409_CONFLICT), {"error": "This submission was already sent"}
        )
        self.assertEqual(m.Instance.objects.count(), 1)
        self.assertEqual(instance.uuid, self.NEW_UUID)
        self.assertEqual(instance.json["instanceID"], f"uuid:{self.NEW_UUID}", "the XML carries the page uuid")

    def test_page_opened_again_after_sending_edits_the_submission(self):
        session = self.page_session(self.open_page(self.NEW_UUID, **self.create_params()))
        result = self.assertJSONResponse(
            self.post_submission(session, submission_xml("uuid-of-web-forms", "Belgium answer")),
            status.HTTP_201_CREATED,
        )

        reopened = self.page_session(self.open_page(self.NEW_UUID, **self.create_params(org_unit_id=self.ixelles.id)))

        self.assertEqual(reopened.instance_id, result["instance_id"], "query parameters ignored once it exists")
        self.assertIsNone(reopened.instance_uuid)

    def test_existing_submission_is_edited(self):
        instance = self.create_instance()

        session = self.page_session(self.open_page(instance.uuid, form_version_id=instance.form_version_id))

        self.assertEqual(
            (session.instance_id, session.user_id, session.form_version_id),
            (instance.id, self.user.id, instance.form_version_id),
        )

    def test_submission_out_of_reach_is_not_found_and_never_created_again(self):
        instance = self.create_instance()
        france_user = self.create_user_with_profile(
            username="french",
            account=self.other_account,
            permissions=[CORE_SUBMISSIONS_UPDATE_PERMISSION, CORE_WEBFORMS_PERMISSION],
        )
        antwerp_instance = self.create_instance(name="Antwerp answer")
        antwerp_instance.org_unit = self.antwerp
        antwerp_instance.save()
        deleted = self.create_instance(name="Deleted answer")
        deleted.soft_delete()
        for i, submission in enumerate([instance, antwerp_instance, deleted]):
            submission.uuid = f"0b5c3f4e-8d2a-4c1e-9f6b-2a7d8e9c1b3{i}"  # a real uuid: nothing else refuses a create
            submission.save()

        cases = [
            ("another account", instance.uuid, france_user),
            ("outside the user's tree", antwerp_instance.uuid, self.brussels_user),
            ("deleted", deleted.uuid, self.user),
        ]
        for case, instance_uuid, user in cases:
            with self.subTest(case):
                response = self.open_page(instance_uuid, user, **self.create_params(form_id=self.other_form.id))
                self.assertPageError(response, status.HTTP_404_NOT_FOUND, "No such submission")

    def test_edit_needs_the_update_permission(self):
        instance = self.create_instance()

        self.assertPageError(
            self.open_page(instance.uuid, self.reader),
            status.HTTP_403_FORBIDDEN,
            "You are not allowed to edit submissions",
        )

    def test_create_refuses_what_the_user_cannot_fill(self):
        self.form.org_unit_types.add(self.health_facility)
        no_period_form = m.Form.objects.create(name="Belgium registry", form_id="belgium_registry")
        no_period_form.projects.add(self.project)
        cases = [
            ("not a uuid", "not-a-uuid", {}, self.user, 404, "No such submission"),
            ("form of another account", self.NEW_UUID, {"form_id": self.other_form.id}, self.user, 404, "No such form"),
            ("org unit of another account", self.NEW_UUID, {"org_unit_id": self.other_org_unit.id}, self.user, 404, "No such org unit or not allowed"),
            ("org unit outside the user's tree", self.NEW_UUID, {"org_unit_id": self.antwerp.id}, self.brussels_user, 404, "No such org unit or not allowed"),
            ("org unit type not of the form", self.NEW_UUID, {"org_unit_id": self.org_unit.id}, self.user, 400, "This form can&#x27;t be filled for this type of org unit"),
            ("period of another type", self.NEW_UUID, {"org_unit_id": self.ixelles.id, "period": "202612"}, self.user, 400, "period must be a QUARTER period"),
            ("not a period", self.NEW_UUID, {"org_unit_id": self.ixelles.id, "period": "Q4"}, self.user, 400, "period must be a QUARTER period"),
            ("period for a form without", self.NEW_UUID, {"form_id": no_period_form.id, "org_unit_id": self.ixelles.id}, self.user, 400, "This form has no period"),
            ("return_url not http(s)", self.NEW_UUID, {"org_unit_id": self.ixelles.id, "return_url": "javascript:alert(1)"}, self.user, 400, "return_url must be an http(s) url"),
        ]  # fmt: skip
        for case, instance_uuid, params, user, status_code, message in cases:
            with self.subTest(case):
                response = self.open_page(instance_uuid, user, **self.create_params(**params))
                self.assertPageError(response, status_code, message)

    def test_create_of_a_single_per_period_form_goes_to_the_existing_submission(self):
        existing = self.create_instance(period="2026Q4")

        response = self.open_page(self.NEW_UUID, **self.create_params(return_url=RETURN_URL))

        self.assertRedirects(
            response,
            f"{SUBMISSION_PAGE}{existing.uuid}/?{urlencode({'return_url': RETURN_URL})}",
            fetch_redirect_response=False,
        )

    def test_create_without_period_is_allowed(self):
        session = self.page_session(self.open_page(self.NEW_UUID, form_id=self.form.id, org_unit_id=self.org_unit.id))

        self.assertIsNone(session.period)

    def test_login_required(self):
        response = self.client.get(f"{SUBMISSION_PAGE}{self.NEW_UUID}/", self.create_params())

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertTrue(response.url.startswith(f"/login?next={SUBMISSION_PAGE}{self.NEW_UUID}/"), response.url)

    def test_account_without_web_forms(self):
        self.account.feature_flags.remove(self.webforms_flag)

        self.assertPageError(
            self.open_page(self.NEW_UUID, **self.create_params()),
            status.HTTP_403_FORBIDDEN,
            "Web-forms are not enabled for your account",
        )

    def test_uuid_shared_by_several_submissions(self):
        first = self.create_instance()
        m.Instance.objects.create(form=self.form, project=self.project, org_unit=self.org_unit, uuid=first.uuid)
        self.client.force_authenticate(self.user)

        edit = self.assertJSONResponse(self.client.get(f"/api/enketo/edit/{first.uuid}/"), status.HTTP_201_CREATED)

        self.assertNotIn(SUBMISSION_PAGE, edit["edit_url"], "the dashboard gets a signed link to the first one")
        self.assertEqual(self.session_from_url(edit["edit_url"]).instance_id, first.id)
        self.assertPageError(self.open_page(first.uuid), status.HTTP_409_CONFLICT, "Several submissions have this id")

    def test_dashboard_edit_of_a_submission_outside_the_user_tree_is_not_found(self):
        antwerp_instance = self.create_instance(name="Antwerp answer")
        antwerp_instance.org_unit = self.antwerp
        antwerp_instance.save()
        self.client.force_authenticate(self.brussels_user)

        response = self.client.get(f"/api/enketo/edit/{antwerp_instance.uuid}/")

        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)


class WebFormSubmissionDuplicateTestCase(WebFormsTestCase):
    def test_signed_link_create_sent_twice_saves_one_submission(self):
        self.form.single_per_period = False  # only the uuid tells it's the same submission
        self.form.save()
        session = WebFormSession(form_id=self.form.id, org_unit_id=self.org_unit.id, project_id=self.project.id)

        self.assertJSONResponse(
            self.post_submission(session, submission_xml("sent-twice", "A")), status.HTTP_201_CREATED
        )
        second = self.post_submission(session, submission_xml("sent-twice", "A"))

        self.assertJSONResponse(second, status.HTTP_409_CONFLICT)
        self.assertEqual(m.Instance.objects.filter(uuid="sent-twice").count(), 1)
