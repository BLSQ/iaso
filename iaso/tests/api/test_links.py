from rest_framework import status

from hat.audit.models import ORG_UNIT_API, Modification
from iaso import models as m
from iaso.permissions.core_permissions import CORE_LINKS_PERMISSION
from iaso.test import APITestCase


BASE_URL = "/api/links/"


class LinksAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.algorithm = m.MatchingAlgorithm.objects.create(name="iaso.matching.matching_on_external_id")

        cls.account, cls.source, cls.version_destination, cls.project = cls.create_account_datasource_version_project(
            "Belgium source", "Belgium", "Belgium project"
        )
        cls.version_origin = m.SourceVersion.objects.create(number=2, data_source=cls.source)
        cls.algorithm_run = m.AlgorithmRun.objects.create(
            algorithm=cls.algorithm, version_1=cls.version_destination, version_2=cls.version_origin
        )
        cls.org_unit_destination = m.OrgUnit.objects.create(name="Brussels", version=cls.version_destination)
        cls.org_unit_origin = m.OrgUnit.objects.create(name="Bruxelles", version=cls.version_origin)
        cls.link = m.Link.objects.create(
            source=cls.org_unit_origin,
            destination=cls.org_unit_destination,
            algorithm_run=cls.algorithm_run,
            similarity_score=90,
        )

        _account, cls.other_source, cls.other_version_destination, _project = (
            cls.create_account_datasource_version_project("France source", "France", "France project")
        )
        cls.other_version_origin = m.SourceVersion.objects.create(number=2, data_source=cls.other_source)
        cls.other_algorithm_run = m.AlgorithmRun.objects.create(
            algorithm=cls.algorithm, version_1=cls.other_version_destination, version_2=cls.other_version_origin
        )
        cls.other_link = m.Link.objects.create(
            source=m.OrgUnit.objects.create(name="Paris", version=cls.other_version_origin),
            destination=m.OrgUnit.objects.create(name="Paris", version=cls.other_version_destination),
            algorithm_run=cls.other_algorithm_run,
            similarity_score=80,
        )

        cls.user = cls.create_user_with_profile(
            username="belgium_links", account=cls.account, permissions=[CORE_LINKS_PERMISSION]
        )
        cls.user_without_permission = cls.create_user_with_profile(username="belgium_no_perm", account=cls.account)

    def validate(self, link, validated=True):
        return self.client.patch(f"{BASE_URL}{link.id}/", {"validated": validated}, format="json")

    def assertLinkNotValidated(self, link):
        link.refresh_from_db()
        self.assertFalse(link.validated, f"link {link.id} must stay unvalidated")
        self.assertIsNone(link.validator)

    def test_validate_unauthenticated(self):
        response = self.validate(self.link)
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)
        self.assertLinkNotValidated(self.link)

    def test_validate_without_links_permission(self):
        self.client.force_authenticate(self.user_without_permission)
        response = self.validate(self.link)
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)
        self.assertLinkNotValidated(self.link)

    def test_validate(self):
        self.client.force_authenticate(self.user)
        response = self.validate(self.link)

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertTrue(data["validated"])
        self.link.refresh_from_db()
        self.assertTrue(self.link.validated)
        self.assertEqual(self.user, self.link.validator)
        modification = Modification.objects.get(object_id=str(self.link.id))
        self.assertEqual(ORG_UNIT_API, modification.source)
        self.assertEqual(self.user, modification.user)

    def test_unvalidate(self):
        m.Link.objects.filter(id=self.link.id).update(validated=True, validator=self.user)
        self.client.force_authenticate(self.user)
        response = self.validate(self.link, validated=False)

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertLinkNotValidated(self.link)

    def test_validate_other_account_link_not_found(self):
        self.client.force_authenticate(self.user)
        response = self.validate(self.other_link)
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)
        self.assertLinkNotValidated(self.other_link)

    def test_validate_link_of_a_data_source_shared_with_the_account(self):
        self.other_source.projects.add(self.project)
        self.client.force_authenticate(self.user)
        response = self.validate(self.other_link)

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.other_link.refresh_from_db()
        self.assertTrue(self.other_link.validated)

    def create_payload(self, run, source, destination):
        return {"algorithm_run": run.id, "source": source.id, "destination": destination.id, "similarity_score": 50}

    def test_create_without_links_permission(self):
        self.client.force_authenticate(self.user_without_permission)
        payload = self.create_payload(self.algorithm_run, self.org_unit_origin, self.org_unit_destination)
        response = self.client.post(BASE_URL, payload, format="json")

        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)
        self.assertEqual(2, m.Link.objects.count())

    def test_create(self):
        self.client.force_authenticate(self.user)
        payload = self.create_payload(self.algorithm_run, self.org_unit_origin, self.org_unit_destination)
        response = self.client.post(BASE_URL, payload, format="json")

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        created = m.Link.objects.get(id=data["id"])
        self.assertEqual(
            (self.algorithm_run, self.org_unit_origin, self.org_unit_destination, 50),
            (created.algorithm_run, created.source, created.destination, created.similarity_score),
        )

    def test_create_with_other_account_run(self):
        self.client.force_authenticate(self.user)
        payload = self.create_payload(self.other_algorithm_run, self.other_link.source, self.other_link.destination)
        response = self.client.post(BASE_URL, payload, format="json")

        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(2, m.Link.objects.count())

    def test_read_without_links_permission(self):
        """The links tab of the org unit details page doesn't need the links permission."""
        self.client.force_authenticate(self.user_without_permission)

        data = self.assertJSONResponse(self.client.get(BASE_URL), status.HTTP_200_OK)
        self.assertEqual([self.link.id], [link["id"] for link in data["links"]])

        data = self.assertJSONResponse(self.client.get(f"{BASE_URL}{self.link.id}/"), status.HTTP_200_OK)
        self.assertEqual(self.link.id, data["id"])

    def test_retrieve(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(f"{BASE_URL}{self.link.id}/")

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.link.id, data["id"])
        self.assertEqual(self.org_unit_origin.id, data["source"]["id"])
        self.assertEqual(self.org_unit_destination.id, data["destination"]["id"])

    def test_retrieve_unauthenticated(self):
        response = self.client.get(f"{BASE_URL}{self.link.id}/")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_retrieve_other_account_link_not_found(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(f"{BASE_URL}{self.other_link.id}/")
        self.assertJSONResponse(response, status.HTTP_404_NOT_FOUND)

    def test_retrieve_link_of_a_data_source_shared_with_the_account(self):
        self.other_source.projects.add(self.project)
        self.client.force_authenticate(self.user)
        response = self.client.get(f"{BASE_URL}{self.other_link.id}/")

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(self.other_link.id, data["id"])

    def test_list_unauthenticated(self):
        response = self.client.get(BASE_URL)

        body = self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("links", body)

    def test_list_excludes_other_account_links(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(BASE_URL)

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([self.link.id], [link["id"] for link in data["links"]])

    def test_list_link_of_a_data_source_in_two_projects_of_the_account_once(self):
        second_project = m.Project.objects.create(
            name="Belgium second project", app_id="be.second", account=self.account
        )
        self.source.projects.add(second_project)
        self.client.force_authenticate(self.user)
        response = self.client.get(BASE_URL)

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual([self.link.id], [link["id"] for link in data["links"]])
