import json
import urllib.parse

from urllib.parse import parse_qs

import responses

from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework import status

from hat.audit.models import INSTANCE_API, Modification
from iaso import models as m
from iaso.api.enketo import is_allowed_return_url
from iaso.enketo.enketo_xml import (
    MAX_PARENTS,
    ORG_UNIT_INJECTABLE_QUESTION_NAMES,
    build_substitutions,
    extract_xml_instance_from_form_xml,
    group_name_token,
    inject_instance_id_in_form,
    inject_xml_find_uuid,
    max_parent_index,
)
from iaso.models import Instance, InstanceFile
from iaso.odk import parsing
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION, CORE_SUBMISSIONS_UPDATE_PERMISSION
from iaso.test import APITestCase
from iaso.tests.utils.query_profiler import QueryProfiler
from iaso.webforms.session import ENKETO_FEATURE_FLAG


User = get_user_model()

enketo_test_settings = {
    "ENKETO_API_TOKEN": "ENKETO_API_TOKEN_TEST",
    "ENKETO_URL": "https://enketo_url.host.test",
    "ENKETO_API_SURVEY_PATH": "/api_v2/survey",
    "ENKETO_API_INSTANCE_PATH": "/api_v2/instance",
}


def load_dhis2_fixture(mapping_file):
    with open("./iaso/tests/fixtures/dhis2/" + mapping_file) as json_file:
        return json.load(json_file)


def build_form_mapping():
    return {
        "data_set_id": "DATASET_DHIS2_ID",
        "question_mappings": {
            "Ident_nom_responsable": {"id": "DE_DHIS2_ID", "valueType": "TEXT"},
            "_version": {"id": "DE_DHIS2_ID", "valueType": "TEXT"},
        },
    }


INVALID_RETURN_URLS = [
    "javascript:alert(document.cookie)",
    "JavaScript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "//evil.example.org/",
    "ftp://files.example.org/",
    "https:no-host",
    "http://[::1",
]


class IsAllowedReturnUrlTestCase(SimpleTestCase):
    def test_http_and_https_urls_with_a_host_are_allowed(self):
        for return_url in ["https://dhis2.example.org/dhis-web-dataentry/?ou=abc#x", "http://localhost:8081/thanks"]:
            with self.subTest(return_url=return_url):
                self.assertTrue(is_allowed_return_url(return_url))

    def test_other_schemes_and_urls_without_host_are_refused(self):
        for return_url in [
            *INVALID_RETURN_URLS,
            "/dashboard/forms/",
            "dhis2.example.org",
            123,
            ["https://example.org"],
        ]:
            with self.subTest(return_url=return_url):
                self.assertFalse(is_allowed_return_url(return_url))


