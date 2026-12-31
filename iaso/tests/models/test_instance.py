from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files import File
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.utils.timezone import now
from rest_framework import status

from iaso import models as m
from iaso.odk import parsing
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION
from iaso.test import APITestCase, FileUploadToTestCase, IasoTestCaseMixin, TestCase
from iaso.tests.utils.query_profiler import QueryProfiler


User = get_user_model()


class InstanceBase(IasoTestCaseMixin):
    @classmethod
    def prepare_setup_data(cls):
        cls.maxDiff = None

        cls.account = m.Account.objects.create(name="Account")
        cls.yoda = cls.create_user_with_profile(
            username="yoda", account=cls.account, permissions=[CORE_FORMS_PERMISSION]
        )

        cls.org_unit_type_1 = m.OrgUnitType.objects.create(name="Sector", short_name="Sec")
        cls.org_unit_type_2 = m.OrgUnitType.objects.create(name="System", short_name="Sys")
        cls.org_unit_type_3 = m.OrgUnitType.objects.create(name="Jedi Council", short_name="Cnc")
        cls.org_unit_type_4 = m.OrgUnitType.objects.create(name="Jedi Academy", short_name="Aca")

        cls.org_unit_1 = m.OrgUnit.objects.create(name="Org Unit 1", org_unit_type=cls.org_unit_type_3)
        cls.org_unit_2 = m.OrgUnit.objects.create(name="Org Unit 2", org_unit_type=cls.org_unit_type_4)

        cls.project_1 = m.Project.objects.create(name="Project 1", app_id="p1", account=cls.account)
        cls.project_2 = m.Project.objects.create(name="Project 2", app_id="p2", account=cls.account)

        cls.form_1 = m.Form.objects.create(name="Form 1", period_type="MONTH", single_per_period=True)
        cls.form_1.org_unit_types.add(cls.org_unit_type_3)
        cls.form_1.org_unit_types.add(cls.org_unit_type_4)
        cls.form_1.save()

        cls.form_2 = m.Form.objects.create(
            name="Hydroponic public survey",
            form_id="sample2",
            device_field="deviceid",
            location_field="geoloc",
            period_type="QUARTER",
            single_per_period=False,
        )
        cls.form_2.org_unit_types.add(cls.org_unit_type_3)
        cls.form_2.org_unit_types.add(cls.org_unit_type_4)
        cls.form_2.save()

        cls.project_1.unit_types.add(cls.org_unit_type_3)
        cls.project_1.unit_types.add(cls.org_unit_type_4)
        cls.project_1.forms.add(cls.form_1)
        cls.project_1.forms.add(cls.form_2)
        cls.project_1.save()

    @classmethod
    def set_up_instances_for_status_testing(cls):
        cls.instance_1 = cls.create_form_instance(
            form=cls.form_1, period="202001", org_unit=cls.org_unit_1, project=cls.project_1
        )
        cls.instance_2 = cls.create_form_instance(
            form=cls.form_1, period="202002", org_unit=cls.org_unit_1, project=cls.project_1
        )
        cls.instance_3 = cls.create_form_instance(
            form=cls.form_1, period="202002", org_unit=cls.org_unit_1, project=cls.project_1
        )
        cls.instance_4 = cls.create_form_instance(
            form=cls.form_1,
            period="202003",
            org_unit=cls.org_unit_1,
            last_export_success_at=now(),
            project=cls.project_1,
        )
        cls.instance_5 = cls.create_form_instance(
            form=cls.form_2, period="2020Q1", org_unit=cls.org_unit_1, project=cls.project_1
        )
        cls.instance_6 = cls.create_form_instance(
            form=cls.form_2, period="2020Q1", org_unit=cls.org_unit_2, project=cls.project_1
        )


