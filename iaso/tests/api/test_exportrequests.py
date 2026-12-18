from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.core.files.uploadedfile import UploadedFile
from rest_framework import status

from iaso import models as m
from iaso.dhis2.export_request_builder import ExportRequestBuilder
from iaso.models.common import ValidationWorkflowArtefactStatus
from iaso.test import APITestCase


User = get_user_model()


class ExportRequestsAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maxDiff = None
        organization = m.Organization.objects.create(name="Zelda")
        account = m.Account(name="Zelda", organization=organization)

        source = m.DataSource.objects.create(name="Korogu", organization=organization)
        version = m.SourceVersion.objects.create(data_source=source, number=1)
        account.default_version = version
        account.save()

        cls.project = m.Project(name="Hyrule", app_id="magic.countries.hyrule.collect", account=account)
        cls.project.save()

        source.projects.add(cls.project)

        unit_type = m.OrgUnitType(name="Village", short_name="Vil", organization=organization)
        unit_type.save()
        cls.project.unit_types.add(unit_type)
        cls.village_unit_type = unit_type

        user = User.objects.create(username="link")
        user.set_password("tiredofplayingthesameagain")
        user.save()
        p = m.Profile(user=user, account=account)
        p.save()
        cls.user = user

        cls.village_1 = m.OrgUnit.objects.create(name="Akkala", org_unit_type=unit_type, version=version)
        cls.village_2 = m.OrgUnit.objects.create(name="Kakariko", org_unit_type=unit_type, version=version)
        form = m.Form(name="Quantity FORM")
        form.period_type = "monthly"
        form.single_per_period = True
        form.save()
        cls.form = form

        form_version = m.FormVersion.objects.create(form=form, version_id=1)
        cls.form_version = form_version

        mapping = m.Mapping.objects.create(form=form, data_source=source, mapping_type="AGGREGATE")
        m.MappingVersion.objects.create(name="aggregate", form_version=form_version, mapping=mapping, json={})

    def build_instance(self, org_unit, instance_uuid, period):
        with open("iaso/tests/fixtures/hydroponics_test_upload.xml") as f:
            instance = m.Instance()
            instance.uuid = instance_uuid
            instance.export_id = "EVENT_DHIS2_UID"
            instance.org_unit = org_unit
            instance.json = {"question1": "1"}
            instance.location = Point(1.5, 7.3, 0)
            instance.period = period
            instance.form = self.form
            instance.project = self.project
            instance.file = UploadedFile(f)
            instance.json = {"question_1": "answer1", "_version": 1}
            instance.save()
        return instance

    def uuid(self, number):
        return str(number) + "b7c3954-f69a-4b99-83b1-db73957b32b" + str(number)

    def test_exportrequests_list_without_auth(self):
        """GET /exportrequests/ without auth should result in a 401"""

        response = self.client.get("/api/exportrequests/")
        self.assertEqual(status.HTTP_401_UNAUTHORIZED, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])

    def test_exportrequests_list(self):
        """GET /exportrequests/ should return counts"""

        self.build_instance(self.village_1, self.uuid(1), "201901")
        self.build_instance(self.village_1, self.uuid(2), "201901")
        self.build_instance(self.village_1, self.uuid(3), "201902")
        self.build_instance(self.village_1, self.uuid(4), "201903")

        self.build_instance(self.village_2, self.uuid(5), "201901")
        self.build_instance(self.village_2, self.uuid(6), "201902")

        ExportRequestBuilder().build_export_request(filters={"period_ids": "201901,201902"}, launcher=self.user)
        ExportRequestBuilder().build_export_request(filters={"period_ids": "201903"}, launcher=self.user)

        self.client.force_authenticate(self.user)

        response = self.client.get("/api/exportrequests/")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])
        response_data = response.json()

        self.assertEqual(response_data["export_requests"][0]["stats"]["instance_count"], 1)
        self.assertEqual(response_data["export_requests"][0]["params"]["filters"]["period_ids"], "201903")
        self.assertEqual(response_data["export_requests"][1]["stats"]["instance_count"], 3)
        self.assertEqual(response_data["export_requests"][1]["params"]["filters"]["period_ids"], "201901,201902")

    def test_exportrequests_create_works(self):
        self.build_instance(self.village_1, self.uuid(1), "201901")
        self.build_instance(self.village_1, self.uuid(2), "201901")
        self.build_instance(self.village_1, self.uuid(3), "201902")
        self.build_instance(self.village_1, self.uuid(4), "201903")

        self.build_instance(self.village_2, self.uuid(5), "201901")
        self.build_instance(self.village_2, self.uuid(6), "201902")

        self.client.force_authenticate(self.user)

        response = self.client.post("/api/exportrequests/", data={"period_ids": "201901,201902"})

        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])

        self.assertPartial(
            {
                "task": {
                    "created_by": {
                        "first_name": "",
                        "full_name": "",
                        "id": self.user.id,
                        "last_name": "",
                        "username": "link",
                    },
                    "launcher": {
                        "first_name": "",
                        "full_name": "",
                        "id": self.user.id,
                        "last_name": "",
                        "username": "link",
                    },
                    "name": "dhis2_submission_exporter_task",
                    "progress_message": None,
                    "progress_value": 0,
                    "status": "QUEUED",
                }
            },
            response.json(),
        )

    def test_exportrequests_create_validate_dates(self):
        from iaso.api import query_params as query

        date_fields = [
            query.DATE_FROM,
            query.DATE_TO,
            query.MODIFICATION_DATE_FROM,
            query.MODIFICATION_DATE_TO,
            query.SENT_DATE_FROM,
            query.SENT_DATE_TO,
        ]

        for param in date_fields:
            with self.subTest(param=param):
                self.client.force_authenticate(self.user)
                response = self.client.post("/api/exportrequests/", data={param: "2019-15-41"})
                self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
                self.assertEqual("application/json", response["Content-Type"])
                self.assertEqual(
                    response.json(),
                    {
                        "non_field_errors": [
                            "Parameter '" + param + "' must be a valid ISO date (yyyy-MM-dd), received '2019-15-41'"
                        ]
                    },
                )

    def test_exportrequests_create_works_for_dates(self):
        self.build_instance(self.village_1, self.uuid(1), "201901")
        self.build_instance(self.village_1, self.uuid(2), "201901")
        self.build_instance(self.village_1, self.uuid(3), "201902")
        self.build_instance(self.village_1, self.uuid(4), "201903")

        self.build_instance(self.village_2, self.uuid(5), "201901")
        self.build_instance(self.village_2, self.uuid(6), "201902")

        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/exportrequests/", data={"period_ids": "201901,201902", "dateFrom": "2019-01-11"}
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])

        self.assertPartial(
            {
                "task": {
                    "created_by": {
                        "first_name": "",
                        "full_name": "",
                        "id": self.user.id,
                        "last_name": "",
                        "username": "link",
                    },
                    "launcher": {
                        "first_name": "",
                        "full_name": "",
                        "id": self.user.id,
                        "last_name": "",
                        "username": "link",
                    },
                    "name": "dhis2_submission_exporter_task",
                    "progress_message": None,
                    "progress_value": 0,
                    "status": "QUEUED",
                }
            },
            response.json(),
        )

    def test_exportrequests_create_filters_on_workflow_and_validation_status(self):
        approved = self.build_instance(self.village_1, self.uuid(1), "201901")
        rejected = self.build_instance(self.village_1, self.uuid(2), "201902")
        no_status = self.build_instance(self.village_2, self.uuid(3), "201901")
        approved.general_validation_status = ValidationWorkflowArtefactStatus.APPROVED
        approved.save()
        rejected.general_validation_status = ValidationWorkflowArtefactStatus.REJECTED
        rejected.save()
        workflow = self.create_validation_workflow(account=self.project.account, forms=[self.form])
        other_workflow = self.create_validation_workflow(account=self.project.account, name="Other workflow")
        self.client.force_authenticate(self.user)

        def exported_instance_ids(filters):
            response = self.client.post("/api/exportrequests/", data=filters)
            self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.json())
            export_request = m.ExportRequest.objects.latest("id")
            exported_ids = set(export_request.exportstatus_set.values_list("instance_id", flat=True))
            # free the instances for the next export request
            export_request.delete()
            return exported_ids

        self.assertEqual(
            exported_instance_ids({"validation_status": ValidationWorkflowArtefactStatus.APPROVED}), {approved.id}
        )
        self.assertEqual(
            exported_instance_ids({"workflow_ids": str(workflow.id)}), {approved.id, rejected.id, no_status.id}
        )
        self.assertEqual(
            exported_instance_ids(
                {"workflow_ids": str(workflow.id), "validation_status": ValidationWorkflowArtefactStatus.REJECTED}
            ),
            {rejected.id},
        )

        response = self.client.post("/api/exportrequests/", data={"workflow_ids": str(other_workflow.id)})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(response.json()["code"], "NothingToExportError")

    def test_exportrequests_create_filters_on_org_unit_status(self):
        self.village_1.validation_status = m.OrgUnit.VALIDATION_REJECTED
        self.village_1.save()
        self.village_2.validation_status = m.OrgUnit.VALIDATION_VALID
        self.village_2.save()
        self.build_instance(self.village_1, self.uuid(1), "201901")
        valid = self.build_instance(self.village_2, self.uuid(2), "201901")
        self.client.force_authenticate(self.user)

        response = self.client.post("/api/exportrequests/", data={"org_unit_status": m.OrgUnit.VALIDATION_VALID})

        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.json())
        export_request = m.ExportRequest.objects.latest("id")
        self.assertEqual(list(export_request.exportstatus_set.values_list("instance_id", flat=True)), [valid.id])

    def test_exportrequests_create_ko_when_bad_filter(self):
        self.build_instance(self.village_1, self.uuid(1), "201901")
        self.client.force_authenticate(self.user)

        response = self.client.post("/api/exportrequests/", data={"period_ids": "204112"})

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])
        response_data = response.json()
        self.assertEqual(response_data["code"], "NothingToExportError")

    def test_exportrequests_create_ko_when_no_version(self):
        instance = self.build_instance(self.village_1, self.uuid(1), "201901")
        instance.json = {"demo": "noversion"}
        instance.save()

        self.client.force_authenticate(self.user)

        response = self.client.post("/api/exportrequests/", data={"period_ids": "201901"})

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])
        response_data = response.json()
        self.assertEqual(
            response_data,
            {
                "code": "NoVersionError",
                "message": "No version specified (_version or version) in instance json : "
                + str(instance.id)
                + " {'demo': 'noversion'}",
            },
        )
