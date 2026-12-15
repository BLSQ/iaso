import datetime
import json
import uuid

from unittest import mock

from django.core.files import File
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework import status

from iaso import models as m
from iaso.models import Entity, EntityType, FormVersion, Instance, Project
from iaso.permissions.core_permissions import CORE_ENTITY_TYPE_WRITE_PERMISSION, CORE_SUBMISSIONS_PERMISSION
from iaso.test import APITestCase


class EntityTypeAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.star_wars = m.Account.objects.create(name="Star Wars")
        cls.the_gang = m.Account.objects.create(name="The Gang")

        sw_source = m.DataSource.objects.create(name="Galactic Empire")
        cls.sw_source = sw_source
        sw_version = m.SourceVersion.objects.create(data_source=sw_source, number=1)
        cls.star_wars.default_version = sw_version
        cls.star_wars.save()
        cls.sw_version = sw_version

        cls.yoda = cls.create_user_with_profile(
            username="yoda",
            account=cls.star_wars,
            permissions=[CORE_SUBMISSIONS_PERMISSION, CORE_ENTITY_TYPE_WRITE_PERMISSION],
        )
        cls.chewie = cls.create_user_with_profile(
            username="chewie", account=cls.star_wars, permissions=[CORE_SUBMISSIONS_PERMISSION]
        )

        cls.jedi_council = m.OrgUnitType.objects.create(name="Jedi Council", short_name="Cnc")

        cls.jedi_council_corruscant = m.OrgUnit.objects.create(
            name="Coruscant Jedi Council", validation_status=m.OrgUnit.VALIDATION_VALID
        )
        cls.jedi_council_corruscan_unvalidated = m.OrgUnit.objects.create(name="Coruscant Jedi Council")

        cls.project = m.Project.objects.create(
            name="Hydroponic gardens", app_id="stars.empire.agriculture.hydroponics", account=cls.star_wars
        )

        cls.form_1 = m.Form.objects.create(name="Hydroponics study", period_type=m.MONTH, single_per_period=True)

        cls.create_form_instance(
            form=cls.form_1, period="202001", org_unit=cls.jedi_council_corruscant, project=cls.project
        )
        cls.create_form_instance(
            form=cls.form_1, period="202002", org_unit=cls.jedi_council_corruscant, project=cls.project
        )
        cls.create_form_instance(
            form=cls.form_1, period="202002", org_unit=cls.jedi_council_corruscant, project=cls.project
        )
        cls.create_form_instance(
            form=cls.form_1, period="202003", org_unit=cls.jedi_council_corruscant, project=cls.project
        )

        cls.instance_with_unvalidated_ou = cls.create_form_instance(
            form=cls.form_1, period="202004", org_unit=cls.jedi_council_corruscan_unvalidated, project=cls.project
        )

        cls.form_2 = m.Form.objects.create(
            name="Hydroponic public survey",
            form_id="sample2",
            device_field="deviceid",
            location_field="geoloc",
            period_type="QUARTER",
            single_per_period=True,
        )

        # Form without period
        cls.form_3 = m.Form.objects.create(
            name="Hydroponic public survey III",
            form_id="sample34",
            device_field="deviceid",
            location_field="geoloc",
            # period_type="QUARTER",
            # single_per_period=True,
        )

        cls.form_4 = m.Form.objects.create(
            name="Hydroponic public survey IV",
            form_id="sample26",
            device_field="deviceid",
            location_field="geoloc",
            period_type="QUARTER",
            single_per_period=True,
        )

        form_2_file_mock = mock.MagicMock(spec=File)
        form_2_file_mock.name = "test.xml"
        cls.form_2.form_versions.create(file=form_2_file_mock, version_id="2020022401")
        cls.form_2.org_unit_types.add(cls.jedi_council)
        cls.create_form_instance(form=cls.form_2, period="202001", org_unit=cls.jedi_council_corruscant, project=None)
        cls.form_2.save()

        # Instance saved without period
        cls.form_3.form_versions.create(file=form_2_file_mock, version_id="2020022401")
        cls.form_3.org_unit_types.add(cls.jedi_council)
        cls.create_form_instance(form=cls.form_3, org_unit=cls.jedi_council_corruscant, project=None)
        cls.form_3.save()

        # A deleted Instance
        cls.form_4.form_versions.create(file=form_2_file_mock, version_id="2020022402")
        cls.form_4.org_unit_types.add(cls.jedi_council)
        cls.create_form_instance(
            form=cls.form_4, period="2020Q1", org_unit=cls.jedi_council_corruscant, deleted=True, project=None
        )
        cls.form_4.save()

        cls.project.unit_types.add(cls.jedi_council)
        cls.project.forms.add(cls.form_1)
        cls.project.forms.add(cls.form_2)
        cls.project.forms.add(cls.form_3)
        cls.project.forms.add(cls.form_4)
        sw_source.projects.add(cls.project)
        cls.project.save()

    def test_create_entity_type(self):
        self.client.force_authenticate(self.yoda)

        payload = {
            "name": "New Entity Type",
            "reference_form": self.form_1.id,
            "account": self.yoda.iaso_profile.account.pk,
        }

        response = self.client.post("/api/entitytypes/", data=payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_create_entity_type_without_permission(self):
        self.client.force_authenticate(self.chewie)

        payload = {
            "name": "New Entity Type",
            "reference_form": self.form_1.id,
            "account": self.yoda.iaso_profile.account.pk,
        }

        response = self.client.post("/api/entitytypes/", data=payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_get_entity_type(self):
        entity_type = EntityType.objects.create(
            name="Entity Type",
            code="entity_type",
            reference_form=self.form_1,
            account=self.star_wars,
            is_active=True,
            fields_list_view=["field1", "field2"],
            fields_detail_info_view=["field3", "field4"],
            fields_duplicate_search=["field5", "field6"],
            prevent_add_if_duplicate_found=True,
        )

        self.client.force_authenticate(self.yoda)
        response = self.client.get("/api/entitytypes/", format="json")
        response_data = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(len(response_data), 1)
        result = response_data[0]
        self.assertEqual(result["id"], entity_type.id)
        self.assertEqual(result["name"], entity_type.name)
        self.assertEqual(result["code"], entity_type.code)
        self.assertEqual(result["reference_form"], entity_type.reference_form.id)
        self.assertEqual(result["account"], entity_type.account.id)
        self.assertEqual(result["entities_count"], 0)
        self.assertEqual(result["fields_list_view"], entity_type.fields_list_view)
        self.assertEqual(result["fields_detail_info_view"], entity_type.fields_detail_info_view)
        self.assertEqual(result["fields_duplicate_search"], entity_type.fields_duplicate_search)
        self.assertEqual(result["prevent_add_if_duplicate_found"], entity_type.prevent_add_if_duplicate_found)
        self.assertIsNotNone(result["created_at"])
        self.assertIsNotNone(result["updated_at"])

    def test_update_entity_type(self):
        self.client.force_authenticate(self.yoda)

        post_payload = {
            "name": "New Entity Type_test",
            "reference_form": self.form_1.id,
            "account": self.yoda.iaso_profile.account.pk,
        }

        self.client.post("/api/entitytypes/", data=post_payload, format="json")

        patch_payload = {
            "name": "New Entity Type_test_2",
            "reference_form": self.form_1.id,
            "account": self.yoda.iaso_profile.account.pk,
        }

        response = self.client.patch(
            f"/api/entitytypes/{EntityType.objects.last().pk}/", data=patch_payload, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_update_entity_type_without_permission(self):
        self.client.force_authenticate(self.yoda)

        post_payload = {
            "name": "New Entity Type_test",
            "reference_form": self.form_1.id,
            "account": self.yoda.iaso_profile.account.pk,
        }
        self.client.post("/api/entitytypes/", data=post_payload, format="json")

        self.client.force_authenticate(self.chewie)

        patch_payload = {
            "name": "New Entity Type_test_2",
            "reference_form": self.form_1.id,
            "account": self.yoda.iaso_profile.account.pk,
        }

        response = self.client.patch(
            f"/api/entitytypes/{EntityType.objects.last().pk}/", data=patch_payload, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_entity_type_are_unique_per_account(self):
        self.client.force_authenticate(self.yoda)

        EntityType.objects.create(
            name="beneficiary", reference_form=self.form_1, account=self.yoda.iaso_profile.account
        )

        payload = {
            "name": "beneficiary",
            "reference_form": self.form_1.id,
            "account": self.yoda.iaso_profile.account.pk,
        }

        response = self.client.post("/api/entitytypes/", data=payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_entity_types_are_multitenancy(self):
        self.client.force_authenticate(self.yoda)
        EntityType.objects.create(
            name="beneficiary", reference_form=self.form_1, account=self.yoda.iaso_profile.account
        )

        EntityType.objects.create(name="other account beneficiary", reference_form=self.form_1, account=self.the_gang)

        payload = {"name": "patient", "reference_form": self.form_1.id, "account": self.the_gang.pk}

        response = self.client.post("/api/entitytypes/", data=payload, format="json")
        get_response = self.client.get("/api/entitytypes/")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(EntityType.objects.get(name="patient").account, self.yoda.iaso_profile.account)
        self.assertCountEqual([entity_type["name"] for entity_type in get_response.json()], ["beneficiary", "patient"])

    def test_get_mobile_entity_types(self):
        self.client.force_authenticate(self.yoda)
        account = self.yoda.iaso_profile.account
        name = "beneficiary"
        code = f"{name}_{account.id}"
        # same account as logged user
        EntityType.objects.create(name=name, reference_form=self.form_1, account=account, code=code)

        # different account
        EntityType.objects.create(
            name=name,
            reference_form=self.form_1,
            account=self.the_gang,
            code=f"{name}_{self.the_gang.id}",
        )

        response = self.client.get(f"/api/mobile/entitytypes/?app_id={self.project.app_id}")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["code"], code)

    def test_get_entities_by_entity_type(self):
        self.client.force_authenticate(self.yoda)

        with open("iaso/tests/fixtures/test_entity_data.xml", "rb") as f:
            file = File(f)
            instance = Instance.objects.get(period=202001, form=self.form_1)
            instance.file = file
            instance.uuid = "2b05d9ab-2ak9-4080-ab4d-03661fb29730"
            instance.json = {
                "muac": "13",
                "oedema": "0",
                "y_prog": "prog_otp",
                "_version": "2022090601",
                "ref_to_sc": "The child will be referred to SC!",
                "instanceID": "uuid:4901dff4-30af-49e2-afd1-42970bb8f03d",
                "child_color": "muac_green",
                "confirm_otp": "",
                "g_admi_type": "mam",
                "color_answer": "Green ðŸŸ¢",
                "color_output": "",
                "counsuelling_type": "therap_foods",
            }
            instance.save()

            instance2 = self.instance_with_unvalidated_ou
            instance2.file = file
            instance2.uuid = "2b05d9ab-2ak9-4080-ab4d-03661fb29739"
            instance2.json = {
                "muac": "13",
                "oedema": "0",
                "y_prog": "prog_otp",
                "_version": "2022090601",
                "ref_to_sc": "The child will be referred to SC!",
                "instanceID": "uuid:4901dff4-30af-49e2-afd1-42970bb8f03d",
                "child_color": "muac_green",
                "confirm_otp": "",
                "g_admi_type": "mam",
                "color_answer": "Green ðŸŸ¢",
                "color_output": "",
                "counsuelling_type": "therap_foods",
            }
            instance2.save()

            instance3 = Instance.objects.create(
                period=202001, form=self.form_1, org_unit=self.jedi_council_corruscant, project=self.project
            )
            instance3.file = file
            instance3.uuid = "2b05d9ab-2ak9-4080-ab4d-03661fb29733"
            instance3.json = {
                "muac": "13",
                "oedema": "0",
                "y_prog": "prog_otp",
                "_version": "2022090601",
                "ref_to_sc": "The child will be referred to SC!",
                "instanceID": "uuid:4901dff4-30af-49e2-afd1-42970bb8f03d",
                "child_color": "muac_green",
                "confirm_otp": "",
                "g_admi_type": "mam",
                "color_answer": "Green ðŸŸ¢",
                "color_output": "",
                "counsuelling_type": "therap_foods",
            }
            instance3.save()

        FormVersion.objects.create(version_id="2022090601", form_id=instance.form.id)

        entity_type, created = EntityType.objects.get_or_create(
            name="beneficiary", reference_form=self.form_1, account=self.yoda.iaso_profile.account
        )

        second_entity_type, created = EntityType.objects.get_or_create(
            name="children under 5", reference_form=self.form_1, account=self.yoda.iaso_profile.account
        )

        entity_with_data = Entity.objects.create(
            name="New Client",
            account=self.yoda.iaso_profile.account,
            entity_type=entity_type,
            attributes=instance,
        )

        entity_with_data2 = Entity.objects.create(
            name="New Client",
            account=self.yoda.iaso_profile.account,
            entity_type=entity_type,
            attributes=instance2,
        )

        entity_with_data3 = Entity.objects.create(
            name="New Client",
            account=self.yoda.iaso_profile.account,
            entity_type=second_entity_type,
            attributes=instance3,
        )

        instance.entity = entity_with_data
        instance.save()

        # Shouldn't appear in the list as the refered OU is not validated.
        instance2.entity = entity_with_data2
        instance2.save()

        instance3.entity = entity_with_data3
        instance3.save()

        entity_type.refresh_from_db()
        second_entity_type.refresh_from_db()

        response = self.client.get(f"/api/mobile/entitytypes/{entity_type.pk}/entities/?app_id={self.project.app_id}")

        self.assertEqual(response.json()["count"], 2)

        response_entity_instance = response.json()["results"][0]["instances"]

        self.assertEqual(response_entity_instance[0]["json"]["muac"], "13")
        self.assertEqual(response_entity_instance[0]["json"], instance.json)

        response = self.client.get(
            f"/api/mobile/entitytypes/{second_entity_type.pk}/entities/?app_id={self.project.app_id}"
        )

        self.assertEqual(response.json()["count"], 1)

    def test_get_entities_by_entity_type_respect_app_id(self):
        self.client.force_authenticate(self.yoda)

        entity_type, created = EntityType.objects.get_or_create(
            name="beneficiary", reference_form=self.form_1, account=self.yoda.iaso_profile.account
        )

        app_id = "APP_ID"

        project = Project.objects.create(name="Project 1", app_id=app_id, account=self.star_wars)

        instance_app_id = Instance.objects.create(
            org_unit=self.jedi_council_corruscant,
            form=self.form_1,
            period="202002",
            project=project,
            uuid="9335359a-9f80-422d-997a-68ae7e39d9g3",
        )
        with open("iaso/tests/fixtures/test_entity_data2.xml", "rb") as f:
            instance_app_id.file = File(f)
            instance_app_id.json = {
                "name": "Prince of Euphor",
                "father_name": "Professor Procyon",
                "age_type": 0,
                "birth_date": "1978-07-03",
                "gender": "male",
                "hc": "hc_C",
                "_version": "2022090602",
                "instanceID": "uuid:4901dff4-30af-49e2-afd1-42970bb8f03e",
            }
            instance_app_id.save()

        FormVersion.objects.create(version_id="2022090602", form_id=instance_app_id.form.id)

        self.form_1.instances.add(instance_app_id)
        self.form_1.save()
        self.form_1.projects.add(project)

        entity_with_data = Entity.objects.create(
            name="New Client",
            account=self.yoda.iaso_profile.account,
            entity_type=entity_type,
            attributes=instance_app_id,
        )

        instance_app_id.entity = entity_with_data
        instance_app_id.save()

        response = self.client.get(f"/api/mobile/entitytypes/{entity_type.pk}/entities/?app_id={app_id}")

        response_json = response.json()

        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["entity_type_id"], str(entity_type.id))

        response_entity_instance = response_json["results"][0]["instances"]

        self.assertEqual(response_entity_instance[0]["id"], instance_app_id.uuid)
        self.assertEqual(response_entity_instance[0]["json"], instance_app_id.json)

    def test_get_entities_by_entity_type_filtered_by_json_content(self):
        self.client.force_authenticate(self.yoda)

        FormVersion.objects.create(version_id="2022090601", form=self.form_1)
        entity_type = EntityType.objects.create(
            name="Heroes", reference_form=self.form_1, account=self.yoda.iaso_profile.account
        )

        instance = Instance.objects.create(period=202001, form=self.form_1, project=self.project)
        instance.org_unit = self.jedi_council_corruscant
        with open("iaso/tests/fixtures/test_entity_data.xml", "rb") as f:
            instance.file = File(f)
            instance.uuid = "2b05d9ab-2ak9-4080-ab4d-03661fb29730"
            instance.json = {
                "name": "Don Diego de la Vega",
                "father_name": "Don Alejandro de la Vega",
                "age_type": 0,
                "birth_date": "1919-08-09",
                "age__int__": 6,
                "gender": "male",
                "hc": "hc_C",
                "_version": "2022090601",
                "instanceID": "uuid:4901dff4-30af-49e2-afd1-42970bb8f03d",
            }
            instance.save()
        instance.entity = Entity.objects.create(
            name="Zorro",
            account=self.yoda.iaso_profile.account,
            entity_type=entity_type,
            attributes=instance,
        )
        instance.save()

        # this one shouldn't appear as it is linked to a unvalidated org unit.
        instance2 = Instance.objects.create(period=202001, form=self.form_1, project=self.project)
        instance2.org_unit = self.jedi_council_corruscant
        with open("iaso/tests/fixtures/test_entity_data2.xml", "rb") as f:
            instance2.file = File(f)
            instance2.uuid = "2b05d9ab-2ak9-4080-ab4d-03661fb29731"
            instance2.json = {
                "name": "robert of Euphor",
                "father_name": "Professor Procyon",
                "age_type": 0,
                "birth_date": "1978-07-03",
                "age__int__": 47,
                "gender": "male",
                "hc": "hc_C",
                "_version": "2022090601",
                "instanceID": "uuid:4901dff4-30af-49e2-afd1-42970bb8f03e",
            }
            instance2.save()
        instance2.entity = Entity.objects.create(
            name="Actarus",
            account=self.yoda.iaso_profile.account,
            entity_type=entity_type,
            attributes=instance2,
        )
        instance2.save()

        entity_type.refresh_from_db()

        json_content = json.dumps({"in": ["robert", {"var": "name"}]})
        response = self.client.get(
            f"/api/mobile/entitytypes/{entity_type.pk}/entities/",
            {"json_content": json_content, "app_id": self.project.app_id},
            format="json",
        )
        self.assertEqual(response.json()["count"], 1)

        response_entity_instance = response.json()["results"][0]["instances"]

        self.assertEqual(response_entity_instance[0]["id"], instance2.uuid)
        self.assertEqual(response_entity_instance[0]["json"], instance2.json)

        json_content = json.dumps({"==": [{"var": "age__int__"}, 6]})
        response = self.client.get(
            f"/api/mobile/entitytypes/{entity_type.pk}/entities/",
            {"json_content": json_content, "app_id": self.project.app_id},
            format="json",
        )
        self.assertEqual(response.json()["count"], 1)

        response_entity_instance = response.json()["results"][0]["instances"]

        self.assertEqual(response_entity_instance[0]["id"], instance.uuid)
        self.assertEqual(response_entity_instance[0]["json"], instance.json)

    def test_get_entities_by_entity_type_combines_org_unit_scope_and_limit_date_correctly(self):
        """Both the org-unit restriction and limit_date must still apply correctly on the
        non-search branch of get_entities_by_types now that they're both delegated to a single
        filter_for_mobile_entity(...) call, applied as two independent Exists(...) checks -- mirrors
        MobileEntityAPITestCase's equivalent test for the /api/mobile/entities/ list endpoint."""
        entity_type = EntityType.objects.create(
            name="scoped beneficiary", reference_form=self.form_1, account=self.star_wars
        )
        ou_other = m.OrgUnit.objects.create(name="Other council", validation_status=m.OrgUnit.VALIDATION_VALID)
        self.chewie.iaso_profile.org_units.add(self.jedi_council_corruscant)

        now = timezone.now()
        limit_date_str = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")
        recent_date = now - datetime.timedelta(days=2)
        old_date = now - datetime.timedelta(days=10)

        def make_entity(name, org_unit, updated_at):
            instance = self.create_form_instance(form=self.form_1, org_unit=org_unit, project=self.project)
            entity = Entity.objects.create(
                name=name, entity_type=entity_type, attributes=instance, account=self.star_wars
            )
            instance.entity = entity
            instance.save()
            Instance.objects.filter(pk=instance.pk).update(updated_at=updated_at)
            return entity

        # In scope (jedi_council_corruscant) and recent -> should be the only one returned.
        entity_in_scope_recent = make_entity("in_scope_recent", self.jedi_council_corruscant, recent_date)
        # In scope but stale -> excluded by limit_date.
        make_entity("in_scope_old", self.jedi_council_corruscant, old_date)
        # Recent but outside the user's org unit scope -> excluded by org unit restriction.
        make_entity("out_of_scope_recent", ou_other, recent_date)
        # Neither in scope nor recent -> excluded by both.
        make_entity("out_of_scope_old", ou_other, old_date)

        self.client.force_authenticate(self.chewie)
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(
                f"/api/mobile/entitytypes/{entity_type.pk}/entities/",
                {"app_id": self.project.app_id, "limit_date": limit_date_str},
            )
        response_json = response.json()

        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(entity_in_scope_recent.uuid))

        # No query should touch "iaso_form": get_form_version_id and get_possible_form_versions_dict
        # both read the FK column (obj.form_id / version.form_id) instead of the related Form object,
        # so `instances__form__form_versions` / `attributes__form__form_versions` in get_entities_by_types's
        # prefetch are dead weight -- mirrors MobileEntityAPITestCase's equivalent assertion for
        # /api/mobile/entities/. If this ever comes back, either a Form-object access crept back in, or
        # the prefetch was re-added needlessly -- in both cases that's the regression this catches.
        form_queries = [q["sql"] for q in ctx.captured_queries if 'FROM "iaso_form"' in q["sql"]]
        self.assertEqual(form_queries, [])

        # The remaining 9 queries: 1 Project lookup and 1 entity type ids lookup (filter_on_app_id), 3 org-unit-scope queries
        # (restriction EXISTS check, profile org units, descendants path), 2 merged entity count+data
        # queries -- select_related("attributes") folds the entity's attribute instance into these two
        # via JOIN instead of a separate prefetch round trip -- 1 instances prefetch, and 1 FormVersion
        # lookup for get_serializer_context's possible_form_versions dict. No dedicated org_unit prefetch
        # query either: MobileEntityAttributesSerializer.org_unit_id reads the FK column directly, so
        # `instances__org_unit` / `attributes__org_unit` were dead weight, same as the form ones above --
        # if select_related("attributes") ever gets dropped without a replacement, entity.attributes
        # falls back to one query per entity (a real N+1, not just a harmless extra prefetch), which this
        # exact-count assertion also catches (4 entities created above -> +4 queries).
        self.assertEqual(len(ctx.captured_queries), 9)

    def test_get_entities_by_entity_type_empty_list_deleted_instances(self):
        entity_type = EntityType.objects.create(
            name="ET", reference_form=self.form_1, account=self.star_wars, code="ET"
        )
        deleted_instance_1 = self.create_form_instance(
            project=self.project,
            org_unit=self.jedi_council_corruscant,
            form=self.form_1,
            uuid=uuid.uuid4(),
            deleted=True,
        )
        entity_with_deleted_instance_1 = m.Entity.objects.create(
            name="e1",
            entity_type=entity_type,
            attributes=deleted_instance_1,
            account=self.star_wars,
        )
        deleted_instance_1.entity = entity_with_deleted_instance_1
        deleted_instance_1.save()

        deleted_instance_2 = self.create_form_instance(
            project=self.project,
            org_unit=self.jedi_council_corruscant,
            form=self.form_1,
            uuid=uuid.uuid4(),
            deleted=True,
        )
        entity_with_deleted_instance_2 = m.Entity.objects.create(
            name="e2",
            entity_type=entity_type,
            attributes=deleted_instance_2,
            account=self.star_wars,
        )
        deleted_instance_2.entity = entity_with_deleted_instance_2
        deleted_instance_2.save()

        self.client.force_authenticate(self.yoda)

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(
                f"/api/mobile/entitytypes/{entity_type.pk}/entities/?app_id={self.project.app_id}"
            )
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(response_json["count"], 0)  # all entities have their reference instance deleted
        # `filter_for_mobile_entity` must not force early evaluation of an empty
        # queryset (e.g. via `if queryset:`), which would add an extra query. The 5 queries include
        # filter_on_app_id's entity type ids lookup.
        self.assertEqual(len(ctx.captured_queries), 5)

    def test_entity_types_are_account_restricted(self):
        self.client.force_authenticate(self.yoda)

        EntityType.objects.create(name="restricted", reference_form=self.form_1, account=self.the_gang)
        EntityType.objects.create(name="allowed", reference_form=self.form_1, account=self.yoda.iaso_profile.account)

        response = self.client.get(f"/api/mobile/entitytypes/?app_id={self.project.app_id}")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["name"], "allowed")