class InstanceModelTestCase(TestCase, InstanceBase):
    @classmethod
    def setUpTestData(cls):
        InstanceBase.prepare_setup_data()

    def test_instance_status(self):
        self.set_up_instances_for_status_testing()

        self.assertNumQueries(1, lambda: list(m.Instance.objects.with_status()))
        self.assertStatusIs(self.instance_1, m.Instance.STATUS_READY)
        self.assertStatusIs(self.instance_2, m.Instance.STATUS_DUPLICATED)
        self.assertStatusIs(self.instance_3, m.Instance.STATUS_DUPLICATED)
        self.assertStatusIs(self.instance_4, m.Instance.STATUS_EXPORTED)
        self.assertStatusIs(self.instance_5, m.Instance.STATUS_READY)
        self.assertStatusIs(self.instance_6, m.Instance.STATUS_READY)

    def test_with_status_skips_duplicates_query_when_no_single_per_period_form(self):
        """
        with_status(form_ids=...) should drop the duplicates GROUP BY/HAVING computation from the
        generated SQL when none of the given forms are single_per_period, since only single_per_period
        forms can ever produce STATUS_DUPLICATED instances.
        """
        # form_2 alone: not single_per_period -> duplicates computation is skipped from the SQL entirely.
        sql = str(m.Instance.objects.with_status(form_ids=[self.form_2.id]).query)
        self.assertNotIn("GROUP BY", sql)

        # form_1 alone: single_per_period -> duplicates computation is kept.
        sql = str(m.Instance.objects.with_status(form_ids=[self.form_1.id]).query)
        self.assertIn("GROUP BY", sql)

        # form_1 and form_2: at least one single_per_period form -> duplicates computation is kept.
        sql = str(m.Instance.objects.with_status(form_ids=[self.form_1.id, self.form_2.id]).query)
        self.assertIn("GROUP BY", sql)

        # No form_ids given: can't know in advance without an extra query, so duplicates computation is
        # kept unconditionally, against every single_per_period form (previous behavior).
        sql = str(m.Instance.objects.with_status().query)
        self.assertIn("GROUP BY", sql)

    def test_instance_status_duplicated_over_exported(self):
        instance_1 = self.create_form_instance(
            form=self.form_1,
            period="202002",
            org_unit=self.org_unit_1,
            last_export_success_at=now(),
            project=None,
        )
        instance_2 = self.create_form_instance(
            form=self.form_1,
            period="202002",
            org_unit=self.org_unit_1,
            last_export_success_at=now(),
            project=None,
        )

        self.assertStatusIs(instance_1, m.Instance.STATUS_DUPLICATED)
        self.assertStatusIs(instance_2, m.Instance.STATUS_DUPLICATED)

    def test_instance_status_counts(self):
        self.create_form_instance(form=self.form_1, period="201901", org_unit=self.org_unit_1, project=None)
        self.create_form_instance(form=self.form_1, period="201901", org_unit=self.org_unit_1, project=None)
        self.create_form_instance(form=self.form_1, period="201902", org_unit=self.org_unit_1, project=None)
        self.create_form_instance(form=self.form_1, period="201903", org_unit=self.org_unit_1, project=None)

        self.create_form_instance(form=self.form_1, period="201901", org_unit=self.org_unit_2, project=None)
        self.create_form_instance(form=self.form_1, period="201902", org_unit=self.org_unit_2, project=None)
        self.create_form_instance(
            form=self.form_1,
            period="201903",
            org_unit=self.org_unit_2,
            last_export_success_at=now(),
            project=None,
        )

        counts = sorted(m.Instance.objects.with_status().counts_by_status(), key=lambda x: x["period"])
        self.assertEqual(
            counts,
            [
                {
                    "period": "201901",
                    "form_id": self.form_1.id,
                    "form__name": "Form 1",
                    "form__form_id": None,
                    "total_count": 3,
                    "ready_count": 1,
                    "duplicated_count": 2,
                    "exported_count": 0,
                },
                {
                    "period": "201902",
                    "form_id": self.form_1.id,
                    "form__name": "Form 1",
                    "form__form_id": None,
                    "total_count": 2,
                    "ready_count": 2,
                    "duplicated_count": 0,
                    "exported_count": 0,
                },
                {
                    "period": "201903",
                    "form_id": self.form_1.id,
                    "form__name": "Form 1",
                    "form__form_id": None,
                    "total_count": 2,
                    "ready_count": 1,
                    "duplicated_count": 0,
                    "exported_count": 1,
                },
            ],
        )

        self.assertEqual(
            sorted(
                m.Instance.objects.filter(period__in=["201903"]).with_status().counts_by_status(),
                key=lambda x: x["period"],
            ),
            [
                {
                    "period": "201903",
                    "form_id": self.form_1.id,
                    "form__name": "Form 1",
                    "form__form_id": None,
                    "total_count": 2,
                    "ready_count": 1,
                    "duplicated_count": 0,
                    "exported_count": 1,
                }
            ],
        )

    def assertStatusIs(self, instance: m.Instance, status: str):
        instance_with_status = m.Instance.objects.with_status().get(pk=instance.pk)
        self.assertEqual(instance_with_status.status, status)

    def test_xml_to_json_should_contains_emoji(self):
        with open("iaso/tests/fixtures/submission_with_emoji.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
            )
        json_instance = instance.get_and_save_json_of_xml()

        self.assertEqual(json_instance["_version"], "2024080903")
        # assert flattened and  lowered case keys
        self.assertEqual(json_instance["prevous_muac_color"], "🟡Yellow")

    def test_xml_to_json_should_contains_chars_encoding(self):
        with open("iaso/tests/fixtures/hydroponics_test_upload_with_encoding.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
            )

        json_instance = instance.get_and_save_json_of_xml()
        self.assertEqual(json_instance["_version"], "201911280919")
        # assert flattened and  lowered case keys
        self.assertEqual(
            json_instance,
            {
                "uuid": "385689b3b55f4739b80dcba5540c5f87",
                "start": "2019-12-02T14:07:52.465+01:00",
                "end": "2019-12-02T14:10:11.380+01:00",
                "today": "2019-12-02",
                "deviceid": "358544083104930",
                "subscriberid": "206300001285696",
                "imei": "358544083104930",
                "simserial": "8932030000106638166",
                "phonenumber": "",
                "user_name": "Tttt",
                "region": "UnCrC8p12UN",
                "prefecture": "IJoQdfGfYsC",
                "district": "tSs16aZvMD4",
                "sous-prefecture": "drMs7e3pDFZ",
                "fosa": "FeNjVewpswJ",
                "year": "2019",
                "quarter": "1",
                "Ident_type_structure": "ce",
                "Ident_type_services": "serv_prot",
                "Ident_type_serv_medical": "0",
                "Ident_type_serv_protect": "1",
                "Ident_type_serv_jurid": "0",
                "Ident_type_serv_psycho": "0",
                "Ident_type_serv_educ": "0",
                "Ident_type_serv_recope": "0",
                "Ident_type_serv_club": "0",
                "Ident_statut": "ong",
                "Ident_eau_courante": "1",
                "Ident_electricite": "0",
                "Ident_nom_responsable": "MAÏGA Encoding",
                "Ident_telephone": "256",
                "fermeture_structure": "sam",
                "Ident_ferm_lundi": "0",
                "Ident_ferm_mardi": "0",
                "Ident_ferm_mercredi": "0",
                "Ident_ferm_jeudi": "0",
                "Ident_ferm_vendredi": "0",
                "Ident_ferm_samedi": "1",
                "Ident_ferm_dim": "0",
                "Ident_ferm_aucun": "0",
                "Ident_serv_cout": "0",
                "Ident_type_batiment": "sem_dur",
                "imgUrl": "1575292156137.jpg",
                "gps": "50.8367386 4.40093901 123.56201171875 49.312",
                "instanceID": "uuid:7ff9b3b4-9404-4702-bbe4-efe2407aef02",
                "_version": "201911280919",
            },
        )

    def test_xml_to_json_should_contains_version(self):
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
            )

        json_instance = instance.get_and_save_json_of_xml()
        self.assertEqual(json_instance["_version"], "201911280919")
        # assert flattened and  lowered case keys
        self.assertEqual(
            json_instance,
            {
                "uuid": "385689b3b55f4739b80dcba5540c5f87",
                "start": "2019-12-02T14:07:52.465+01:00",
                "end": "2019-12-02T14:10:11.380+01:00",
                "today": "2019-12-02",
                "deviceid": "358544083104930",
                "subscriberid": "206300001285696",
                "imei": "358544083104930",
                "simserial": "8932030000106638166",
                "phonenumber": "",
                "user_name": "Tttt",
                "region": "UnCrC8p12UN",
                "prefecture": "IJoQdfGfYsC",
                "district": "tSs16aZvMD4",
                "sous-prefecture": "drMs7e3pDFZ",
                "fosa": "FeNjVewpswJ",
                "year": "2019",
                "quarter": "1",
                "Ident_type_structure": "ce",
                "Ident_type_services": "serv_prot",
                "Ident_type_serv_medical": "0",
                "Ident_type_serv_protect": "1",
                "Ident_type_serv_jurid": "0",
                "Ident_type_serv_psycho": "0",
                "Ident_type_serv_educ": "0",
                "Ident_type_serv_recope": "0",
                "Ident_type_serv_club": "0",
                "Ident_statut": "ong",
                "Ident_eau_courante": "1",
                "Ident_electricite": "0",
                "Ident_nom_responsable": "Chggh",
                "Ident_telephone": "256",
                "fermeture_structure": "sam",
                "Ident_ferm_lundi": "0",
                "Ident_ferm_mardi": "0",
                "Ident_ferm_mercredi": "0",
                "Ident_ferm_jeudi": "0",
                "Ident_ferm_vendredi": "0",
                "Ident_ferm_samedi": "1",
                "Ident_ferm_dim": "0",
                "Ident_ferm_aucun": "0",
                "Ident_serv_cout": "0",
                "Ident_type_batiment": "sem_dur",
                "imgUrl": "1575292156137.jpg",
                "gps": "50.8367386 4.40093901 123.56201171875 49.312",
                "instanceID": "uuid:7ff9b3b4-9404-4702-bbe4-efe2407aef02",
                "_version": "201911280919",
            },
        )

    def test_xml_to_json_with_repeat_group(self):
        """Test that the repeat group is correctly handled

        Note: this also indirectly tests that some paths are always allowed in the XML (see ALWAYS_ALLOWED_PATHS_XML):
        if not, the JSON representation will lack the uuid field.
        """
        with open("iaso/tests/fixtures/odk_instance_repeat_group.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
            )

        with open("iaso/tests/fixtures/odk_instance_repeat_group_form.xlsx", "rb") as form_1_version_1_file:
            survey = parsing.parse_xls_form(form_1_version_1_file)
            form_version = m.FormVersion.objects.create_for_form_and_survey(
                form=self.form_1, survey=survey, xls_file=File(form_1_version_1_file)
            )
            form_version.version_id = "202008121012"  # force version to match instance files
            form_version.save()

        json_instance = instance.get_and_save_json_of_xml()
        # assert flattened and  lowered case keys
        self.assertEqual(
            json_instance,
            {
                "uuid": "33fd651edeca4f799ba60bfdec66d4bf",
                "is_existing": "0",
                "MMD_PER_NAM": "child",
                "last_name": "of mine",
                "gender": "Male",
                "DE_424405": "",
                "DE_2008294": "NVP only",
                "DE_2006098": "4",
                "DE_391382": "",
                "DE_2006101": "1",
                "DE_2006103": "Exclusive",
                "DE_2006104": "0",
                "DE_2005736": "2000",
                "households_note": "",
                "hh_repeat": [
                    {
                        "name": "household 1",
                        "gender": "Male",
                        "age": "42",
                        "street": "streeet 1",
                        "number": "44b",
                        "city": "bxl",
                    },
                    {
                        "name": "household 2",
                        "gender": "Female",
                        "age": "11",
                        "street": "street b",
                        "number": "45",
                        "city": "Namur",
                    },
                ],
                "instanceID": "uuid:87eefa63-7523-479e-bb91-d21aa27cc6e7",
                "_version": "202008121012",
            },
        )

    def test_xml_to_json_should_support_xml_without_version(self):
        with open("iaso/tests/fixtures/hydroponics_test_upload_without_version.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
            )

        json_instance = instance.get_and_save_json_of_xml()
        self.assertTrue("_version" not in json_instance)

    def test_xml_to_json_should_omit_older_answers(self):
        with open("iaso/tests/fixtures/edit_existing_submission_xlsform.xlsx", "rb") as form_1_version_1_file:
            survey = parsing.parse_xls_form(form_1_version_1_file)
            form_version = m.FormVersion.objects.create_for_form_and_survey(
                form=self.form_1, survey=survey, xls_file=File(form_1_version_1_file)
            )
            form_version.version_id = "2022051101"  # force version to match instance files
            form_version.save()

        with open("iaso/tests/fixtures/edit_existing_submission.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
            )

        json_instance = instance.get_and_save_json_of_xml()

        # as described in https://bluesquare.atlassian.net/browse/IA-1351
        #
        # these pmns_qlte_cs_rdc_14_total_max and pmns_qlte_cs_rdc_14_total_point
        # were twice in the xml
        #
        # but in the newer version of the form
        #    grp14/synthesis/pmns_qlte_cs_rdc_14_total_max 26
        # and
        #    grp14/synthesis14/pmns_qlte_cs_rdc_14_total_max 13
        # should be ignored (previous version calculate)

        self.assertEqual(json_instance["pmns_qlte_cs_rdc_14_total_max"], "26")
        self.assertEqual(json_instance["pmns_qlte_cs_rdc_14_total_point"], "26")

    def test_xml_to_json_from_xml_content_matches_parsing_the_stored_file(self):
        """Parsing the raw bytes passed as `xml_content` gives the same json as parsing the stored file."""
        for fixture in [
            "iaso/tests/fixtures/submission_with_emoji.xml",
            "iaso/tests/fixtures/hydroponics_test_upload_with_encoding.xml",
            "iaso/tests/fixtures/odk_instance_repeat_group.xml",
        ]:
            with self.subTest(fixture=fixture):
                with open(fixture, "rb") as f:
                    xml_content = f.read()
                with open(fixture) as f:
                    instance = m.Instance.objects.create(
                        form=self.form_1,
                        period="202001",
                        org_unit=self.org_unit_1,
                        file=UploadedFile(f),
                    )
                json_from_file = instance.get_and_save_json_of_xml()

                json_from_content = instance.get_and_save_json_of_xml(force=True, xml_content=xml_content)

                self.assertEqual(json_from_content, json_from_file)

    def test_xml_to_json_parses_xml_content_instead_of_the_stored_file(self):
        """
        `xml_content` is parsed as-is: the stored file is never read back, not even downloaded
        from S3.
        """
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
            )
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml", "rb") as f:
            xml_content = f.read()
        s3_url = "https://iaso-test.s3.amazonaws.com/instances/hydroponics_test_upload.xml"

        with (
            mock.patch.object(type(instance.file), "url", new_callable=mock.PropertyMock, return_value=s3_url),
            mock.patch("iaso.models.instances.urlopen") as urlopen,
            mock.patch.object(instance.file.storage, "open") as storage_open,
        ):
            json_instance = instance.get_and_save_json_of_xml(xml_content=xml_content)

        urlopen.assert_not_called()
        storage_open.assert_not_called()
        # Values only found in the modified submission
        self.assertEqual(json_instance["Ident_type_serv_medical"], "1")
        self.assertEqual(json_instance["instanceID"], "uuid:7ff9b3b4-9404-4702-bbe4-efe240666new")
        instance.refresh_from_db()
        self.assertEqual(instance.json, json_instance)

    def test_xml_to_json_ignores_xml_content_when_json_already_exists(self):
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance = m.Instance.objects.create(
                form=self.form_1,
                period="202001",
                org_unit=self.org_unit_1,
                file=UploadedFile(f),
                json={"some": "thing"},
            )
        with open("iaso/tests/fixtures/hydroponics_test_upload_modified.xml", "rb") as f:
            xml_content = f.read()

        self.assertEqual(instance.get_and_save_json_of_xml(xml_content=xml_content), {"some": "thing"})

    def test_instances_for_org_unit_hierarchy(self):
        """Test the querying instances within a specific org unit hierarchy"""

        (
            alderaan,
            sluis,
            dagobah,
            first_council,
            second_council,
            first_academy,
            second_academy,
        ) = self.create_simple_hierarchy()

        for _ in range(7):
            self.create_form_instance(org_unit=alderaan, project=None)

        for _ in range(2):
            self.create_form_instance(org_unit=sluis, project=None)

        for _ in range(3):
            self.create_form_instance(org_unit=dagobah, project=None)

        for _ in range(4):
            self.create_form_instance(org_unit=first_council, project=None)
            self.create_form_instance(org_unit=second_council, project=None)

        for _ in range(5):
            self.create_form_instance(org_unit=first_academy, project=None)

        self.assertEqual(7, m.Instance.objects.for_org_unit_hierarchy(alderaan).count())
        self.assertEqual(18, m.Instance.objects.for_org_unit_hierarchy(sluis).count())
        self.assertEqual(16, m.Instance.objects.for_org_unit_hierarchy(dagobah).count())
        self.assertEqual(9, m.Instance.objects.for_org_unit_hierarchy(first_council).count())
        self.assertEqual(4, m.Instance.objects.for_org_unit_hierarchy(second_council).count())
        self.assertEqual(5, m.Instance.objects.for_org_unit_hierarchy(first_academy).count())
        self.assertEqual(0, m.Instance.objects.for_org_unit_hierarchy(second_academy).count())

        # test with multiple org units
        self.assertEqual(13, m.Instance.objects.for_org_unit_hierarchy([first_council, second_council]).count())
        self.assertEqual(25, m.Instance.objects.for_org_unit_hierarchy([alderaan, sluis]).count())
        self.assertEqual(
            16,  # providing first_council and second_council should have no effect here
            m.Instance.objects.for_org_unit_hierarchy([dagobah, first_council, second_council]).count(),
        )

        # membership sanity checks with a single instance
        instance = self.create_form_instance(org_unit=dagobah, project=None)
        self.assertIn(instance, m.Instance.objects.for_org_unit_hierarchy(sluis))
        self.assertIn(instance, m.Instance.objects.for_org_unit_hierarchy(dagobah))
        self.assertNotIn(instance, m.Instance.objects.for_org_unit_hierarchy(first_council))
        self.assertNotIn(instance, m.Instance.objects.for_org_unit_hierarchy(second_council))
        self.assertNotIn(instance, m.Instance.objects.for_org_unit_hierarchy(first_academy))
        self.assertNotIn(instance, m.Instance.objects.for_org_unit_hierarchy(second_academy))

    def create_simple_hierarchy(self):
        alderaan = m.OrgUnit.objects.create(org_unit_type=self.org_unit_type_1, name="Alderaan Sector")
        sluis = m.OrgUnit.objects.create(org_unit_type=self.org_unit_type_1, name="Sluis Sector")
        dagobah = m.OrgUnit.objects.create(org_unit_type=self.org_unit_type_2, parent=sluis, name="Dagobah System")
        first_council = m.OrgUnit.objects.create(
            org_unit_type=self.org_unit_type_3, parent=dagobah, name="First Dagobah Jedi Council"
        )
        second_council = m.OrgUnit.objects.create(
            org_unit_type=self.org_unit_type_3, parent=dagobah, name="Second Dagobah Jedi Council"
        )
        first_academy = m.OrgUnit.objects.create(
            org_unit_type=self.org_unit_type_4, parent=first_council, name="Jedi Academy Dagobah I"
        )
        second_academy = m.OrgUnit.objects.create(
            org_unit_type=self.org_unit_type_4, parent=first_council, name="Jedi Academy Dagobah II"
        )
        alderaan.save()
        sluis.save()
        dagobah.refresh_from_db()
        first_council.refresh_from_db()
        second_council.refresh_from_db()
        first_academy.refresh_from_db()
        second_academy.refresh_from_db()

        return (alderaan, sluis, dagobah, first_council, second_council, first_academy, second_academy)

    def test_org_unit_soft_delete(self):
        instance = self.create_form_instance(form=self.form_1, period="202001", org_unit=self.org_unit_1, project=None)
        self.assertFalse(instance.deleted)
        instance.soft_delete()
        self.assertTrue(instance.deleted)

    def test_filter_on_user_projects(self):
        # Users.
        jane = self.create_user_with_profile(username="jane", account=self.account)
        jane.iaso_profile.projects.set([self.project_1, self.project_2])
        john = self.create_user_with_profile(username="john", account=self.account)
        john.iaso_profile.projects.set([self.project_1])
        jim = self.create_user_with_profile(username="jim", account=self.account)
        user_without_profile = User.objects.create(username="foo")

        # Instances.
        form_instance_1 = self.create_form_instance(form=self.form_1, project=self.project_1)
        form_instance_2 = self.create_form_instance(form=self.form_1, project=self.project_1)
        form_instance_3 = self.create_form_instance(form=self.form_2, project=self.project_2)
        form_instance_4 = self.create_form_instance(form=self.form_2, project=self.project_2)

        total_form_instances = m.Instance.objects.count()

        jane_form_instances = m.Instance.objects.filter_on_user_projects(user=jane)
        self.assertEqual(jane_form_instances.count(), 4)
        self.assertIn(form_instance_1, jane_form_instances)
        self.assertIn(form_instance_2, jane_form_instances)
        self.assertIn(form_instance_3, jane_form_instances)
        self.assertIn(form_instance_4, jane_form_instances)

        john_form_instances = m.Instance.objects.filter_on_user_projects(user=john)
        self.assertEqual(john_form_instances.count(), 2)
        self.assertIn(form_instance_1, john_form_instances)
        self.assertIn(form_instance_2, john_form_instances)

        jim_form_instances = m.Instance.objects.filter_on_user_projects(user=jim)
        self.assertEqual(jim_form_instances.count(), total_form_instances)

        user_without_profile_form_instances = m.Instance.objects.filter_on_user_projects(user=user_without_profile)
        self.assertEqual(user_without_profile_form_instances.count(), total_form_instances)

    def test_convert_location_from_field(self):
        """
        `convert_location_from_field()` should not fail when accuracy is missing.
        """
        self.form_1.location_field = "gps"
        self.form_1.save()

        instance = self.create_form_instance(form=self.form_1, project=self.project_1)

        # All coords: latitude + longitude + altitude + accuracy.
        instance.json = {"gps": "11.716788 -3.339844 0.0 5.1"}
        instance.save()
        instance.convert_location_from_field()
        self.assertEqual(instance.location, "SRID=4326;POINT Z (-3.339844 11.716788 0)")
        self.assertEqual(instance.accuracy, 5.1)

        # Coords without accuracy.
        instance.json = {"gps": "11.716788 -3.339844 0.0"}
        instance.save()
        instance.convert_location_from_field()
        self.assertEqual(instance.location, "SRID=4326;POINT Z (-3.339844 11.716788 0)")
        self.assertEqual(instance.accuracy, None)

        # An accuracy too large for its column.
        for accuracy, saved in (("99999", 99999), ("99999.999", 99999), ("123456", 99999), ("-123456", -99999)):
            with self.subTest(accuracy=accuracy):
                instance.json = {"gps": f"11.716788 -3.339844 0.0 {accuracy}"}
                instance.convert_location_from_field()
                instance.refresh_from_db()
                self.assertEqual(instance.accuracy, saved)