class EnketoAPITestCase(APITestCase):
    # Set by setUpTestData
    form_1: m.Form
    project: m.Project
    jedi_council_corruscant: m.OrgUnit
    jedi_council: m.OrgUnit
    yoda: User
    gunther: User

    @classmethod
    def setUpTestData(cls):
        star_wars = m.Account.objects.create(name="Star Wars")
        # these tests cover the Enketo flow, accounts without the flag get ODK web-forms (see test_webforms)
        enketo_flag, _ = m.AccountFeatureFlag.objects.get_or_create(
            code=ENKETO_FEATURE_FLAG, defaults={"name": "Enketo"}
        )
        star_wars.feature_flags.add(enketo_flag)

        credentials, creds_created = m.ExternalCredentials.objects.get_or_create(
            name="Test export api", url="https://dhis2.com", login="admin", password="whocares", account=star_wars
        )

        sw_source = m.DataSource.objects.create(name="Evil Empire", credentials=credentials)
        cls.sw_source = sw_source
        sw_version = m.SourceVersion.objects.create(data_source=sw_source, number=1)
        star_wars.default_version = sw_version
        star_wars.save()

        cls.yoda = cls.create_user_with_profile(
            username="yoda", account=star_wars, permissions=[CORE_FORMS_PERMISSION, CORE_SUBMISSIONS_UPDATE_PERMISSION]
        )
        cls.gunther = cls.create_user_with_profile(
            username="gunther", account=star_wars, permissions=[CORE_FORMS_PERMISSION]
        )

        cls.jedi_council = m.OrgUnitType.objects.create(name="Jedi Council", short_name="Cnc")

        cls.jedi_council_corruscant = m.OrgUnit.objects.create(
            name="Corruscant Jedi Council", source_ref="dw234q", version=sw_version
        )

        cls.project = m.Project.objects.create(
            name="Hydroponic gardens", app_id="stars.empire.agriculture.hydroponics", account=star_wars
        )

        cls.form_1 = m.Form.objects.create(
            name="Hydroponics study", form_id="hydro_1", period_type=m.MONTH, single_per_period=True
        )

        with open("iaso/tests/fixtures/form_rapide_1666691000.xml") as f:
            cls.form_version_1 = m.FormVersion.objects.create(
                form=cls.form_1,
                version_id="1",
                file=UploadedFile(f),
            )

        cls.create_form_instance(
            form=cls.form_1, period="202001", org_unit=cls.jedi_council_corruscant, project=cls.project, uuid="uuid-1"
        )

        cls.project.unit_types.add(cls.jedi_council)
        cls.project.forms.add(cls.form_1)
        cls.project.save()
        cls.maxDiff = None

        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as modified_xml:
            instance = cls.form_1.instances.first()
            instance.file = SimpleUploadedFile("file.txt", modified_xml.read().encode())
            instance.get_and_save_json_of_xml()

    def test_when_anonymous_edit_url_permission_denied_(self):
        """GET /api/enketo/edit/{uuid}/"""
        instance = self.form_1.instances.first()
        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_when_authenticated_edit_url_and_no_enketo_server_should_return_an_error(
        self,
    ):
        """GET /api/enketo/edit/{uuid}/"""
        instance = self.form_1.instances.first()
        self.client.force_authenticate(self.yoda)
        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/")
        resp = response.json()
        self.assertEqual({"error": "Enketo is not available"}, resp)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_when_authenticated_edit_url_should_return_an_enketo_url(self):
        """GET /api/enketo/edit/{uuid}/"""
        instance = self.form_1.instances.first()

        self.client.force_authenticate(self.yoda)
        enketo_contents = []

        def request_callback(request):
            enketo_contents.append(urllib.parse.unquote(request.body))
            return (200, {}, json.dumps({"edit_url": "https://enketo_url.host.test/something"}))

        responses.add_callback(
            responses.POST,
            "https://enketo_url.host.test/api_v2/instance",
            callback=request_callback,
            content_type="application/json",
        )

        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/")
        resp = response.json()

        self.assertEqual(resp, {"edit_url": "https://enketo_url.host.test/something"})
        expected = f'form_id={instance.uuid}&server_url=http://testserver/api/enketo&instance=<PLAN_INT_CAR_FOSA+xmlns:h="http://www.w3.org/1999/xhtml"+xmlns:jr="http://openrosa.org/javarosa"+xmlns:xsd="http://www.w3.org/2001/XMLSchema"+xmlns:ev="http://www.w3.org/2001/xml-events"+xmlns:orx="http://openrosa.org/xforms"+xmlns:odk="http://www.opendatakit.org/xforms"+id="PLAN_CAR_FOSA"+version="1"+iasoInstance="{instance.id}"><formhub><uuid>385689b3b55f4739b80dcba5540c5f87</uuid></formhub><start>2019-12-02T14:07:52.465+01:00</start><end>2019-12-02T14:10:11.380+01:00</end><today>2019-12-02</today><deviceid>358544083104930</deviceid><subscriberid>206300001285696</subscriberid><imei>358544083104930</imei><simserial>8932030000106638166</simserial><phonenumber/><user_name>Tttt</user_name><region>UnCrC8p12UN</region><prefecture>IJoQdfGfYsC</prefecture><district>tSs16aZvMD4</district><sous-prefecture>drMs7e3pDFZ</sous-prefecture><fosa>FeNjVewpswJ</fosa><year>2019</year><quarter>1</quarter><Ident_type_structure>ce</Ident_type_structure><Ident_type_services>serv_prot</Ident_type_services><Ident_type_serv_medical>0</Ident_type_serv_medical><Ident_type_serv_protect>1</Ident_type_serv_protect><Ident_type_serv_jurid>0</Ident_type_serv_jurid><Ident_type_serv_psycho>0</Ident_type_serv_psycho><Ident_type_serv_educ>0</Ident_type_serv_educ><Ident_type_serv_recope>0</Ident_type_serv_recope><Ident_type_serv_club>0</Ident_type_serv_club><Ident_statut>ong</Ident_statut><Ident_eau_courante>1</Ident_eau_courante><Ident_electricite>0</Ident_electricite><Ident_nom_responsable>Chggh</Ident_nom_responsable><Ident_telephone>256</Ident_telephone><fermeture_structure>sam</fermeture_structure><Ident_ferm_lundi>0</Ident_ferm_lundi><Ident_ferm_mardi>0</Ident_ferm_mardi><Ident_ferm_mercredi>0</Ident_ferm_mercredi><Ident_ferm_jeudi>0</Ident_ferm_jeudi><Ident_ferm_vendredi>0</Ident_ferm_vendredi><Ident_ferm_samedi>1</Ident_ferm_samedi><Ident_ferm_dim>0</Ident_ferm_dim><Ident_ferm_aucun>0</Ident_ferm_aucun><Ident_serv_cout>0</Ident_serv_cout><Ident_type_batiment>sem_dur</Ident_type_batiment><imgUrl>1575292156137.jpg</imgUrl><gps>50.8367386+4.40093901+123.56201171875+49.312</gps><meta><instanceID>uuid:7ff9b3b4-9404-4702-bbe4-efe2407aef02</instanceID><editUserID>{self.yoda.id}</editUserID></meta></PLAN_INT_CAR_FOSA>&instance_id=7ff9b3b4-9404-4702-bbe4-efe2407aef02&return_url=http://testserver/api/enketo/edit/uuid-1/'
        from urllib.parse import parse_qs

        parsed_actual = parse_qs(enketo_contents[0])["instance"][0]
        parsed_expected = parse_qs(expected)["instance"][0]
        self.assertEqual(
            parsed_actual,
            parsed_expected,
        )

        self.assertEqual(
            enketo_contents[0],
            expected,
        )

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_when_authenticated_edit_url_should_return_an_enketo_url_with_existing_attachments(self):
        """GET /api/enketo/edit/{uuid}/"""
        instance = self.form_1.instances.first()
        uploaded_file = SimpleUploadedFile(
            name="test.txt",
            content=b"hello world",
            content_type="text/plain",
        )
        instance_file = InstanceFile.objects.create(
            instance=instance,
            name="test.txt",
            file=uploaded_file,
        )

        self.client.force_authenticate(self.yoda)
        enketo_contents = []

        def request_callback(request):
            enketo_contents.append(urllib.parse.unquote(request.body))
            return (200, {}, json.dumps({"edit_url": "https://enketo_url.host.test/something"}))

        responses.add_callback(
            responses.POST,
            "https://enketo_url.host.test/api_v2/instance",
            callback=request_callback,
            content_type="application/json",
        )

        timezone.now().strftime("%Y_%m")

        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/")
        resp = response.json()

        self.assertEqual(resp, {"edit_url": "https://enketo_url.host.test/something"})
        expected = "".join(
            [
                f"form_id={instance.uuid}&server_url=http://testserver/api/enketo",
                f'&instance=<PLAN_INT_CAR_FOSA+xmlns:h="http://www.w3.org/1999/xhtml"+xmlns:jr="http://openrosa.org/javarosa"+xmlns:xsd="http://www.w3.org/2001/XMLSchema"+xmlns:ev="http://www.w3.org/2001/xml-events"+xmlns:orx="http://openrosa.org/xforms"+xmlns:odk="http://www.opendatakit.org/xforms"+id="PLAN_CAR_FOSA"+version="1"+iasoInstance="{instance.id}"><formhub><uuid>385689b3b55f4739b80dcba5540c5f87</uuid></formhub><start>2019-12-02T14:07:52.465+01:00</start><end>2019-12-02T14:10:11.380+01:00</end><today>2019-12-02</today><deviceid>358544083104930</deviceid><subscriberid>206300001285696</subscriberid><imei>358544083104930</imei><simserial>8932030000106638166</simserial><phonenumber/><user_name>Tttt</user_name><region>UnCrC8p12UN</region><prefecture>IJoQdfGfYsC</prefecture><district>tSs16aZvMD4</district><sous-prefecture>drMs7e3pDFZ</sous-prefecture><fosa>FeNjVewpswJ</fosa><year>2019</year><quarter>1</quarter><Ident_type_structure>ce</Ident_type_structure><Ident_type_services>serv_prot</Ident_type_services><Ident_type_serv_medical>0</Ident_type_serv_medical><Ident_type_serv_protect>1</Ident_type_serv_protect><Ident_type_serv_jurid>0</Ident_type_serv_jurid><Ident_type_serv_psycho>0</Ident_type_serv_psycho><Ident_type_serv_educ>0</Ident_type_serv_educ><Ident_type_serv_recope>0</Ident_type_serv_recope><Ident_type_serv_club>0</Ident_type_serv_club><Ident_statut>ong</Ident_statut><Ident_eau_courante>1</Ident_eau_courante><Ident_electricite>0</Ident_electricite><Ident_nom_responsable>Chggh</Ident_nom_responsable><Ident_telephone>256</Ident_telephone><fermeture_structure>sam</fermeture_structure><Ident_ferm_lundi>0</Ident_ferm_lundi><Ident_ferm_mardi>0</Ident_ferm_mardi><Ident_ferm_mercredi>0</Ident_ferm_mercredi><Ident_ferm_jeudi>0</Ident_ferm_jeudi><Ident_ferm_vendredi>0</Ident_ferm_vendredi><Ident_ferm_samedi>1</Ident_ferm_samedi><Ident_ferm_dim>0</Ident_ferm_dim><Ident_ferm_aucun>0</Ident_ferm_aucun><Ident_serv_cout>0</Ident_serv_cout><Ident_type_batiment>sem_dur</Ident_type_batiment><imgUrl>1575292156137.jpg</imgUrl><gps>50.8367386+4.40093901+123.56201171875+49.312</gps><meta><instanceID>uuid:7ff9b3b4-9404-4702-bbe4-efe2407aef02</instanceID><editUserID>{self.yoda.id}</editUserID></meta></PLAN_INT_CAR_FOSA>',
                "&instance_id=7ff9b3b4-9404-4702-bbe4-efe2407aef02",
                "&return_url=http://testserver/api/enketo/edit/uuid-1/",
                f"&instance_attachments[test.txt]=http://testserver/api/enketo/instance_files/{instance_file.id}/test.txt",
            ]
        )

        parsed_actual = parse_qs(enketo_contents[0])["instance"][0]
        parsed_expected = parse_qs(expected)["instance"][0]

        self.assertEqual(
            parsed_actual,
            parsed_expected,
        )
        self.assertEqual(
            enketo_contents[0],
            expected,
        )

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_regression_problematic_xml(self):
        """GET /api/enketo/edit/{uuid}/

        Variation of test_when_authenticated_edit_url_should_return_an_enketo_url
        to check regression of IA-2049. Submission with problematic char that didn't parse correctly
        """
        instance = self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid="uuid-2",
        )
        with open("iaso/tests/fixtures/xml_submission_file_Ck2rvmg.xml") as f:
            instance.file = UploadedFile(f)
            instance.save()

        self.client.force_authenticate(self.yoda)
        enketo_received = []

        def request_callback(request):
            enketo_received.append(parse_qs(urllib.parse.unquote(request.body)))
            return (200, {}, json.dumps({"edit_url": "https://enketo_url.host.test/something"}))

        responses.add_callback(
            responses.POST,
            "https://enketo_url.host.test/api_v2/instance",
            callback=request_callback,
            content_type="application/json",
        )

        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/")
        resp = response.json()

        self.assertEqual(resp, {"edit_url": "https://enketo_url.host.test/something"})

        received = enketo_received[0]
        expected = {
            "form_id": ["uuid-2"],
            "server_url": ["http://testserver/api/enketo"],
            "instance": [
                f"""<data xmlns:jr="http://openrosa.org/javarosa" xmlns:orx="http://openrosa.org/xforms" xmlns:h="http://www.w3.org/1999/xhtml" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:ev="http://www.w3.org/2001/xml-events" xmlns:odk="http://www.opendatakit.org/xforms" id="Nouv_verif_comm_FBPCI" version="1" iasoInstance="{instance.id}">
          <start>2023-04-03T10:51:59.531 00:00</start>
          <end>2023-04-04T07:30:33.329-00:00</end>
          <today>2023-04-03</today>
          <deviceid>2</deviceid>
          <subscriberid>subscriberid not found</subscriberid>
          <imei>1</imei>
          <simserial>simserial not found</simserial>
          <Utilisateur>
            <utilisateur>2</utilisateur>
          </Utilisateur>
          <identification>
            <acv>1</acv>
          </identification>
          <nom-enqueteur>FAKE</nom-enqueteur>
          <contact>0748644316</contact>
          <geopoint/>
          <verification_client>
            <notes/>
            <date-enquete>2023-02-14</date-enquete>
            <reference>10</reference>
            <id-client>BAD CHAR: ÏGA</id-client>
          </verification_client>
          <number_of_echantillon>1</number_of_echantillon>
          <satisfaction_spec>
            <total_satis_spec>11</total_satis_spec>
            <aff_total_satis_spec/>
          </satisfaction_spec>
          <meta>
            <instanceID>uuid:9f5efef7-045e-4660-b0ba-ac4d532ef4fb</instanceID>
          <editUserID>{self.yoda.id}</editUserID><deprecatedID>uuid:91d0a541-0a4d-4b11-91df-023d66371b61</deprecatedID></meta>
        </data>"""
            ],
            "instance_id": ["9f5efef7-045e-4660-b0ba-ac4d532ef4fb"],
            "return_url": ["http://testserver/api/enketo/edit/uuid-2/"],
        }
        self.assertEqual(
            received,
            expected,
        )

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_unauthorized_user_cant_edit_submission(self):
        """GET /api/enketo/edit/{uuid}/"""
        instance = self.form_1.instances.first()
        self.client.force_authenticate(self.gunther)
        enketo_contents = []

        def request_callback(request):
            enketo_contents.append(urllib.parse.unquote(request.body))
            return (200, {}, json.dumps({"edit_url": "https://enketo_url.host.test/something"}))

        responses.add_callback(
            responses.POST,
            "https://enketo_url.host.test/api_v2/instance",
            callback=request_callback,
            content_type="application/json",
        )

        response = self.client.get(f"/api/enketo/edit/{instance.uuid}/")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_enketo_create_url_creates_instance_with_expected_fields(self):
        """POST /api/enketo/create/ (dashboard-initiated instance creation)"""
        self.client.force_authenticate(self.yoda)

        def request_callback(request):
            return (200, {}, json.dumps({"edit_url": "https://enketo_url.host.test/something"}))

        responses.add_callback(
            responses.POST,
            "https://enketo_url.host.test/api_v2/instance",
            callback=request_callback,
            content_type="application/json",
        )

        old_count = Instance.objects.count()
        response = self.client.post(
            "/api/enketo/create/",
            data={
                "form_id": self.form_1.id,
                "period": "202005",
                "org_unit_id": self.jedi_council_corruscant.id,
            },
            format="json",
        )
        r = self.assertJSONResponse(response, 201)
        self.assertEqual(r, {"edit_url": "https://enketo_url.host.test/something"})
        self.assertEqual(Instance.objects.count(), old_count + 1)

        instance = Instance.objects.latest("id")
        self.assertEqual(instance.form_id, self.form_1.id)
        self.assertEqual(instance.org_unit_id, self.jedi_council_corruscant.id)
        self.assertEqual(instance.period, "202005")
        self.assertEqual(instance.project_id, self.project.id)
        self.assertEqual(instance.created_by, self.yoda)
        self.assertEqual(instance.last_modified_by, self.yoda)
        self.assertEqual(instance.name, self.form_1.name)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_enketo_create_url_form_without_version_returns_400_and_creates_no_instance(self):
        self.client.force_authenticate(self.yoda)
        form_without_version = m.Form.objects.create(name="No XLSForm yet", form_id="no_version")
        self.project.forms.add(form_without_version)
        old_count = Instance.objects.count()

        response = self.client.post(
            "/api/enketo/create/",
            data={"form_id": form_without_version.id, "org_unit_id": self.jedi_council_corruscant.id},
            format="json",
        )

        r = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(r, {"error": "This form has no version yet: upload an XLSForm first"})
        self.assertEqual(Instance.objects.count(), old_count)
        self.assertEqual(len(responses.calls), 0)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_enketo_create_url_passes_an_http_return_url_to_enketo(self):
        self.client.force_authenticate(self.yoda)
        self.setUpMockEnketo()

        for return_url in ["https://dhis2.example.org/dhis-web-dataentry/", "http://dashboard.local/thanks"]:
            with self.subTest(return_url=return_url):
                response = self.client.post(
                    "/api/enketo/create/",
                    data={
                        "form_id": self.form_1.id,
                        "org_unit_id": self.jedi_council_corruscant.id,
                        "return_url": return_url,
                    },
                    format="json",
                )

                self.assertJSONResponse(response, status.HTTP_201_CREATED)
                self.assertIn(f"return_url={return_url}", self.enketo_contents[-1])

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_enketo_create_url_without_return_url_sends_back_to_the_submission_page(self):
        self.client.force_authenticate(self.yoda)
        self.setUpMockEnketo()
        data = {"form_id": self.form_1.id, "org_unit_id": self.jedi_council_corruscant.id}

        for label, extra in [("missing", {}), ("empty", {"return_url": ""}), ("null", {"return_url": None})]:
            with self.subTest(return_url=label):
                old_count = Instance.objects.count()

                response = self.client.post("/api/enketo/create/", data={**data, **extra}, format="json")

                self.assertJSONResponse(response, status.HTTP_201_CREATED)
                self.assertEqual(Instance.objects.count(), old_count + 1)
                instance = Instance.objects.latest("id")
                self.assertIn(
                    f"return_url=http://testserver/dashboard/forms/submission/instanceId/{instance.id}",
                    self.enketo_contents[-1],
                )

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_enketo_create_url_refuses_a_non_http_return_url(self):
        self.client.force_authenticate(self.yoda)
        old_count = Instance.objects.count()

        for return_url in INVALID_RETURN_URLS:
            with self.subTest(return_url=return_url):
                response = self.client.post(
                    "/api/enketo/create/",
                    data={
                        "form_id": self.form_1.id,
                        "org_unit_id": self.jedi_council_corruscant.id,
                        "return_url": return_url,
                    },
                    format="json",
                )

                r = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(r, {"error": "return_url must be an http(s) url"})
        self.assertEqual(Instance.objects.count(), old_count, "no instance must be created")
        self.assertEqual(len(responses.calls), 0, "Enketo must not be called")

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_enketo_create_url_refuses_a_return_url_that_is_not_a_string(self):
        self.client.force_authenticate(self.yoda)
        old_count = Instance.objects.count()

        for return_url in [123, 0, False, [], ["https://example.org"], {"url": "https://example.org"}]:
            with self.subTest(return_url=return_url):
                response = self.client.post(
                    "/api/enketo/create/",
                    data={
                        "form_id": self.form_1.id,
                        "org_unit_id": self.jedi_council_corruscant.id,
                        "return_url": return_url,
                    },
                    format="json",
                )

                r = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(r, {"error": "return_url must be an http(s) url"})
        self.assertEqual(Instance.objects.count(), old_count, "no instance must be created")
        self.assertEqual(len(responses.calls), 0, "Enketo must not be called")

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_refuses_a_non_http_return_url(self):
        old_count = Instance.objects.count()

        for return_url in INVALID_RETURN_URLS:
            with self.subTest(return_url=return_url):
                response = self.client.get(
                    "/api/enketo/public_create_url/",
                    data={
                        "period": "202301",
                        "form_id": self.form_1.form_id,
                        "external_org_unit_id": self.jedi_council_corruscant.source_ref,
                        "token": self.project.external_token,
                        "return_url": return_url,
                    },
                )

                r = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(r, {"error": "return_url must be an http(s) url"})
        self.assertEqual(Instance.objects.count(), old_count, "no instance must be created")
        self.assertEqual(len(responses.calls), 0, "Enketo must not be called")

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_edit_url_refuses_a_non_http_return_url(self):
        instance = self.form_1.instances.first()
        self.client.force_authenticate(self.yoda)

        for return_url in INVALID_RETURN_URLS:
            with self.subTest(return_url=return_url):
                response = self.client.get(f"/api/enketo/edit/{instance.uuid}/", data={"return_url": return_url})

                r = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(r, {"error": "return_url must be an http(s) url"})
        self.assertEqual(len(responses.calls), 0, "Enketo must not be called")

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_edit_url_passes_an_http_return_url_to_enketo(self):
        instance = self.form_1.instances.first()
        self.client.force_authenticate(self.yoda)
        self.setUpMockEnketo()

        response = self.client.get(
            f"/api/enketo/edit/{instance.uuid}/", data={"return_url": "https://dhis2.example.org/dataentry"}
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertIn("return_url=https://dhis2.example.org/dataentry", self.enketo_contents[-1])

    def test_when_anonymous_head_submission_should_work(self):
        response = self.client.head("/api/enketo/submission")

        self.assertXmlResponse(response, 204)
        self.assertEqual("100000000", response.get("x-openrosa-accept-content-length"))

    def test_when_anonymous_get_formList_should_validate_formId_is_present(self):
        self.form_1.instances.first()
        response = self.client.get("/api/enketo/formList")

        self.assertEqual(response.content.decode(), "formID is required")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_when_anonymous_get_formList_should_work_1(self):
        instance = self.form_1.instances.first()
        response = self.client.get(f"/api/enketo/formList?formID={instance.uuid}")

        self.assertXmlResponse(response, 200)

        expected_list = "".join(
            [
                '<xforms xmlns="http://openrosa.org/xforms/xformsList">',
                "<xform>",
                f"<formID>{instance.uuid}</formID>",
                "<name>Hydroponics study</name>",
                "<version>1</version>",
                "<hash>md5:4571fa4a8caa18cb4b8b97d81430077a</hash>",
                "<descriptionText>Hydroponics study</descriptionText>",
                f"<downloadUrl>http://testserver/api/enketo/formDownload/?uuid={instance.uuid}</downloadUrl>",
                "</xform>",
                "</xforms>",
            ]
        )
        self.assertEqual(response.content.decode("utf-8"), expected_list)

    def test_when_anonymous_get_formList_should_work_2(self):
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            f = SimpleUploadedFile(
                "file.txt",
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode(),
            )
            self.client.post(
                "/api/enketo/submission", {"name": "xml_submission_file", "xml_submission_file": f}, format="multipart"
            )

            instance = self.form_1.instances.first()

            # assert audit log works
            modification = Modification.objects.last()

            self.assertEqual(self.yoda, modification.user)
            self.assertEqual("0", modification.past_value[0]["fields"]["json"]["Ident_type_serv_medical"])
            self.assertEqual("1", modification.new_value[0]["fields"]["json"]["Ident_type_serv_medical"])

            self.assertEqual(instance, modification.content_object)
            self.assertEqual(modification.source, INSTANCE_API)

    def assertXmlResponse(self, response, expected_status_code):
        self.assertEqual(expected_status_code, response.status_code, response)
        if expected_status_code != 204:
            self.assertEqual("application/xml", response["Content-Type"])

    def test_save_last_user_modified_submission(self):
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            f = SimpleUploadedFile(
                "file.txt",
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode(),
            )
            response = self.client.post(
                "/api/enketo/submission", {"name": "xml_submission_file", "xml_submission_file": f}, format="multipart"
            )

            instance = self.form_1.instances.first()

            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(self.yoda, instance.last_modified_by)

    def test_submission_sets_instance_fields(self):
        """`EnketoSubmissionAPIView.post()` should set file/name/source_updated_at on the submitted instance."""
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            source_updated_at_before = instance.source_updated_at
            f = SimpleUploadedFile(
                "file.txt",
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode(),
            )
            response = self.client.post(
                "/api/enketo/submission", {"name": "xml_submission_file", "xml_submission_file": f}, format="multipart"
            )

            self.assertEqual(response.status_code, 201)
            instance.refresh_from_db()
            self.assertTrue(instance.file)
            self.assertEqual(instance.name, self.form_1.name)
            self.assertNotEqual(instance.source_updated_at, source_updated_at_before)
            self.assertEqual(instance.json.get("Ident_nom_responsable"), "Chggh")

    def test_submission_derives_form_version(self):
        """`Instance.save()` should auto-derive form_version from json['_version'] on submission."""

        with open("iaso/tests/fixtures/form_rapide_1666691000_with_injectables.xml") as f:
            form_version = m.FormVersion.objects.create(
                form=self.form_1,
                version_id="201911280919",
                file=UploadedFile(f),
            )
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            f = SimpleUploadedFile(
                "file.txt",
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode(),
            )
            response = self.client.post(
                "/api/enketo/submission", {"name": "xml_submission_file", "xml_submission_file": f}, format="multipart"
            )

            self.assertEqual(response.status_code, 201)
            instance.refresh_from_db()
            self.assertEqual(instance.form_version, form_version)

    def test_submission_converts_location_and_device(self):
        """`convert_location_from_field()`/`convert_device()` should run as part of the submission callback."""
        self.form_1.location_field = "gps"
        self.form_1.save()
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            f = SimpleUploadedFile(
                "file.txt",
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode(),
            )
            response = self.client.post(
                "/api/enketo/submission", {"name": "xml_submission_file", "xml_submission_file": f}, format="multipart"
            )

            self.assertEqual(response.status_code, 201)
            instance.refresh_from_db()
            self.assertAlmostEqual(instance.location.y, 50.8367386)  # latitude
            self.assertAlmostEqual(instance.location.x, 4.40093901)  # longitude
            self.assertAlmostEqual(instance.location.z, 123.56201171875)  # altitude
            self.assertAlmostEqual(float(instance.accuracy), 49.312, places=2)
            self.assertIsNotNone(instance.device)
            self.assertEqual(instance.device.installation_id, "358544083104930")

    def test_submission_creates_attachment_instance_files(self):
        """Extra files posted alongside the xml_submission_file should become InstanceFile rows.

        Characterizes a real quirk: `deprecated_files` is computed as a lazy queryset excluding
        names referenced inside the XML body, but it's only evaluated (and saved with
        `deleted=True`) *after* this request's own new InstanceFile rows are already created.
        So an attachment whose name isn't referenced inside the submitted XML content -- like a
        plain multipart field name that doesn't match any media reference in the form -- gets
        marked `deleted=True` immediately, in the same request that created it.
        """
        with (
            open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml,
            open("iaso/tests/fixtures/clamav/safe.jpg", "rb") as photo,
        ):
            instance = self.form_1.instances.first()
            f = SimpleUploadedFile(
                "file.txt",
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode(),
            )
            response = self.client.post(
                "/api/enketo/submission",
                {"name": "xml_submission_file", "xml_submission_file": f, "photo1.jpg": photo},
                format="multipart",
            )

            self.assertEqual(response.status_code, 201)
            instance.refresh_from_db()
            attachment = instance.instancefile_set.get(name="photo1.jpg")
            self.assertEqual(attachment.instance_id, instance.id)
            self.assertTrue(attachment.deleted)

    @responses.activate
    def test_submission_export_not_triggered_when_to_export_false(self):
        """Without to_export set, submitting should not call out to DHIS2 at all."""
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            instance.to_export = False
            instance.save()
            f = SimpleUploadedFile(
                "file.txt",
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode(),
            )
            response = self.client.post(
                "/api/enketo/submission", {"name": "xml_submission_file", "xml_submission_file": f}, format="multipart"
            )

            self.assertEqual(response.status_code, 201)
            self.assertEqual(len(responses.calls), 0)

    @responses.activate
    def test_save_last_user_modified_submission_auto_export(self):
        self.form_version_1.delete()
        with open("iaso/tests/fixtures/hydro.xlsx", "rb") as form_version_file:
            survey = parsing.parse_xls_form(form_version_file)
            form_version = m.FormVersion.objects.create_for_form_and_survey(
                form=self.form_1,
                survey=survey,
                xls_file=File(form_version_file),
            )
            form_version.version_id = "1"
            form_version.save()
            self.form_version_1 = form_version

        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            instance.to_export = True
            instance.save()

            mapping = m.Mapping(form=self.form_1, data_source=self.sw_source, mapping_type=m.AGGREGATE)
            mapping.save()

            # align version_id with xml of the submission
            self.form_version_1.version_id = "201911280919"
            self.form_version_1.save()

            mapping_version = m.MappingVersion(
                name="aggregate", json=build_form_mapping(), form_version=self.form_version_1, mapping=mapping
            )
            mapping_version.save()

            new_xml = (
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode()
            )

            f = SimpleUploadedFile("xml_submission_file.xml", new_xml)

            responses.add(
                responses.POST,
                "https://dhis2.com/api/dataValueSets",
                json=load_dhis2_fixture("datavalues-ok.json"),
                status=200,
            )

            responses.add(responses.POST, "https://dhis2.com/api/completeDataSetRegistrations", json={}, status=200)

            response = self.client.post(
                "/api/enketo/submission?to_export=true",
                {"name": "xml_submission_file", "xml_submission_file": f},
                format="multipart",
            )

            call = responses.calls[0]  # first captured call
            posted_body = call.request.body

            # ommit comment equal
            self.assertPartial(
                {
                    "dataValues": [
                        {
                            "dataElement": "DE_DHIS2_ID",
                            "value": "201911280919",
                            "orgUnit": "dw234q",
                            "period": "202001",
                        }
                    ]
                },
                json.loads(posted_body.decode()),
            )

            instance.refresh_from_db()

            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(self.yoda, instance.last_modified_by)

    @responses.activate
    def test_save_last_user_modified_submission_auto_export_return_409_when_export_fails(self):
        self.form_version_1.delete()
        with open("iaso/tests/fixtures/hydro.xlsx", "rb") as form_version_file:
            survey = parsing.parse_xls_form(form_version_file)
            form_version = m.FormVersion.objects.create_for_form_and_survey(
                form=self.form_1,
                survey=survey,
                xls_file=File(form_version_file),
            )
            form_version.version_id = "1"
            form_version.save()
            self.form_version_1 = form_version

        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml") as modified_xml:
            instance = self.form_1.instances.first()
            instance.to_export = True
            instance.save()

            mapping = m.Mapping(form=self.form_1, data_source=self.sw_source, mapping_type=m.AGGREGATE)
            mapping.save()

            # align version_id with xml of the submission
            self.form_version_1.version_id = "201911280919"
            self.form_version_1.save()

            mapping_version = m.MappingVersion(
                name="aggregate", json=build_form_mapping(), form_version=self.form_version_1, mapping=mapping
            )
            mapping_version.save()

            new_xml = (
                modified_xml.read()
                .replace("replaceInstanceId", str(instance.id))
                .replace("REPLACEuserID", str(self.yoda.id))
                .encode()
            )

            f = SimpleUploadedFile("xml_submission_file.xml", new_xml)

            responses.add(
                responses.POST,
                "https://dhis2.com/api/dataValueSets",
                json=load_dhis2_fixture("datavalues-ok.json"),
                status=409,
            )

            response = self.client.post(
                "/api/enketo/submission?to_export=true",
                {"name": "xml_submission_file", "xml_submission_file": f},
                format="multipart",
            )

            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url(self):
        self.setUpMockEnketo()
        # usually passed to the external service when configuring
        token = self.project.external_token
        form_id = self.form_1.form_id
        old_count = Instance.objects.count()

        data = {
            "period": "202301",
            "form_id": form_id,
            "external_org_unit_id": self.jedi_council_corruscant.source_ref,
            "token": token,
        }

        response = self.client.get("/api/enketo/public_create_url/", data=data)
        r = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(r, {"url": "https://enketo_url.host.test/something"})
        self.assertTrue(responses.assert_call_count("https://enketo_url.host.test/api_v2/instance", 1))

        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(old_count + 1, Instance.objects.count())

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_form_without_version_returns_400_and_creates_no_instance(self):
        form_without_version = m.Form.objects.create(name="No XLSForm yet", form_id="no_version")
        self.project.forms.add(form_without_version)
        old_count = Instance.objects.count()

        response = self.client.get(
            "/api/enketo/public_create_url/",
            data={
                "period": "202301",
                "form_id": form_without_version.form_id,
                "external_org_unit_id": self.jedi_council_corruscant.source_ref,
                "token": self.project.external_token,
            },
        )

        r = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            r, {"error": "No form version", "message": "This form has no version yet: upload an XLSForm first"}
        )
        self.assertEqual(Instance.objects.count(), old_count)
        self.assertEqual(len(responses.calls), 0)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_injectables(self):
        self.setUpMockEnketo()
        # usually passed to the external service when configuring
        token = self.project.external_token

        form_with_injectables = m.Form.objects.create(
            name="Hydroponics study injectables",
            form_id="hydro_1_injectables",
            period_type=m.MONTH,
            single_per_period=True,
        )

        with open("iaso/tests/fixtures/form_rapide_1666691000_with_injectables.xml") as f:
            m.FormVersion.objects.create(
                form=form_with_injectables,
                version_id="1",
                file=UploadedFile(f),
            )

        self.project.unit_types.add(self.jedi_council)
        self.project.forms.add(form_with_injectables)
        self.project.save()

        form_id = form_with_injectables.form_id
        old_count = Instance.objects.count()

        data = {
            "period": "202301",
            "form_id": form_id,
            "external_org_unit_id": self.jedi_council_corruscant.source_ref,
            "token": token,
        }

        response = self.client.get("/api/enketo/public_create_url/", data=data)

        r = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(r, {"url": "https://enketo_url.host.test/something"})
        self.assertTrue(responses.assert_call_count("https://enketo_url.host.test/api_v2/instance", 1))
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(old_count + 1, Instance.objects.count())

        from urllib.parse import parse_qs, unquote

        params = parse_qs(responses.calls[0].request.body)
        decoded_params = {key: [unquote(value) for value in values] for key, values in params.items()}

        self.assertIn("<current_ou_name>Corruscant Jedi Council</current_ou_name>", decoded_params["instance"][0])
        self.assertIn("<current_ou_type_name></current_ou_type_name>", decoded_params["instance"][0])

    def setUpMockEnketo(self):
        self.enketo_contents = []

        def request_callback(request):
            self.enketo_contents.append(urllib.parse.unquote(request.body))
            return (200, {}, json.dumps({"edit_url": "https://enketo_url.host.test/something"}))

        self.rsp_instance = responses.add_callback(
            responses.POST,
            "https://enketo_url.host.test/api_v2/instance",
            callback=request_callback,
            content_type="application/json",
        )

        self.rsp_survey = responses.add_callback(
            responses.POST,
            "https://enketo_url.host.test/api_v2/survey/single",
            callback=request_callback,
            content_type="application/json",
        )

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_duplicate_fail(self):
        """There is already more than two instance for the form/period, and it is single_per_period so it fail"""
        token = self.project.external_token
        form_id = self.form_1.form_id
        # Mark form as single per period and add a duplicate
        self.setUpMockEnketo()
        self.form_1.single_per_period = True
        self.form_1.save()
        self.create_form_instance(
            form=self.form_1, period="202001", org_unit=self.jedi_council_corruscant, project=None
        )
        self.create_form_instance(
            form=self.form_1, period="202001", org_unit=self.jedi_council_corruscant, project=None
        )

        data = {
            "period": "202001",
            "form_id": form_id,
            "external_org_unit_id": self.jedi_council_corruscant.source_ref,
            "token": token,
        }

        # test setup

        response = self.client.get("/api/enketo/public_create_url/", data=data)
        r = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            r,
            {
                "error": "Ambiguous request",
                "message": "There are multiple submissions for this period and organizational unit, please log in the dashboard to fix.",
            },
        )
        self.assertEqual(len(responses.calls), 0)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_single_edit(self):
        """There is an instance for Form/OrgUnit/Period and it is single per period, so we edit it"""
        token = self.project.external_token
        form_id = self.form_1.form_id
        # Mark form as single per period and add a duplicate
        self.setUpMockEnketo()
        self.form_1.single_per_period = True
        self.form_1.save()
        instance = self.create_form_instance(
            form=self.form_1, period="20220201", org_unit=self.jedi_council_corruscant, project=None
        )
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance.file = UploadedFile(f)
            instance.save()

        old_count = Instance.objects.count()
        data = {
            "period": "20220201",
            "form_id": form_id,
            "external_org_unit_id": self.jedi_council_corruscant.source_ref,
            "token": token,
            "to_export": "true",
        }

        response = self.client.get("/api/enketo/public_create_url/", data=data)
        r = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(r, {"url": "https://enketo_url.host.test/something"})
        self.assertEqual(len(responses.calls), 1)
        self.assertTrue(responses.assert_call_count("https://enketo_url.host.test/api_v2/instance", 1), responses.calls)
        self.assertEqual(old_count, Instance.objects.count())

        instance.refresh_from_db()
        self.assertTrue(instance.to_export)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_non_single_create(self):
        """There is an instance on the Form/OrgUnit/Period and it is NOT single per period, so we create a new one"""
        token = self.project.external_token
        form_id = self.form_1.form_id
        # Mark form as single per period and add a duplicate
        self.setUpMockEnketo()
        self.form_1.single_per_period = False
        self.form_1.save()
        instance = self.create_form_instance(
            form=self.form_1, period="20220201", org_unit=self.jedi_council_corruscant, project=None
        )
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance.file = UploadedFile(f)
            instance.save()
        old_count = Instance.objects.count()

        data = {
            "period": "20220201",
            "form_id": form_id,
            "external_org_unit_id": self.jedi_council_corruscant.source_ref,
            "token": token,
        }

        response = self.client.get("/api/enketo/public_create_url/", data=data)
        r = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(r, {"url": "https://enketo_url.host.test/something"})
        self.assertEqual(len(responses.calls), 1)
        # self.assertEqual(responses.calls[0].request.url, 1)
        self.assertTrue(responses.assert_call_count("https://enketo_url.host.test/api_v2/instance", 1))

        self.assertEqual(old_count + 1, Instance.objects.count())

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_non_single_create_2(self):
        """There is 2 instances on the Form/OrgUnit/Period, and it is NOT single per period, so we create a new one"""
        token = self.project.external_token
        form_id = self.form_1.form_id
        # Mark form as single per period and add a duplicate
        self.setUpMockEnketo()
        self.form_1.single_per_period = False
        self.form_1.save()
        instance = self.create_form_instance(
            form=self.form_1, period="20220201", org_unit=self.jedi_council_corruscant, project=None
        )
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance.file = UploadedFile(f)
            instance.save()
        instance = self.create_form_instance(
            form=self.form_1, period="20220201", org_unit=self.jedi_council_corruscant, project=None
        )
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance.file = UploadedFile(f)
            instance.save()
        old_count = Instance.objects.count()

        data = {
            "period": "20220201",
            "form_id": form_id,
            "external_org_unit_id": self.jedi_council_corruscant.source_ref,
            "token": token,
        }

        response = self.client.get("/api/enketo/public_create_url/", data=data)
        r = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(r, {"url": "https://enketo_url.host.test/something"})
        self.assertEqual(len(responses.calls), 1)
        # self.assertEqual(responses.calls[0].request.url, 1)
        self.assertTrue(responses.assert_call_count("https://enketo_url.host.test/api_v2/instance", 1))
        self.assertEqual(old_count + 1, Instance.objects.count())

    def test_form_list_work_with_duplicate_instance(self):
        "Check form list work when there are two instances with the same UUID"
        uuid_dup = "uuid-dup"
        self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid=uuid_dup,
        )
        self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid=uuid_dup,
        )
        response = self.client.get(f"/api/enketo/formList?formID={uuid_dup}")
        self.assertXmlResponse(response, 200)

        expected_list = "".join(
            [
                '<xforms xmlns="http://openrosa.org/xforms/xformsList">',
                "<xform>",
                f"<formID>{uuid_dup}</formID>",
                "<name>Hydroponics study</name>",
                "<version>1</version>",
                "<hash>md5:4571fa4a8caa18cb4b8b97d81430077a</hash>",
                "<descriptionText>Hydroponics study</descriptionText>",
                f"<downloadUrl>http://testserver/api/enketo/formDownload/?uuid={uuid_dup}</downloadUrl>",
                "</xform>",
                "</xforms>",
            ]
        )
        self.assertEqual(response.content.decode("utf-8"), expected_list)

    def test_duplicate_instance_download(self):
        "form download works if there is two instance"
        uuid_dup = "uuid-dup"
        instance1 = self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid=uuid_dup,
            json={"a": 2, "hello": "world"},
        )
        # json empty
        self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid=uuid_dup,
        )
        response = self.client.get(f"/api/enketo/formDownload/?uuid={uuid_dup}")
        self.assertXmlResponse(response, 200)
        content = response.content.decode("utf-8")
        self.assertEqual(
            content,
            f"""<h:html xmlns="http://www.w3.org/2002/xforms" xmlns:ev="http://www.w3.org/2001/xml-events" xmlns:h="http://www.w3.org/1999/xhtml" xmlns:jr="http://openrosa.org/javarosa" xmlns:odk="http://www.opendatakit.org/xforms" xmlns:orx="http://openrosa.org/xforms" xmlns:xsd="http://www.w3.org/2001/XMLSchema" iasoInstance="{instance1.id}">
  <h:head>
    <h:title>Very quick form for test</h:title>
    <model odk:xforms-version="1.0.0">
      <submission orx:auto-delete="default" orx:auto-send="default"/>
      <itext>
        <translation lang="French">
          <text id="/data/mon_champ:label">
            <value>Une valeur</value>
          </text>
        </translation>
        <translation lang="English">
          <text id="/data/mon_champ:label">
            <value>A value</value>
          </text>
        </translation>
      </itext>
      <instance>
        <data id="Form-rapide" version="1666691000" iasoInstance="{instance1.id}">
          <mon_champ>Valeur par default</mon_champ>
          <meta>
            <instanceID/>
          </meta>
        </data>
      </instance>
      <bind nodeset="/data/mon_champ" type="string"/>
      <bind jr:preload="uid" nodeset="/data/meta/instanceID" readonly="true()" type="string"/>
    </model>
  </h:head>
  <h:body>
    <input ref="/data/mon_champ">
      <label ref="jr:itext('/data/mon_champ:label')"/>
    </input>
  </h:body>
</h:html>""",
        )

    def test_form_download(self):
        """form download works"""
        submission_uuid = "uuid-dup"
        instance1 = self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid=submission_uuid,
        )

        response = self.client.get(f"/api/enketo/formDownload/?uuid={submission_uuid}")
        self.assertXmlResponse(response, 200)
        content = response.content.decode("utf-8")
        self.assertEqual(
            content,
            f"""<h:html xmlns="http://www.w3.org/2002/xforms" xmlns:ev="http://www.w3.org/2001/xml-events" xmlns:h="http://www.w3.org/1999/xhtml" xmlns:jr="http://openrosa.org/javarosa" xmlns:odk="http://www.opendatakit.org/xforms" xmlns:orx="http://openrosa.org/xforms" xmlns:xsd="http://www.w3.org/2001/XMLSchema" iasoInstance="{instance1.id}">
  <h:head>
    <h:title>Very quick form for test</h:title>
    <model odk:xforms-version="1.0.0">
      <submission orx:auto-delete="default" orx:auto-send="default"/>
      <itext>
        <translation lang="French">
          <text id="/data/mon_champ:label">
            <value>Une valeur</value>
          </text>
        </translation>
        <translation lang="English">
          <text id="/data/mon_champ:label">
            <value>A value</value>
          </text>
        </translation>
      </itext>
      <instance>
        <data id="Form-rapide" version="1666691000" iasoInstance="{instance1.id}">
          <mon_champ>Valeur par default</mon_champ>
          <meta>
            <instanceID/>
          </meta>
        </data>
      </instance>
      <bind nodeset="/data/mon_champ" type="string"/>
      <bind jr:preload="uid" nodeset="/data/meta/instanceID" readonly="true()" type="string"/>
    </model>
  </h:head>
  <h:body>
    <input ref="/data/mon_champ">
      <label ref="jr:itext('/data/mon_champ:label')"/>
    </input>
  </h:body>
</h:html>""",
        )

    def test_enketo_xml_substitutions_root_ou(self):
        submission_uuid = "uuid-dup"
        instance1 = self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid=submission_uuid,
        )
        substitutions = build_substitutions(instance=instance1)
        self.assertEqual(
            substitutions,
            {
                ".//current_ou_id": self.jedi_council_corruscant.id,
                ".//current_ou_is_root": "1",
                ".//current_ou_name": "Corruscant Jedi Council",
                ".//current_ou_type_id": "",
                ".//current_ou_type_name": "",
                ".//current_ou_group_ids": "",
                ".//current_ou_group_names": "",
            },
        )

    def test_enketo_xml_substitutions_parent_ou(self):
        jedi = m.OrgUnit.objects.create(
            name="Meta Jedi", source_ref="sms", version=self.jedi_council_corruscant.version
        )

        self.jedi_council_corruscant.parent = jedi
        self.jedi_council_corruscant.org_unit_type = self.jedi_council

        submission_uuid = "uuid-dup"
        instance1 = self.create_form_instance(
            form=self.form_1,
            period="202001",
            org_unit=self.jedi_council_corruscant,
            project=self.project,
            uuid=submission_uuid,
        )
        substitutions = build_substitutions(instance=instance1)
        self.assertEqual(
            substitutions,
            {
                ".//current_ou_id": self.jedi_council_corruscant.id,
                ".//current_ou_is_root": "0",
                ".//current_ou_name": "Corruscant Jedi Council",
                ".//current_ou_type_id": self.jedi_council.id,
                ".//current_ou_type_name": "Jedi Council",
                ".//parent1_ou_id": jedi.id,
                ".//parent1_ou_is_root": "1",
                ".//parent1_ou_name": "Meta Jedi",
                ".//parent1_ou_type_id": "",
                ".//parent1_ou_type_name": "",
                ".//parent1_ou_group_ids": "",
                ".//parent1_ou_group_names": "",
                ".//current_ou_group_ids": "",
                ".//current_ou_group_names": "",
            },
        )

    def test_enketo_xml_substitutions_groups(self):
        belgium = m.OrgUnit.objects.create(name="Belgium", version=self.jedi_council_corruscant.version)
        self.jedi_council_corruscant.parent = belgium
        self.jedi_council_corruscant.save()

        version = self.jedi_council_corruscant.version
        gov = m.Group.objects.create(name="GOV", source_version=version)
        amf = m.Group.objects.create(name="AMF", source_version=version)
        grand_est = m.Group.objects.create(name="Grand Est", source_version=version)
        gov.org_units.add(self.jedi_council_corruscant)
        amf.org_units.add(self.jedi_council_corruscant)
        grand_est.org_units.add(belgium)

        instance = self.create_form_instance(
            form=self.form_1, period="202001", org_unit=self.jedi_council_corruscant, project=self.project
        )
        substitutions = build_substitutions(instance=instance)

        # space separated and ordered by id, so selected() can be used in the form
        self.assertEqual(substitutions[".//current_ou_group_ids"], f"{gov.id} {amf.id}")
        self.assertEqual(substitutions[".//current_ou_group_names"], "GOV AMF")
        self.assertEqual(substitutions[".//parent1_ou_group_ids"], str(grand_est.id))
        self.assertEqual(substitutions[".//parent1_ou_group_names"], "Grand_Est")

    def test_enketo_xml_max_parent_index(self):
        self.assertEqual(max_parent_index([]), 0)
        self.assertEqual(max_parent_index(["current_ou_name"]), 0)
        self.assertEqual(max_parent_index(["parent2_ou_name", "current_ou_id", "parent1_ou_group_ids"]), 2)
        self.assertEqual(max_parent_index(ORG_UNIT_INJECTABLE_QUESTION_NAMES), MAX_PARENTS)

    def test_enketo_xml_group_name_token(self):
        self.assertEqual(group_name_token("AMF"), "AMF")
        self.assertEqual(group_name_token("Southern Area"), "Southern_Area")
        self.assertEqual(group_name_token("  Southern \t Area\u00a0Bo\n"), "Southern_Area_Bo")
        self.assertEqual(group_name_token("Lie\u0300ge"), "Li\u00e8ge")
        self.assertEqual(group_name_token("L'H\u00f4pital"), "L'H\u00f4pital")
        self.assertEqual(group_name_token(""), "_")
        self.assertEqual(group_name_token("   "), "_")
        self.assertEqual(group_name_token(None), "_")

    def test_enketo_xml_groups_injected_in_instance_xml(self):
        belgium = m.OrgUnit.objects.create(name="Belgium", version=self.jedi_council_corruscant.version)
        self.jedi_council_corruscant.parent = belgium
        self.jedi_council_corruscant.save()
        amf = m.Group.objects.create(name="AMF", source_version=self.jedi_council_corruscant.version)
        amf.org_units.add(self.jedi_council_corruscant)

        instance = self.create_form_instance(
            form=self.form_1, period="202001", org_unit=self.jedi_council_corruscant, project=self.project
        )
        with open("iaso/tests/fixtures/form_with_org_unit_groups_injectables.xml", "rb") as form_file:
            form_xml = form_file.read()
        instance_xml = extract_xml_instance_from_form_xml(form_xml, instance.uuid)
        _, new_xml = inject_xml_find_uuid(instance_xml, instance.id, "2026100803", user_id=1, instance=instance)

        new_xml = new_xml.decode("utf-8")
        self.assertIn(f"<current_ou_group_ids>{amf.id}</current_ou_group_ids>", new_xml)
        self.assertIn("<current_ou_group_names>AMF</current_ou_group_names>", new_xml)
        self.assertIn("<parent1_ou_name>Belgium</parent1_ou_name>", new_xml)
        self.assertIn("<parent1_ou_group_ids></parent1_ou_group_ids>", new_xml)

        # trivial calculate binds are dropped so enketo doesn't overwrite the injected values
        form_with_bind_removed = inject_instance_id_in_form(form_xml.decode("utf-8"), instance.id)
        self.assertNotIn('nodeset="/data/current_ou_group_ids" type="string" calculate', form_with_bind_removed)
        self.assertNotIn('nodeset="/data/parent1_ou_group_names" type="string" calculate', form_with_bind_removed)
        self.assertIn('nodeset="/data/in_group" type="string" calculate', form_with_bind_removed)

    def test_enketo_xml_groups_not_queried_when_not_in_form(self):
        created = self.create_form_instance(
            form=self.form_1, period="202001", org_unit=self.jedi_council_corruscant, project=self.project
        )
        with open("iaso/tests/fixtures/form_rapide_1666691000_with_injectables.xml", "rb") as form_file:
            instance_xml = extract_xml_instance_from_form_xml(form_file.read(), created.uuid)
        # fresh instance from the db, like in the enketo api, so nothing of the pyramid is cached
        # fresh instance from the db, like in the enketo api, the pyramid queries are covered by the baseline test
        instance = m.Instance.objects.get(id=created.id)
        with QueryProfiler() as profiler:
            _, new_xml = inject_xml_find_uuid(instance_xml, instance.id, "1", user_id=1, instance=instance)
        # 1 query to load the org unit (its parent, none here), iaso_group isn't in the list: any query on it fails
        with profiler.report_on_failure():
            profiler.assertLessEqualQueryCount({"iaso_orgunit": 1})
        self.assertIn("<current_ou_name>Corruscant Jedi Council</current_ou_name>", new_xml.decode("utf-8"))

    def test_enketo_xml_substitutions_num_queries_baseline(self):
        # only the questions of the form are computed, and the parents walked up to the deepest one it uses
        version = self.jedi_council_corruscant.version
        country_type = m.OrgUnitType.objects.create(name="Country")
        region_type = m.OrgUnitType.objects.create(name="Region")
        district_type = m.OrgUnitType.objects.create(name="District")
        belgium = m.OrgUnit.objects.create(name="Belgium", org_unit_type=country_type, version=version)
        wallonia = m.OrgUnit.objects.create(name="Wallonia", org_unit_type=region_type, parent=belgium, version=version)
        namur = m.OrgUnit.objects.create(name="Namur", org_unit_type=district_type, parent=wallonia, version=version)
        m.Group.objects.create(name="GOV", source_version=version).org_units.add(namur, wallonia)

        created = self.create_form_instance(form=self.form_1, period="202001", org_unit=namur, project=self.project)
        with open("iaso/tests/fixtures/form_rapide_1666691000_with_injectables.xml", "rb") as form_file:
            xml_without_groups = extract_xml_instance_from_form_xml(form_file.read(), created.uuid)
        with open("iaso/tests/fixtures/form_with_org_unit_groups_injectables.xml", "rb") as form_file:
            xml_with_groups = extract_xml_instance_from_form_xml(form_file.read(), created.uuid)

        # fresh instance from the db, like in the enketo api, so nothing of the pyramid is cached
        instance = m.Instance.objects.get(id=created.id)
        with QueryProfiler() as profiler:
            inject_xml_find_uuid(xml_without_groups, instance.id, "1", user_id=1, instance=instance)
        # current_ou_name and current_ou_type_name: the org unit + its type, no parent loaded
        with profiler.report_on_failure():
            profiler.assertLessEqualQueryCount({"iaso_orgunit": 1, "iaso_orgunittype": 1})

        instance = m.Instance.objects.get(id=created.id)
        with QueryProfiler() as profiler:
            _, new_xml = inject_xml_find_uuid(xml_with_groups, instance.id, "1", user_id=1, instance=instance)
        # names and groups up to parent2: per level (Namur, Wallonia, Belgium) 1 org unit + 1 groups query, no type
        with profiler.report_on_failure():
            profiler.assertLessEqualQueryCount({"iaso_orgunit": 3, "iaso_group": 3})
        self.assertIn("<parent1_ou_name>Wallonia</parent1_ou_name>", new_xml.decode("utf-8"))
        self.assertIn("<parent2_ou_name>Belgium</parent2_ou_name>", new_xml.decode("utf-8"))

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_fill(self):
        self.setUpMockEnketo()

        form_with_injectables = m.Form.objects.create(
            name="Hydroponics study injectables",
            form_id="hydro_1_injectables",
            period_type=m.MONTH,
            single_per_period=True,
        )

        with open("iaso/tests/fixtures/form_rapide_1666691000_with_injectables.xml") as f:
            m.FormVersion.objects.create(
                form=form_with_injectables,
                version_id="1",
                file=UploadedFile(f),
            )

        response = self.client.get(f"/api/fill/{form_with_injectables.uuid}/{self.jedi_council_corruscant.id}/202301")
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(response.url, "https://enketo_url.host.test/something")

        instance = Instance.objects.filter(form=form_with_injectables).latest("id")
        self.assertEqual(instance.org_unit_id, self.jedi_council_corruscant.id)
        self.assertEqual(instance.period, "202301")
        self.assertIsNone(instance.project)

    @override_settings(ENKETO=enketo_test_settings)
    @responses.activate
    def test_public_create_url_creates_user_and_profile_for_external_user_id(self):
        """`enketo_public_create_url` should auto-create a User+Profile for a never-seen external_user_id."""
        self.setUpMockEnketo()
        token = self.project.external_token
        form_id = self.form_1.form_id
        external_user_id = "ext-user-42"

        self.assertFalse(User.objects.filter(username=f"external-{external_user_id}").exists())

        data = {
            "period": "202301",
            "form_id": form_id,
            "external_org_unit_id": self.jedi_council_corruscant.source_ref,
            "token": token,
            "external_user_id": external_user_id,
        }
        response = self.client.get("/api/enketo/public_create_url/", data=data)
        self.assertJSONResponse(response, 201)

        user = User.objects.get(username=f"external-{external_user_id}")
        profile = m.Profile.objects.get(external_user_id=external_user_id)
        self.assertEqual(profile.user, user)
        self.assertEqual(profile.account, self.project.account)

    def test_enketo_instance_files(self):
        """GET /api/enketo/instance_files/<instance_file_id>/<file_name>"""
        instance = self.form_1.instances.first()
        file_content = b"hello world"
        uploaded_file = SimpleUploadedFile(
            name="test.txt",
            content=file_content,
            content_type="text/plain",
        )
        instance_file = InstanceFile.objects.create(
            instance=instance,
            name="test.txt",
            file=uploaded_file,
        )

        # Test correct file download
        response = self.client.get(f"/api/enketo/instance_files/{instance_file.id}/test.txt")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(b"".join(response.streaming_content), file_content)
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="test.txt"')

        # Test wrong file name
        response = self.client.get(f"/api/enketo/instance_files/{instance_file.id}/wrong_name.txt")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        # Test non-existent instance file
        response = self.client.get("/api/enketo/instance_files/9999/test.txt")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
