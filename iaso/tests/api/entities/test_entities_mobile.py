import datetime
import json
import uuid

from dataclasses import dataclass
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework import status

from iaso import models as m
from iaso.api.mobile.entity import MobileEntityAttributesSerializer
from iaso.api.query_params import encode_cursor
from iaso.test import SwaggerTestCaseMixin
from iaso.tests.api.entities.common_base_with_setup import EntityAPITestCase


@dataclass(frozen=True)
class ExpectedPage:
    page: int
    entities: list
    has_next: bool


class MobileEntityAPITestCase(SwaggerTestCaseMixin, EntityAPITestCase):
    BASE_URL = "/api/mobile/entities/"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # the mobile serializer only returns instances of a form version it knows
        cls.form_1_version_1 = m.FormVersion.objects.create(form=cls.form_1, version_id="1")

    def test_list_entities_empty_does_not_issue_extra_query_for_queryset_truthiness(self):
        self.client.force_authenticate(self.yoda)

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 0)
        # `filter_for_mobile_entity` must not force early evaluation of an empty
        # queryset (e.g. via `if queryset:`), which would add an extra query.
        self.assertEqual(len(ctx.captured_queries), 7)

    def test_list_entities_page_two_of_empty_result_returns_404(self):
        """MobileEntitiesSetPagination.paginate_queryset special-cases an empty page 1 (total_count=0,
        no fallback count() query needed). Page >1 of a genuinely empty result is the one case that
        still falls back to a real count() query, to tell it apart from a page number past the end of
        a *non-empty* result -- both must still 404, matching DRF's default pagination behaviour."""
        self.client.force_authenticate(self.yoda)

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "page": 2})

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        # Same total as the page-1 empty case: one more query than that (the fallback count() to tell
        # "genuinely empty" apart from "page number past the end"), but one fewer because raising
        # NotFound short-circuits before get_serializer_context's FormVersion query ever runs.
        self.assertEqual(len(ctx.captured_queries), 7)

    def test_list_entities_non_integer_page_returns_400(self):
        """MobileEntitiesSetPagination.get_iaso_page_number must reject a non-integer `page` the same
        way DRF's default pagination does -- a clean 400, not an unhandled ValueError -> 500."""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "page": "abc"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_entities_bad_limit_date_returns_400(self):
        """An unparseable `limit_date` must raise a clean 400 (InvalidLimitDateError -> ParseError),
        not an unhandled exception -- covers the merged filter_for_user/filter_for_mobile_entity path."""
        self.client.force_authenticate(self.yoda)

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit_date": "not-a-date"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_entities_pagination_issues_a_single_entity_query_for_count_and_data(self):
        """Guards the count+data merge in MobileEntitiesSetPagination: a non-empty page must produce
        exactly one entity query -- `Window(Count("id"))` annotated onto the same LIMIT/OFFSET query --
        not the two separate queries (a `.count()`, then a data slice) DRF's default paginator would
        issue for the same request."""
        for i in range(3):
            instance = self.create_form_instance(
                project=self.project, org_unit=self.ou_country, form=self.form_1, uuid=uuid.uuid4()
            )
            entity = m.Entity.objects.create(
                name=f"entity_{i}", entity_type=self.entity_type, attributes=instance, account=self.account
            )
            instance.entity = entity
            instance.save()

        self.client.force_authenticate(self.yoda)
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 3)

        entity_queries = [q["sql"] for q in ctx.captured_queries if 'FROM "iaso_entity"' in q["sql"]]
        self.assertEqual(
            len(entity_queries),
            1,
            f"expected a single count+data entity query, got {len(entity_queries)}: {entity_queries}",
        )
        self.assertIn("OVER (", entity_queries[0])

        # No query should touch "iaso_form": get_form_version_id and get_possible_form_versions_dict
        # both read the FK column (obj.form_id / version.form_id) instead of the related Form object,
        # so the `instances__form` prefetch that used to pull it in was removed as dead weight. If this
        # ever comes back, either a Form-object access crept back in, or the prefetch was re-added
        # needlessly -- in both cases that's the regression this assertion exists to catch.
        form_queries = [q["sql"] for q in ctx.captured_queries if 'FROM "iaso_form"' in q["sql"]]
        self.assertEqual(form_queries, [])

        # The remaining 8 queries, in order: 2 permission checks (user + group permissions), 2 Project
        # lookups (filter_on_app_id, then filter_for_mobile_entity), 1 org-unit-restriction EXISTS check,
        # 1 merged entity count+data query (asserted above), 1 instances prefetch, and 1 FormVersion
        # lookup for get_serializer_context's possible_form_versions dict.
        self.assertEqual(len(ctx.captured_queries), 8)

    def create_entities(self, count: int) -> list:
        entities = []
        for i in range(count):
            instance = self.create_form_instance(
                project=self.project, org_unit=self.ou_country, form=self.form_1, uuid=uuid.uuid4()
            )
            entity = m.Entity.objects.create(
                name=f"entity_{i}", entity_type=self.entity_type, attributes=instance, account=self.account
            )
            instance.entity = entity
            instance.save()
            entities.append(entity)
        return entities

    def get_entities_page(self, **params):
        self.client.force_authenticate(self.yoda)
        return self.client.get(self.BASE_URL, {"app_id": self.project.app_id, **params})

    def assert_page(self, response_json, entities, count, pages, page, limit, has_next, has_previous):
        self.assertEqual(
            {
                "uuids": [result["id"] for result in response_json["results"]],
                "count": response_json["count"],
                "pages": response_json["pages"],
                "page": response_json["page"],
                "limit": response_json["limit"],
                "has_next": response_json["has_next"],
                "has_previous": response_json["has_previous"],
            },
            {
                "uuids": [str(entity.uuid) for entity in entities],
                "count": count,
                "pages": pages,
                "page": page,
                "limit": limit,
                "has_next": has_next,
                "has_previous": has_previous,
            },
        )

    def test_list_entities_offset_page_is_counted(self):
        entities = self.create_entities(3)

        response = self.get_entities_page(limit=2, page=1)

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assert_page(
            response_json, entities[:2], count=3, pages=2, page=1, limit=2, has_next=True, has_previous=False
        )
        self.assertResponseCompliantToSwagger(response_json, "PaginatedMobileEntityList")

    def test_list_entities_offset_pages_after_the_first_are_counted(self):
        """Apps without cursor support page by `page` only: every page keeps its rows and its count."""
        entities = self.create_entities(6)

        expected_pages = (
            ExpectedPage(page=2, entities=entities[2:4], has_next=True),
            ExpectedPage(page=3, entities=entities[4:], has_next=False),
        )
        for expected in expected_pages:
            with self.subTest(page=expected.page):
                response = self.get_entities_page(limit=2, page=expected.page)
                response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
                self.assert_page(
                    response_json,
                    expected.entities,
                    count=6,
                    pages=3,
                    page=expected.page,
                    limit=2,
                    has_next=expected.has_next,
                    has_previous=True,
                )

    def test_list_entities_next_cursor_is_the_last_row_id_until_the_last_page(self):
        entities = self.create_entities(3)

        for page, expected_cursor in ((1, encode_cursor("entities", entities[1].pk)), (2, None)):
            with self.subTest(page=page):
                response_json = self.assertJSONResponse(self.get_entities_page(limit=2, page=page), status.HTTP_200_OK)
                self.assertEqual(response_json["next_cursor"], expected_cursor)
                self.assertResponseCompliantToSwagger(response_json, "PaginatedMobileEntityList")

    def test_list_entities_with_cursor_returns_the_rows_after_it_ignoring_page(self):
        """Clients keep sending `page` with `cursor` (for servers without cursor support): the cursor wins."""
        entities = self.create_entities(4)

        for page in (2, 5):
            with self.subTest(page=page):
                response = self.get_entities_page(limit=2, page=page, cursor=encode_cursor("entities", entities[0].pk))

                response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
                self.assert_page(
                    response_json,
                    entities[1:3],
                    count=None,
                    pages=None,
                    page=page,
                    limit=2,
                    has_next=True,
                    has_previous=True,
                )
                self.assertEqual(response_json["next_cursor"], encode_cursor("entities", entities[2].pk))
                self.assertResponseCompliantToSwagger(response_json, "PaginatedMobileEntityList")

    def test_list_entities_with_cursor_on_the_last_page(self):
        entities = self.create_entities(3)

        response = self.get_entities_page(limit=2, page=2, cursor=encode_cursor("entities", entities[0].pk))

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assert_page(
            response_json, entities[1:], count=None, pages=None, page=2, limit=2, has_next=False, has_previous=True
        )
        self.assertIsNone(response_json["next_cursor"])

    def test_list_entities_with_cursor_past_the_end_returns_an_empty_page(self):
        entities = self.create_entities(2)

        response = self.get_entities_page(limit=2, page=2, cursor=encode_cursor("entities", entities[1].pk))

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assert_page(response_json, [], count=None, pages=None, page=2, limit=2, has_next=False, has_previous=True)
        self.assertIsNone(response_json["next_cursor"])

    def test_list_entities_empty_cursor_pages_by_page_number(self):
        entities = self.create_entities(4)

        response = self.get_entities_page(limit=2, page=2, cursor="")

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assert_page(
            response_json, entities[2:], count=4, pages=2, page=2, limit=2, has_next=False, has_previous=True
        )

    def test_list_entities_invalid_cursor_returns_400(self):
        """The decoding cases are covered by iaso.tests.api.test_query_params, this checks the endpoint uses it."""
        self.create_entities(2)

        response = self.get_entities_page(cursor="12")

        response_json = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_json, {"cursor": "Invalid cursor '12'."})

    def test_list_entities_cursor_with_order_returns_400(self):
        entities = self.create_entities(2)

        response = self.get_entities_page(cursor=encode_cursor("entities", entities[0].pk), order="-created_at")

        response_json = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cursor", response_json)

    def test_list_entities_no_next_cursor_with_order(self):
        """The cursor is an id: under another ordering a client following it would skip rows."""
        self.create_entities(3)

        response = self.get_entities_page(limit=2, order="-created_at")

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertTrue(response_json["has_next"])
        self.assertIsNone(response_json["next_cursor"])

    def test_list_entities_cursor_walk_matches_offset_walk_with_scope_and_limit_date(self):
        """The cursor bound is pushed into the org-unit and limit_date Exists(...) subqueries: walking
        page by page with `cursor` must return exactly the entities (and order) of the offset walk."""
        ou_other = m.OrgUnit.objects.create(name="France", validation_status=m.OrgUnit.VALIDATION_VALID)
        self.yoda.iaso_profile.org_units.add(self.ou_country)
        now = timezone.now()
        limit_date = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")

        for i, (org_unit, days_ago) in enumerate(
            [(self.ou_country, 1), (ou_other, 1), (self.ou_country, 10), (self.ou_country, 2), (self.ou_country, 3)]
        ):
            instance = self.create_form_instance(
                project=self.project, org_unit=org_unit, form=self.form_1, uuid=uuid.uuid4()
            )
            entity = m.Entity.objects.create(
                name=f"entity_{i}", entity_type=self.entity_type, attributes=instance, account=self.account
            )
            instance.entity = entity
            instance.save()
            m.Instance.objects.filter(pk=instance.pk).update(updated_at=now - datetime.timedelta(days=days_ago))

        offset_walk = self.assertJSONResponse(self.get_entities_page(limit_date=limit_date), status.HTTP_200_OK)
        self.assertEqual(offset_walk["count"], 3, "fixture: 3 entities in scope and recent")

        cursor_walk, cursor = [], None
        for page in range(1, 5):
            params = {"limit_date": limit_date, "limit": 1, "page": page, **({"cursor": cursor} if cursor else {})}
            response_json = self.assertJSONResponse(self.get_entities_page(**params), status.HTTP_200_OK)
            cursor_walk += [result["id"] for result in response_json["results"]]
            cursor = response_json["next_cursor"]
            if not response_json["has_next"]:
                break

        self.assertEqual(cursor_walk, [result["id"] for result in offset_walk["results"]])

    def test_list_entities_with_cursor_keeps_scope_and_recency_on_different_instances(self):
        """The cursor bound must not merge the org-unit scope and limit_date Exists(...) back into one (see
        test_list_entities_includes_entity_when_scope_and_recency_are_on_different_instances): the only recent
        activity of the entity is a submission to another project's form, outside the user's scope."""
        self.yoda.iaso_profile.org_units.add(self.ou_country)
        ou_france = m.OrgUnit.objects.create(name="France", validation_status=m.OrgUnit.VALIDATION_VALID)
        project_france = m.Project.objects.create(name="France project", app_id="france", account=self.account)
        form_france = m.Form.objects.create(name="France form")
        form_france.projects.add(project_france)
        now = timezone.now()
        limit_date = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")

        instance_in_scope_old = self.create_form_instance(
            form=self.form_1, org_unit=self.ou_country, project=self.project, uuid=uuid.uuid4()
        )
        instance_other_project_recent = self.create_form_instance(
            form=form_france, org_unit=ou_france, project=project_france, uuid=uuid.uuid4()
        )
        entity = m.Entity.objects.create(
            name="split_entity", entity_type=self.entity_type, attributes=instance_in_scope_old, account=self.account
        )
        m.Instance.objects.filter(pk=instance_in_scope_old.pk).update(
            entity=entity, updated_at=now - datetime.timedelta(days=10)
        )
        m.Instance.objects.filter(pk=instance_other_project_recent.pk).update(
            entity=entity, updated_at=now - datetime.timedelta(days=2)
        )

        for params in ({}, {"cursor": encode_cursor("entities", entity.pk - 1)}):
            with self.subTest(params=params):
                response = self.get_entities_page(limit_date=limit_date, page=1, **params)

                response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
                self.assertEqual([result["id"] for result in response_json["results"]], [str(entity.uuid)])

    def test_list_entities_with_cursor_bounds_the_instance_subqueries_without_offset_nor_count(self):
        entities = self.create_entities(2)
        self.yoda.iaso_profile.org_units.add(self.ou_country)

        with CaptureQueriesContext(connection) as ctx:
            response = self.get_entities_page(cursor=encode_cursor("entities", entities[0].pk), limit_date="2020-01-01")

        self.assertJSONResponse(response, status.HTTP_200_OK)
        entity_queries = [q["sql"] for q in ctx.captured_queries if 'FROM "iaso_entity"' in q["sql"]]
        self.assertEqual(len(entity_queries), 1, entity_queries)
        sql = entity_queries[0]
        self.assertNotIn("OFFSET", sql)
        self.assertNotIn("OVER (", sql, "a cursor page must not compute the Window count")
        bound = f'"entity_id" > {entities[0].pk}'
        self.assertEqual(sql.count(bound), 2, f"cursor bound missing from the scope / limit_date Exists: {sql}")

    def test_list_entities_with_filtered_out_entities_with_soft_deleted_instances(self):
        uuid_valid_instance = uuid.uuid4()
        valid_instance = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            uuid=uuid_valid_instance,
        )
        entity_with_valid_instance = m.Entity.objects.create(
            name="valid",
            entity_type=self.entity_type,
            attributes=valid_instance,
            account=self.account,
        )
        valid_instance.entity = entity_with_valid_instance
        valid_instance.save()

        uuid_deleted_instance = uuid.uuid4()
        deleted_instance = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            deleted=True,
            uuid=uuid_deleted_instance,
        )
        entity_with_deleted_instance = m.Entity.objects.create(
            name="deleted",
            entity_type=self.entity_type,
            attributes=deleted_instance,
            account=self.account,
        )
        deleted_instance.entity = entity_with_deleted_instance
        deleted_instance.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(response_json["count"], 1)  # Only the entity with the valid instance should be returned

        entity = response_json["results"][0]
        self.assertEqual(entity["defining_instance_id"], str(uuid_valid_instance))

    def test_list_entities_no_duplicates_in_response(self):
        """Test that the same entity is not present twice in the API response"""
        # Create entity with single instance
        uuid_instance = uuid.uuid4()
        instance = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            uuid=uuid_instance,
        )
        entity = m.Entity.objects.create(
            name="test_entity",
            entity_type=self.entity_type,
            attributes=instance,
            account=self.account,
        )
        instance.entity = entity
        instance.save()

        # Create a second instance for the same entity
        uuid_instance_2 = uuid.uuid4()
        instance_2 = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            uuid=uuid_instance_2,
        )
        instance_2.entity = entity
        instance_2.save()
        self.yoda.iaso_profile.org_units.add(self.ou_country)
        self.client.force_authenticate(self.yoda)
        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        # Verify only one entity is returned despite having multiple instances
        self.assertEqual(response_json["count"], 1)

        # Extract all entity IDs from response
        entity_ids = [entity["id"] for entity in response_json["results"]]

        # Verify no duplicate entity IDs
        self.assertEqual(len(entity_ids), len(set(entity_ids)), "Found duplicate entities in response")

    def test_list_entities_no_duplicates_when_org_unit_in_multiple_groups(self):
        """Unlike `/api/entities/`, the mobile endpoint has no `groups` query param -- `MobileEntityViewSet`
        sets no `filterset_class`/`filterset_fields`, so DjangoFilterBackend silently ignores one if passed.
        But an org unit belonging to several groups is a real `Group.org_units` m2m regardless of whether
        anything filters on it, and `get_queryset` builds this response with a plain `select_related` (a
        JOIN) rather than the `Exists(...)` pattern `EntityFilterSet.filter_groups` relies on -- so this
        guards that group membership alone can't join-multiply the Entity row in a mobile sync response."""
        group_1 = m.Group.objects.create(name="Group 1", source_version=self.sw_version)
        group_2 = m.Group.objects.create(name="Group 2", source_version=self.sw_version)
        group_1.org_units.add(self.ou_country)
        group_2.org_units.add(self.ou_country)

        instance = self.create_form_instance(
            project=self.project, org_unit=self.ou_country, form=self.form_1, uuid=uuid.uuid4()
        )
        entity = m.Entity.objects.create(
            name="entity_in_two_groups", entity_type=self.entity_type, attributes=instance, account=self.account
        )
        instance.entity = entity
        instance.save()

        self.yoda.iaso_profile.org_units.add(self.ou_country)
        self.client.force_authenticate(self.yoda)

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        entity_ids = [e["id"] for e in response_json["results"]]
        self.assertEqual(entity_ids, [str(entity.uuid)], f"expected a single entity, got {entity_ids}")
        self.assertEqual(response_json["count"], 1)

    def create_instance_for_serialization(self, entity, json, created_at, **kwargs):
        return self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            uuid=uuid.uuid4(),
            json=json,
            entity=entity,
            source_created_at=created_at,
            source_updated_at=created_at + datetime.timedelta(hours=1),
            **kwargs,
        )

    def expected_instance(self, instance, form_version):
        return {
            "id": str(instance.uuid),
            "form_id": self.form_1.id,
            "form_version_id": form_version.id,
            "created_at": instance.source_created_at.timestamp(),
            "updated_at": instance.source_updated_at.timestamp(),
            "org_unit_id": str(self.ou_country.id),
            "json": instance.json,
        }

    def test_list_entities_builds_the_instance_serializer_once_per_response(self):
        """Building a serializer (its fields) costs far more than serializing an instance: it must not be built
        again for every entity of the page."""
        created_at = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        for name in ("Belgium", "France", "Luxembourg"):
            registration = self.create_instance_for_serialization(None, {"_version": "1"}, created_at)
            entity = m.Entity.objects.create(
                name=name, entity_type=self.entity_type, attributes=registration, account=self.account
            )
            registration.entity = entity
            registration.save()
        self.client.force_authenticate(self.yoda)

        with mock.patch.object(
            MobileEntityAttributesSerializer,
            "__init__",
            autospec=True,
            side_effect=MobileEntityAttributesSerializer.__init__,
        ) as serializer_init:
            response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([len(result["instances"]) for result in response_json["results"]], [1, 1, 1])
        self.assertEqual(serializer_init.call_count, 1, "expected a single instance serializer for the whole page")

    def test_list_entities_serializes_only_instances_of_a_known_form_version(self):
        """Pins the whole entity payload on the 3 endpoints sharing MobileEntitySerializer (list, detail, by entity
        type). Deleted instances, instances without json and instances of a form version unknown to the account are
        left out of `instances`; `form_version_id` matches each instance's version."""
        self.maxDiff = None
        version_1 = self.form_1_version_1
        version_2 = m.FormVersion.objects.create(form=self.form_1, version_id="2")
        created_at = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)

        registration_belgium = self.create_instance_for_serialization(None, {"_version": "1"}, created_at)
        belgium = m.Entity.objects.create(
            name="Belgium", entity_type=self.entity_type, attributes=registration_belgium, account=self.account
        )
        registration_belgium.entity = belgium
        registration_belgium.save()
        followup_belgium = self.create_instance_for_serialization(
            belgium, {"_version": "2", "weight": 12}, created_at + datetime.timedelta(days=1)
        )
        self.create_instance_for_serialization(belgium, {"_version": "2"}, created_at, deleted=True)
        self.create_instance_for_serialization(belgium, None, created_at)
        self.create_instance_for_serialization(belgium, {"_version": "unknown"}, created_at)

        registration_france = self.create_instance_for_serialization(None, {"_version": "2"}, created_at)
        france = m.Entity.objects.create(
            name="France", entity_type=self.entity_type, attributes=registration_france, account=self.account
        )
        registration_france.entity = france
        registration_france.save()

        expected_belgium = self.expected_entity(
            belgium,
            [
                self.expected_instance(registration_belgium, version_1),
                self.expected_instance(followup_belgium, version_2),
            ],
        )
        expected_france = self.expected_entity(france, [self.expected_instance(registration_france, version_2)])
        self.client.force_authenticate(self.yoda)

        for url in (self.BASE_URL, f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/"):
            with self.subTest(url=url):
                response = self.client.get(url, {"app_id": self.project.app_id})

                response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
                self.assertEqual(
                    sorted(
                        (self.normalized_entity(result) for result in response_json["results"]),
                        key=lambda entity: entity["id"],
                    ),
                    sorted([expected_belgium, expected_france], key=lambda entity: entity["id"]),
                )

        response = self.client.get(f"{self.BASE_URL}{belgium.uuid}/", {"app_id": self.project.app_id})

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.normalized_entity(response_json), expected_belgium)

    def expected_entity(self, entity, expected_instances):
        entity.refresh_from_db()
        return {
            "id": str(entity.uuid),
            "created_at": entity.created_at.timestamp(),
            "updated_at": entity.updated_at.timestamp(),
            "defining_instance_id": str(entity.attributes.uuid),
            "entity_type_id": str(entity.entity_type_id),
            "instances": sorted(expected_instances, key=lambda instance: instance["id"]),
        }

    @staticmethod
    def normalized_entity(entity_json):
        """The order of an entity's instances isn't part of the contract."""
        return {**entity_json, "instances": sorted(entity_json["instances"], key=lambda instance: instance["id"])}

    def test_list_entities_filter_by_limit_date_ignores_soft_deleted_instances(self):
        self.client.force_authenticate(self.yoda)

        now = timezone.now()
        older_date = now - datetime.timedelta(days=10)
        newer_date = now - datetime.timedelta(days=2)
        limit_date_str = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")

        inst_older_1 = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            json={"_version": "1"},
        )
        entity_1 = m.Entity.objects.create(
            name="entity_1",
            entity_type=self.entity_type,
            attributes=inst_older_1,
            account=self.account,
        )
        inst_older_1.entity = entity_1
        inst_older_1.save()
        m.Instance.objects.filter(pk=inst_older_1.pk).update(updated_at=older_date)

        inst_newer_deleted = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            json={"_version": "1"},
            deleted=True,
            entity=entity_1,
        )
        m.Instance.objects.filter(pk=inst_newer_deleted.pk).update(updated_at=newer_date)

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit_date": limit_date_str})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 0)

        inst_newer_deleted.deleted = False
        inst_newer_deleted.save()

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit_date": limit_date_str})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 1)

    def test_entity_deleted_then_restored_from_web_is_synced(self):
        """Check that restored entities are brought back in an incremental sync (`limit_date`)"""
        now = timezone.now()
        old_date = now - datetime.timedelta(days=10)
        limit_date_str = (now - datetime.timedelta(days=1)).strftime("%Y-%m-%d")

        instance = self.create_form_instance(
            project=self.project, org_unit=self.ou_country, form=self.form_1, json={"_version": "1"}
        )
        entity = m.Entity.objects.create(
            name="entity", entity_type=self.entity_type, attributes=instance, account=self.account
        )
        instance.entity = entity
        instance.save()
        m.Instance.objects.filter(pk=instance.pk).update(updated_at=old_date)

        def synced_uuids(**params):
            self.client.force_authenticate(self.yoda)
            response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, **params})
            return [e["id"] for e in self.assertJSONResponse(response, status.HTTP_200_OK)["results"]]

        def deleted_uuids():
            self.client.force_authenticate(self.yoda)
            response = self.client.get("/api/mobile/entities/deleted/", {"app_id": self.project.app_id})
            return [e["uuid"] for e in self.assertJSONResponse(response, status.HTTP_200_OK)["results"]]

        self.assertEqual(synced_uuids(limit_date=limit_date_str), [])
        self.assertEqual(synced_uuids(), [str(entity.uuid)])

        self.client.force_authenticate(self.entity_writer)
        self.assertJSONResponse(self.client.delete(f"/api/entities/{entity.id}/"), status.HTTP_200_OK)
        # Deleting an entity from the web removes it from the mobile sync and lists it as deleted.
        self.assertEqual(synced_uuids(), [])
        self.assertEqual(deleted_uuids(), [str(entity.uuid)])

        self.client.force_authenticate(self.entity_writer)
        response = self.client.post(f"/api/entities/{entity.id}/restore/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        # When restored they show up as their submissions have been updated.
        self.assertEqual(synced_uuids(limit_date=limit_date_str), [str(entity.uuid)])
        self.assertEqual(deleted_uuids(), [])

    def test_get_entities_by_type_ignores_soft_deleted_instances(self):
        self.client.force_authenticate(self.yoda)

        now = timezone.now()
        older_date = now - datetime.timedelta(days=10)
        newer_date = now - datetime.timedelta(days=2)
        limit_date_str = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")

        inst_older = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            json={"_version": "1"},
        )
        entity = m.Entity.objects.create(
            name="type_entity",
            entity_type=self.entity_type,
            attributes=inst_older,
            account=self.account,
        )
        inst_older.entity = entity
        inst_older.save()
        m.Instance.objects.filter(pk=inst_older.pk).update(updated_at=older_date)

        inst_newer_deleted = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            json={"_version": "1"},
            deleted=True,
            entity=entity,
        )
        m.Instance.objects.filter(pk=inst_newer_deleted.pk).update(updated_at=newer_date)

        url = f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/"
        response = self.client.get(url, {"app_id": self.project.app_id, "limit_date": limit_date_str})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 0)

        inst_newer_deleted.deleted = False
        inst_newer_deleted.save()

        response = self.client.get(url, {"app_id": self.project.app_id, "limit_date": limit_date_str})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 1)

    def test_get_entities_by_type_filtered_by_json_content(self):
        self.client.force_authenticate(self.yoda)

        inst_a = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            json={"_version": "1", "name": "Robert", "age__int__": 25},
        )
        entity_a = m.Entity.objects.create(
            name="entity_a",
            entity_type=self.entity_type,
            attributes=inst_a,
            account=self.account,
        )
        inst_a.entity = entity_a
        inst_a.save()

        inst_b = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            json={"_version": "1", "name": "Luke", "age__int__": 19},
        )
        entity_b = m.Entity.objects.create(
            name="entity_b",
            entity_type=self.entity_type,
            attributes=inst_b,
            account=self.account,
        )
        inst_b.entity = entity_b
        inst_b.save()

        url = f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/"

        json_content_filter_1 = json.dumps({"==": [{"var": "age__int__"}, 25]})
        response = self.client.get(url, {"app_id": self.project.app_id, "json_content": json_content_filter_1})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(entity_a.uuid))

        json_content_filter_2 = json.dumps({"==": [{"var": "name"}, "Luke"]})
        response = self.client.get(url, {"app_id": self.project.app_id, "json_content": json_content_filter_2})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(entity_b.uuid))

        inst_a.deleted = True
        inst_a.save()

        response = self.client.get(url, {"app_id": self.project.app_id, "json_content": json_content_filter_1})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 0)

    def create_person(self, name):
        registration = self.create_form_instance(
            project=self.project, org_unit=self.ou_country, form=self.form_1, json={"_version": "1", "name": name}
        )
        entity = m.Entity.objects.create(
            name=name, entity_type=self.entity_type, attributes=registration, account=self.account
        )
        registration.entity = entity
        registration.save()
        return entity

    def get_entities_of_type(self, **params):
        response = self.client.get(
            f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/", {"app_id": self.project.app_id, **params}
        )
        return self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_search_entities_by_type_ignores_another_account(self):
        """Online search through another account's project that doesn't need authentication: nothing found.

        The project, its form and its entity type all belong to `self.account`, not to the caller's account.
        """
        bertrand, bernadette = self.create_person("Bertrand"), self.create_person("Bernadette")
        self.assertFalse(self.project.needs_authentication)
        self.assertEqual(self.entity_type.account, self.account)
        self.assertEqual({project.account for project in self.form_1.projects.all()}, {self.account})
        self.assertNotEqual(self.yop_solo.iaso_profile.account, self.account)
        json_content = json.dumps({"in": ["Ber", {"var": "name"}]})
        self.client.force_authenticate(self.yoda)
        own_account_results = self.get_entities_of_type(json_content=json_content)["results"]
        own_account_ids = [result["id"] for result in own_account_results]
        self.assertCountEqual(
            own_account_ids,
            [str(bertrand.uuid), str(bernadette.uuid)],
            "the search matches both entities for a user of their account",
        )
        self.client.force_authenticate(self.yop_solo)

        response_json = self.get_entities_of_type(json_content=json_content)

        self.assertEqual(response_json["count"], 0)
        self.assertEqual(response_json["results"], [], "the search only returns entities of the user's account")

    def test_entities_by_type_ignores_another_account(self):
        """Same call without json_content (the sync path): filtered on the caller's account."""
        self.create_person("Bertrand")
        self.create_person("Bernadette")
        self.client.force_authenticate(self.yop_solo)

        response_json = self.get_entities_of_type()

        self.assertEqual(response_json["count"], 0)
        self.assertEqual(response_json["results"], [])

    def test_list_entities_no_duplicates_when_reference_form_shared_across_projects(self):
        """A reference form linked to several projects must not duplicate entities in the response
        (guards the join -> `entity_type__in=EntityType.objects.filter(...)` subquery rewrite in
        filter_for_app_id: a JOIN through the projects m2m could in principle multiply rows if a form
        matched more than once, an IN-subquery can't, no matter how many projects share the form)."""
        other_project = m.Project.objects.create(name="Other project", app_id="other_project", account=self.account)
        self.form_1.projects.add(other_project)

        instance = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            uuid=uuid.uuid4(),
        )
        entity = m.Entity.objects.create(
            name="shared_form_entity",
            entity_type=self.entity_type,
            attributes=instance,
            account=self.account,
        )
        instance.entity = entity
        instance.save()

        self.client.force_authenticate(self.yoda)
        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(entity.uuid))

    def test_list_entities_combines_org_unit_scope_and_limit_date_correctly(self):
        """Both the org-unit restriction (filter_for_user) and limit_date (filter_for_mobile_entity)
        must apply correctly together, via their two independent Exists(...) checks against
        iaso_instance (see EntityQuerySet._filter_entities_with_instances), for entities that
        satisfy only one of the two conditions, only the other, both, or neither."""
        ou_other = m.OrgUnit.objects.create(name="Other country", validation_status=m.OrgUnit.VALIDATION_VALID)
        self.yoda.iaso_profile.org_units.add(self.ou_country)

        now = timezone.now()
        limit_date_str = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")
        recent_date = now - datetime.timedelta(days=2)
        old_date = now - datetime.timedelta(days=10)

        def make_entity(name, org_unit, updated_at):
            instance = self.create_form_instance(
                project=self.project, org_unit=org_unit, form=self.form_1, uuid=uuid.uuid4()
            )
            entity = m.Entity.objects.create(
                name=name, entity_type=self.entity_type, attributes=instance, account=self.account
            )
            instance.entity = entity
            instance.save()
            m.Instance.objects.filter(pk=instance.pk).update(updated_at=updated_at)
            return entity

        # In scope (ou_country) and recent -> should be the only one returned.
        entity_in_scope_recent = make_entity("in_scope_recent", self.ou_country, recent_date)
        # In scope but stale -> excluded by limit_date.
        make_entity("in_scope_old", self.ou_country, old_date)
        # Recent but outside the user's org unit scope -> excluded by org unit restriction.
        make_entity("out_of_scope_recent", ou_other, recent_date)
        # Neither in scope nor recent -> excluded by both.
        make_entity("out_of_scope_old", ou_other, old_date)

        self.client.force_authenticate(self.yoda)
        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit_date": limit_date_str})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(entity_in_scope_recent.uuid))

    def test_list_entities_includes_entity_when_scope_and_recency_are_on_different_instances(self):
        """Regression test for a real bug found while reviewing the merged-Exists optimization
        (reproduced live against a prod data copy: entity 82070255-ee36-4d29-87ae-b7688f7e2d0f,
        account 37, before this fix): folding the org-unit-scope and limit_date checks into a
        single correlated Exists(...) requires ONE instance to satisfy both simultaneously, instead
        of each condition being independently satisfiable by a *different* instance of the same
        entity. EntityQuerySet._filter_entities_with_instances now applies them as two independent
        Exists(...) checks specifically to keep this case correct.

        Unlike test_list_entities_combines_org_unit_scope_and_limit_date_correctly above (where each
        entity has a single instance carrying both conditions at once), this entity has TWO
        instances: one OLD instance inside scope, and one RECENT instance outside scope. Neither
        instance alone satisfies both conditions, but the entity should still sync: it does have
        activity in scope, and it does have recent activity, just not on the same submission.
        """
        self.yoda.iaso_profile.org_units.add(self.ou_country)
        ou_other = m.OrgUnit.objects.create(name="Other country", validation_status=m.OrgUnit.VALIDATION_VALID)

        now = timezone.now()
        limit_date_str = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")
        old_date = now - datetime.timedelta(days=10)
        recent_date = now - datetime.timedelta(days=2)

        instance_in_scope_old = self.create_form_instance(
            form=self.form_1, org_unit=self.ou_country, project=self.project, uuid=uuid.uuid4()
        )
        instance_out_of_scope_recent = self.create_form_instance(
            form=self.form_1, org_unit=ou_other, project=self.project, uuid=uuid.uuid4()
        )

        entity = m.Entity.objects.create(
            name="split_entity", entity_type=self.entity_type, attributes=instance_in_scope_old, account=self.account
        )
        instance_in_scope_old.entity = entity
        instance_in_scope_old.save()
        instance_out_of_scope_recent.entity = entity
        instance_out_of_scope_recent.save()

        m.Instance.objects.filter(pk=instance_in_scope_old.pk).update(updated_at=old_date)
        m.Instance.objects.filter(pk=instance_out_of_scope_recent.pk).update(updated_at=recent_date)

        self.client.force_authenticate(self.yoda)
        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit_date": limit_date_str})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(entity.uuid))

    def test_list_entities_full_sync_without_limit_date_includes_stale_entities(self):
        """A full sync (limit_date omitted entirely, as the mobile app does on first install --
        see FetchEntities.kt) must return entities regardless of activity date, including ones an
        incremental sync (limit_date set) would exclude. Exercises the org-unit-scope Exists(...)
        on its own (limit_date=None, so no recency Exists(...) is added at all), distinct from
        test_list_entities_combines_org_unit_scope_and_limit_date_correctly above, which only
        covers the case where both conditions are present together."""
        self.yoda.iaso_profile.org_units.add(self.ou_country)

        now = timezone.now()
        old_date = now - datetime.timedelta(days=10)
        excluding_limit_date_str = (now - datetime.timedelta(days=5)).strftime("%Y-%m-%d")
        including_limit_date_str = (now - datetime.timedelta(days=15)).strftime("%Y-%m-%d")

        instance = self.create_form_instance(
            project=self.project, org_unit=self.ou_country, form=self.form_1, uuid=uuid.uuid4()
        )
        stale_entity = m.Entity.objects.create(
            name="stale", entity_type=self.entity_type, attributes=instance, account=self.account
        )
        instance.entity = stale_entity
        instance.save()
        m.Instance.objects.filter(pk=instance.pk).update(updated_at=old_date)

        self.client.force_authenticate(self.yoda)

        # Full sync: no limit_date param at all -> the stale entity is still returned.
        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(stale_entity.uuid))

        # Same entity, incremental sync with a cutoff *after* its update: excluded.
        response = self.client.get(
            self.BASE_URL, {"app_id": self.project.app_id, "limit_date": excluding_limit_date_str}
        )
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 0)

        # Same entity, incremental sync with a cutoff *before* its update: still included. Without
        # this, the previous assertion alone couldn't tell "correctly filters by date" apart from
        # "always excludes everything once limit_date is present at all".
        response = self.client.get(
            self.BASE_URL, {"app_id": self.project.app_id, "limit_date": including_limit_date_str}
        )
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["results"][0]["id"], str(stale_entity.uuid))

    def test_list_entities_prefetches_instances_in_a_deterministic_order(self):
        """The `instances` array nested in each entity (MobileEntitySerializer.get_instances) is
        populated from a single Prefetch("instances", ...) query in
        EntityQuerySet._filter_for_mobile_entity, not lazily per-entity -- and `Instance` has no
        `Meta.ordering`. Without an explicit ORDER BY on that Prefetch's queryset, Postgres is free to
        return the same set of instances in a different row order on each execution: same records,
        but a different `instances` order in the response body every sync (observed live: identical
        requests a few seconds apart returning byte-different bodies with the same record count).

        A handful of freshly-inserted rows in a test database can't be relied on to actually come back
        scrambled without an ORDER BY (Postgres commonly happens to return them in insertion order),
        so asserting on response order would be flaky in both directions. This instead asserts on the
        generated SQL directly: the prefetch query for `instances` must include an explicit
        `ORDER BY ... id`.
        """
        instance = self.create_form_instance(
            project=self.project, org_unit=self.ou_country, form=self.form_1, uuid=uuid.uuid4()
        )
        entity = m.Entity.objects.create(
            name="entity_with_instance", entity_type=self.entity_type, attributes=instance, account=self.account
        )
        instance.entity = entity
        instance.save()

        self.client.force_authenticate(self.yoda)
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id})

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 1)

        instance_prefetch_queries = [q["sql"] for q in ctx.captured_queries if 'FROM "iaso_instance"' in q["sql"]]
        self.assertEqual(
            len(instance_prefetch_queries),
            1,
            f"expected a single prefetch query for instances, got {instance_prefetch_queries}",
        )
        self.assertIn('ORDER BY "iaso_instance"."id"', instance_prefetch_queries[0])

    def test_list_entities_pagination_matches_count_and_pages(self):
        """The count+data-in-one-query paginator (Window(Count())) must report the same count/
        has_next/has_previous/pages a plain queryset would, across a full page, the true last
        *partial* page, and one page past the end (404, matching DRF's default pagination)."""
        self.client.force_authenticate(self.yoda)

        entities = []
        for i in range(5):
            instance = self.create_form_instance(
                project=self.project, org_unit=self.ou_country, form=self.form_1, uuid=uuid.uuid4()
            )
            entity = m.Entity.objects.create(
                name=f"entity_{i}", entity_type=self.entity_type, attributes=instance, account=self.account
            )
            instance.entity = entity
            instance.save()
            entities.append(entity)

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit": 3, "page": 1})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 5)
        self.assertEqual(response_json["pages"], 2)
        self.assertEqual(len(response_json["results"]), 3)
        self.assertTrue(response_json["has_next"])
        self.assertFalse(response_json["has_previous"])

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit": 3, "page": 2})
        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(response_json["count"], 5)
        self.assertEqual(response_json["pages"], 2)
        self.assertEqual(len(response_json["results"]), 2)
        self.assertFalse(response_json["has_next"])
        self.assertTrue(response_json["has_previous"])

        response = self.client.get(self.BASE_URL, {"app_id": self.project.app_id, "limit": 3, "page": 3})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def create_entity_named(self, name):
        registration = self.create_form_instance(
            project=self.project,
            org_unit=self.ou_country,
            form=self.form_1,
            uuid=uuid.uuid4(),
            json={"_version": "1", "name": name},
        )
        entity = m.Entity.objects.create(
            name=name, entity_type=self.entity_type, attributes=registration, account=self.account
        )
        registration.entity = entity
        registration.save()
        return entity

    def test_search_entities_by_type_queries(self):
        """The online search of the app: /entitytypes/<id>/entities/ with json_content."""
        m.FormVersion.objects.create(form=self.form_1, version_id="1")
        belgium = self.create_entity_named("Belgium")
        belarus = self.create_entity_named("Belarus")
        self.create_entity_named("France")
        self.client.force_authenticate(self.yoda)
        url = f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/"
        json_content = json.dumps({"in": ["Bel", {"var": "name"}]})

        # project of the app_id, entity type ids of the project, count, page, instances prefetch, form versions
        with self.assertNumQueries(6), CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url, {"app_id": self.project.app_id, "json_content": json_content})

        response_json = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertCountEqual(
            [result["id"] for result in response_json["results"]], [str(belgium.uuid), str(belarus.uuid)]
        )
        form_version_queries = [query["sql"] for query in ctx.captured_queries if "iaso_formversion" in query["sql"]]
        self.assertEqual(len(form_version_queries), 1, form_version_queries)
        self.assertNotIn("form_descriptor", form_version_queries[0], "only version_id, form_id and id are needed")

    def create_entities_named(self, *names):
        return sorted((self.create_entity_named(name) for name in names), key=lambda entity: entity.id)

    def get_entities_by_type(self, **params):
        response = self.client.get(
            f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/", {"app_id": self.project.app_id, **params}
        )
        return self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_entities_by_type_default_response_unchanged(self):
        """Without with_count, the response every app version parses (apps before 3.0.9 need a non-null count)."""
        m.FormVersion.objects.create(form=self.form_1, version_id="1")
        entities = self.create_entities_named("Belgium", "France", "Luxembourg")
        self.client.force_authenticate(self.yoda)
        url = f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/"

        page_1 = self.get_entities_by_type(limit=2)

        self.assertEqual(
            {key: value for key, value in page_1.items() if key != "results"},
            {
                "count": 3,
                "next": f"http://testserver{url}?app_id={self.project.app_id}&limit=2&page=2",
                "previous": None,
            },
        )
        page_2 = self.get_entities_by_type(limit=2, page=2, cursor=encode_cursor("entities", entities[0].id))

        self.assertEqual(page_2["count"], 3, "without with_count, cursor is ignored: the page is counted")
        self.assertCountEqual(
            [result["id"] for result in page_1["results"] + page_2["results"]],
            [str(entity.uuid) for entity in entities],
        )

    def test_entities_by_type_pages_like_the_entities_list(self):
        m.FormVersion.objects.create(form=self.form_1, version_id="1")
        belgium, france, luxembourg = self.create_entities_named("Belgium", "France", "Luxembourg")
        self.client.force_authenticate(self.yoda)

        response_json = self.get_entities_by_type(limit=2, with_count="true")

        self.assertResponseCompliantToSwagger(response_json, "PaginatedMobileEntityList")
        self.assertEqual(
            {key: value for key, value in response_json.items() if key != "results"},
            {
                "count": 3,
                "has_next": True,
                "has_previous": False,
                "page": 1,
                "pages": 2,
                "limit": 2,
                "next_cursor": encode_cursor("entities", france.id),
            },
        )
        self.assertEqual([result["id"] for result in response_json["results"]], [str(belgium.uuid), str(france.uuid)])

        response_json = self.get_entities_by_type(
            limit=2, page=2, cursor=response_json["next_cursor"], with_count="true"
        )

        self.assertEqual([result["id"] for result in response_json["results"]], [str(luxembourg.uuid)])
        self.assertIsNone(response_json["count"], "a page served by the cursor isn't counted")
        self.assertFalse(response_json["has_next"])

    def test_entities_by_type_without_count(self):
        """Online search: the app never reads the count."""
        m.FormVersion.objects.create(form=self.form_1, version_id="1")
        belgium, belarus, _ = self.create_entities_named("Belgium", "Belarus", "Bulgaria")
        self.client.force_authenticate(self.yoda)
        json_content = json.dumps({"in": ["Bel", {"var": "name"}]})

        with CaptureQueriesContext(connection) as ctx:
            response_json = self.get_entities_by_type(json_content=json_content, with_count="false", limit=1)

        self.assertResponseCompliantToSwagger(response_json, "PaginatedMobileEntityList")
        self.assertEqual([result["id"] for result in response_json["results"]], [str(belgium.uuid)])
        self.assertIsNone(response_json["count"])
        self.assertIsNone(response_json["pages"])
        self.assertTrue(response_json["has_next"], "Belarus matches too")
        self.assertEqual(response_json["next_cursor"], encode_cursor("entities", belgium.id))
        entity_queries = [query["sql"] for query in ctx.captured_queries if 'FROM "iaso_entity"' in query["sql"]]
        self.assertEqual(len(entity_queries), 1, entity_queries)
        self.assertNotIn("COUNT(", entity_queries[0])
        self.assertIn('ORDER BY "iaso_entity"."id" ASC', entity_queries[0], "pages must be stable across requests")

        response_json = self.get_entities_by_type(json_content=json_content, with_count="false", limit=1, page=2)

        self.assertEqual([result["id"] for result in response_json["results"]], [str(belarus.uuid)])
        self.assertFalse(response_json["has_next"])

    def test_entities_by_type_with_count_true_counts(self):
        self.create_entities_named("Belgium")
        self.client.force_authenticate(self.yoda)

        response_json = self.get_entities_by_type(with_count="true")

        self.assertEqual(response_json["count"], 1)
        self.assertEqual(response_json["pages"], 1)

    def test_entities_by_type_invalid_with_count(self):
        self.client.force_authenticate(self.yoda)

        response = self.client.get(
            f"/api/mobile/entitytypes/{self.entity_type.pk}/entities/",
            {"app_id": self.project.app_id, "with_count": "maybe"},
        )

        self.assertHasError(
            self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST),
            "with_count",
            "Invalid with_count 'maybe', expected true or false.",
        )