class InstanceAPITestCase(APITestCase, InstanceBase):
    @classmethod
    def setUpTestData(cls):
        InstanceBase.prepare_setup_data()

    def test_retrieve_status(self):
        # Prepare data like in other test
        self.set_up_instances_for_status_testing()

        # Authenticate & query API endpoint
        self.client.force_authenticate(self.yoda)
        response_1 = self.client.get(f"/api/instances/{self.instance_1.id}/", format="json")
        json_1 = self.assertJSONResponse(response_1, status.HTTP_200_OK)
        response_2 = self.client.get(f"/api/instances/{self.instance_2.id}/", format="json")
        json_2 = self.assertJSONResponse(response_2, status.HTTP_200_OK)
        response_3 = self.client.get(f"/api/instances/{self.instance_3.id}/", format="json")
        json_3 = self.assertJSONResponse(response_3, status.HTTP_200_OK)
        response_4 = self.client.get(f"/api/instances/{self.instance_4.id}/", format="json")
        json_4 = self.assertJSONResponse(response_4, status.HTTP_200_OK)
        response_5 = self.client.get(f"/api/instances/{self.instance_5.id}/", format="json")
        json_5 = self.assertJSONResponse(response_5, status.HTTP_200_OK)
        response_6 = self.client.get(f"/api/instances/{self.instance_6.id}/", format="json")
        json_6 = self.assertJSONResponse(response_6, status.HTTP_200_OK)

        # Check results
        self.assertStatusesAreEqual(self.instance_1, json_1["status"], m.Instance.STATUS_READY)
        self.assertStatusesAreEqual(self.instance_2, json_2["status"], m.Instance.STATUS_DUPLICATED)
        self.assertStatusesAreEqual(self.instance_3, json_3["status"], m.Instance.STATUS_DUPLICATED)
        self.assertStatusesAreEqual(self.instance_4, json_4["status"], m.Instance.STATUS_EXPORTED)
        self.assertStatusesAreEqual(self.instance_5, json_5["status"], m.Instance.STATUS_READY)
        self.assertStatusesAreEqual(self.instance_6, json_6["status"], m.Instance.STATUS_READY)

    def assertStatusesAreEqual(self, instance: m.Instance, api_status: str, expected_status: str):
        instance_with_status = m.Instance.objects.with_status().get(pk=instance.pk)
        self.assertEqual(instance_with_status.status, api_status)
        self.assertEqual(instance_with_status.status, expected_status)
        self.assertEqual(api_status, expected_status)


class ReferenceInstanceTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org_unit_type = m.OrgUnitType.objects.create(name="Sector", short_name="Sec")
        cls.form = m.Form.objects.create(name="Vaccine form")
        cls.org_unit = m.OrgUnit.objects.create(org_unit_type=cls.org_unit_type, name="Org Unit")
        cls.instance = m.Instance.objects.create(form=cls.form, org_unit=cls.org_unit)

    def test_flag_reference_instance_exception_no_form(self):
        instance_without_form = m.Instance.objects.create(form=None, org_unit=None)
        with self.assertRaises(ValidationError) as error:
            instance_without_form.flag_reference_instance(self.org_unit)
        self.assertIn("The Instance must be linked to a Form.", error.exception.message)

    def test_flag_reference_instance_exception_no_orgunittype(self):
        org_unit_without_org_unit_type = m.OrgUnit.objects.create(org_unit_type=None)
        with self.assertRaises(ValidationError) as error:
            self.instance.flag_reference_instance(org_unit_without_org_unit_type)
        self.assertIn("The OrgUnit must be linked to a OrgUnitType.", error.exception.message)

    def test_flag_reference_instance_exception_not_a_reference_form(self):
        form_not_in_reference_forms = m.Form.objects.create(name="Vaccine form")
        instance = m.Instance.objects.create(form=form_not_in_reference_forms, org_unit=self.org_unit)
        with self.assertRaises(ValidationError) as error:
            instance.flag_reference_instance(self.org_unit)
        self.assertIn("The submission must be an instance of a reference form.", error.exception.message)

    def test_flag_reference_instance(self):
        self.org_unit_type.reference_forms.add(self.form)
        org_unit_reference_instance = self.instance.flag_reference_instance(self.org_unit)
        self.assertEqual(1, self.org_unit.reference_instances.count())
        self.assertEqual(org_unit_reference_instance.org_unit, self.org_unit)
        self.assertEqual(org_unit_reference_instance.form, self.form)
        self.assertEqual(org_unit_reference_instance.instance, self.instance)
        self.assertEqual(self.instance, self.org_unit.reference_instances.first())

    def test_unflag_reference_instance(self):
        self.org_unit_type.reference_forms.add(self.form)
        self.instance.flag_reference_instance(self.org_unit)
        self.assertEqual(1, self.org_unit.reference_instances.count())
        self.instance.unflag_reference_instance(self.org_unit)
        self.assertEqual(0, self.org_unit.reference_instances.count())

    def test_is_instance_of_reference_form(self):
        self.assertFalse(self.instance.is_instance_of_reference_form)
        self.org_unit_type.reference_forms.add(self.form)
        self.assertTrue(self.instance.is_instance_of_reference_form)

    def test_is_reference_instance(self):
        self.assertFalse(self.instance.is_reference_instance)
        m.OrgUnitReferenceInstance.objects.create(org_unit=self.org_unit, instance=self.instance, form=self.form)
        self.assertTrue(self.instance.is_reference_instance)


class InstanceUploadToTestCase(FileUploadToTestCase):
    FILE_NAME = "test.xml"
    FILE_PATH = f"iaso/tests/fixtures/{FILE_NAME}"

    def test_upload_to_happy_path(self):
        # Upload with a user that belongs to a (correctly named) account
        with open(self.FILE_PATH, "rb") as xml_file:
            instance = m.Instance.objects.create(
                created_by=self.user_1,
                file=UploadedFile(xml_file),
            )

        expected_file_name = f"{self.account_1.short_sanitized_name}_{self.account_1.id}/instances/{instance.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        self.assertEqual(instance.file.name, expected_file_name)

    def test_upload_to_anonymous_user(self):
        with open(self.FILE_PATH, "rb") as xml_file:
            instance = m.Instance.objects.create(
                file=UploadedFile(xml_file),
            )

        expected_file_name = f"unknown_account/instances/{instance.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        self.assertEqual(instance.file.name, expected_file_name)

    def test_upload_to_invalid_account_name(self):
        with open(self.FILE_PATH, "rb") as xml_file:
            instance = m.Instance.objects.create(
                created_by=self.user_2,
                file=UploadedFile(xml_file),
            )

        expected_file_name = (
            f"invalid_name_{self.account_2.id}/instances/{instance.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        )
        self.assertEqual(instance.file.name, expected_file_name)

    def test_upload_to_user_no_profile(self):
        with open(self.FILE_PATH, "rb") as xml_file:
            instance = m.Instance.objects.create(
                created_by=self.user_no_profile,
                file=UploadedFile(xml_file),
            )

        expected_file_name = f"unknown_account/instances/{instance.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        self.assertEqual(instance.file.name, expected_file_name)

    def test_upload_to_long_file_name_is_not_truncated(self):
        # Longer than Django's default `max_length` of 100, which would truncate it and append a random suffix
        long_file_name = f"{'a' * 150}.xml"
        with QueryProfiler() as profiler:
            instance = m.Instance.objects.create(
                created_by=self.user_1,
                file=ContentFile(b"<data/>", name=long_file_name),
            )

        expected_file_name = f"{self.account_1.short_sanitized_name}_{self.account_1.id}/instances/{instance.created_at.strftime('%Y_%m')}/{long_file_name}"
        self.assertGreater(len(expected_file_name), 100)
        self.assertEqual(instance.file.name, expected_file_name)
        # A single `exists()` (a HEAD on S3) to check the name is available
        profiler.assertStorageCalls({"exists": [expected_file_name], "_save": [expected_file_name]})

    def test_upload_to_file_name_over_max_length_is_truncated(self):
        # Over the field's `max_length` of 255: Django truncates it and appends a random suffix, after checking the
        # original name with an extra `exists()` (an extra HEAD on S3) - what every name over 100 chars used to cost.
        too_long_file_name = f"{'a' * 300}.xml"
        with QueryProfiler() as profiler:
            instance = m.Instance.objects.create(
                created_by=self.user_1,
                file=ContentFile(b"<data/>", name=too_long_file_name),
            )
        prefix = f"{self.account_1.short_sanitized_name}_{self.account_1.id}/instances/{instance.created_at.strftime('%Y_%m')}/"

        self.assertEqual(len(instance.file.name), 255)
        self.assertTrue(instance.file.name.startswith(f"{prefix}aaa"))
        self.assertTrue(instance.file.name.endswith(".xml"))
        self.assertNotEqual(instance.file.name, f"{prefix}{too_long_file_name}")
        profiler.assertStorageCalls(
            {"exists": [f"{prefix}{too_long_file_name}", instance.file.name], "_save": [instance.file.name]}
        )


class InstanceFileUploadToTestCase(FileUploadToTestCase):
    FILE_NAME = "test.xml"
    FILE_PATH = f"iaso/tests/fixtures/{FILE_NAME}"

    def test_upload_to_happy_path(self):
        # Upload with a user that belongs to a (correctly named) account
        instance = m.Instance.objects.create(
            created_by=self.user_1,
        )
        with open(self.FILE_PATH, "rb") as xml_file:
            instance_file = m.InstanceFile.objects.create(
                file=UploadedFile(xml_file),
                instance=instance,
            )

        expected_file_name = f"{self.account_1.short_sanitized_name}_{self.account_1.id}/instance_files/{instance_file.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        self.assertEqual(instance_file.file.name, expected_file_name)

    def test_upload_to_anonymous_user(self):
        instance = m.Instance.objects.create()
        with open(self.FILE_PATH, "rb") as xml_file:
            instance_file = m.InstanceFile.objects.create(
                file=UploadedFile(xml_file),
                instance=instance,
            )

        expected_file_name = (
            f"unknown_account/instance_files/{instance_file.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        )
        self.assertEqual(instance_file.file.name, expected_file_name)

    def test_upload_to_invalid_account_name(self):
        instance = m.Instance.objects.create(
            created_by=self.user_2,
        )
        with open(self.FILE_PATH, "rb") as xml_file:
            instance_file = m.InstanceFile.objects.create(
                file=UploadedFile(xml_file),
                instance=instance,
            )

        expected_file_name = f"invalid_name_{self.account_2.id}/instance_files/{instance_file.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        self.assertEqual(instance_file.file.name, expected_file_name)

    def test_upload_to_user_no_profile(self):
        instance = m.Instance.objects.create(
            created_by=self.user_no_profile,
        )
        with open(self.FILE_PATH, "rb") as xml_file:
            instance_file = m.InstanceFile.objects.create(
                file=UploadedFile(xml_file),
                instance=instance,
            )

        expected_file_name = (
            f"unknown_account/instance_files/{instance_file.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        )
        self.assertEqual(instance_file.file.name, expected_file_name)

    def test_upload_to_long_file_name_is_not_truncated(self):
        # Longer than Django's default `max_length` of 100, which would truncate it and append a random suffix
        long_file_name = f"{'a' * 150}.webp"
        instance = m.Instance.objects.create(created_by=self.user_1)
        instance_file = m.InstanceFile.objects.create(
            file=ContentFile(b"image", name=long_file_name),
            instance=instance,
        )

        expected_file_name = f"{self.account_1.short_sanitized_name}_{self.account_1.id}/instance_files/{instance_file.created_at.strftime('%Y_%m')}/{long_file_name}"
        self.assertGreater(len(expected_file_name), 100)
        self.assertEqual(instance_file.file.name, expected_file_name)

    def test_upload_to_no_instance(self):
        with open(self.FILE_PATH, "rb") as xml_file:
            instance_file = m.InstanceFile.objects.create(
                file=UploadedFile(xml_file),
            )

        expected_file_name = (
            f"unknown_account/instance_files/{instance_file.created_at.strftime('%Y_%m')}/{self.FILE_NAME}"
        )
        self.assertEqual(instance_file.file.name, expected_file_name)


class InstanceFilterForAccountTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.belgium = m.Account.objects.create(name="Belgium")
        belgium_project_1 = m.Project.objects.create(name="Belgium project 1", account=cls.belgium, app_id="be.app1")
        belgium_project_2 = m.Project.objects.create(name="Belgium project 2", account=cls.belgium, app_id="be.app2")
        france = m.Account.objects.create(name="France")
        france_project = m.Project.objects.create(name="France project", account=france, app_id="fr.app")
        form = m.Form.objects.create(name="Form")
        cls.belgium_instance_1 = m.Instance.objects.create(form=form, project=belgium_project_1)
        cls.belgium_instance_2 = m.Instance.objects.create(form=form, project=belgium_project_2)
        m.Instance.objects.create(form=form, project=france_project)
        m.Instance.objects.create(form=form, project=None)

    def test_filter_for_account(self):
        self.assertCountEqual(
            m.Instance.objects.filter_for_account(self.belgium.id),
            [self.belgium_instance_1, self.belgium_instance_2],
        )
