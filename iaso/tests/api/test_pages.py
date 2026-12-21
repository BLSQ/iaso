from django.contrib.auth.models import Group, User
from django.utils.timezone import now
from rest_framework import status

from iaso import models as m
from iaso.models import Page
from iaso.permissions.core_permissions import CORE_PAGE_WRITE_PERMISSION, CORE_PAGES_PERMISSION
from iaso.test import APITestCase


class PagesAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = now()

        first_account = m.Account.objects.create(name="First account")
        second_account = m.Account.objects.create(name="Second account")

        cls.first_user = cls.create_user_with_profile(
            username="firstUser", account=first_account, permissions=[CORE_PAGE_WRITE_PERMISSION]
        )
        cls.second_user = cls.create_user_with_profile(
            username="secondUser", account=first_account, permissions=[CORE_PAGE_WRITE_PERMISSION]
        )
        cls.third_user = cls.create_user_with_profile(
            username="thirdUser", account=second_account, permissions=[CORE_PAGE_WRITE_PERMISSION]
        )
        cls.fourth_user = cls.create_user_with_profile(
            username="fourth user", account=first_account, permissions=[CORE_PAGE_WRITE_PERMISSION]
        )
        cls.fifth_user = cls.create_user_with_profile(
            username="fifth user", account=first_account, permissions=[CORE_PAGE_WRITE_PERMISSION]
        )
        cls.user_no_write_permission = cls.create_user_with_profile(
            username="NoWritePermission", account=first_account, permissions=[CORE_PAGES_PERMISSION]
        )
        cls.user_no_iaso_pages_permission = cls.create_user_with_profile(
            username="userNoIasoPagesPermission", account=first_account
        )

        # Create user roles  for testing role-based access
        cls.manager_group = Group.objects.create(name="first_account_managers")
        cls.manager_role = m.UserRole.objects.create(account=first_account, group=cls.manager_group)

        cls.viewer_group = Group.objects.create(name="first_account_viewers")
        cls.viewer_role = m.UserRole.objects.create(account=first_account, group=cls.viewer_group)

        cls.other_account_group = Group.objects.create(name="second_account_group")
        cls.other_account_role = m.UserRole.objects.create(account=second_account, group=cls.other_account_group)

        # Create READ users for role assignments
        cls.read_user_manager = cls.create_user_with_profile(
            username="read_manager", account=first_account, permissions=[CORE_PAGES_PERMISSION]
        )
        cls.read_user_manager.groups.add(cls.manager_group)

        cls.read_user_viewer = cls.create_user_with_profile(
            username="read_viewer", account=first_account, permissions=[CORE_PAGES_PERMISSION]
        )
        cls.read_user_viewer.groups.add(cls.viewer_group)

        cls.read_user_multi = cls.create_user_with_profile(
            username="read_multi", account=first_account, permissions=[CORE_PAGES_PERMISSION]
        )
        cls.read_user_multi.groups.add(cls.manager_group, cls.viewer_group)

        cls.sayen = m.OrgUnitType.objects.create(name="Sayen", short_name="Sy", organization=first_account.organization)

    def create_page(self, name, slug, needs_authentication, users=None, account=None):
        """Helper method to create a Page and associate it with users."""
        if account is None:
            account = self.first_user.iaso_profile.account
        page = Page.objects.create(
            type="RAW",
            needs_authentication=needs_authentication,
            name=name,
            slug=slug,
            content="test",
            account=account,
        )
        if users:
            page.users.set(users)
        return page

    def test_pages_list_without_auth(self):
        """GET /pages/ without auth should result in a 401"""

        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_401_UNAUTHORIZED)

    def test_pages_list_without_pages_permission(self):
        """GET /pages/ without iaso_pages permission should result in a 403"""
        self.client.force_login(self.user_no_iaso_pages_permission)

        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_pages_list_linked_to_current_user(self):
        """Get /pages/ only pages linked to the current user"""
        self.create_page(name="TEST1", slug="test_1", needs_authentication=False, users=[self.second_user.pk])
        self.create_page(name="TEST2", slug="test_2", needs_authentication=True, users=[self.second_user.pk])

        # Check when the user has only read permission but not embedded links linked to him
        self.client.force_login(self.user_no_write_permission)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 0)

        # Check when the user has only read permission but has some embedded links linked to him
        self.create_page(
            name="TEST3", slug="test_3", needs_authentication=True, users=[self.user_no_write_permission.pk]
        )
        self.client.force_login(self.user_no_write_permission)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 1)

        # Check when the user has write permission
        self.client.force_login(self.first_user)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 3)

    def test_pages_list_search_by_name_or_by_slug(self):
        """GET /pages/?search='search string'"""
        self.client.force_login(self.first_user)
        page1 = self.create_page(name="TEST1", slug="test_1", needs_authentication=False, users=[self.second_user.pk])
        page2 = self.create_page(name="TEST2", slug="test_2", needs_authentication=True, users=[self.second_user.pk])

        response = self.client.get("/api/pages/?search=Test1")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(page1.name, "TEST1")

        response = self.client.get("/api/pages/?search=Test_2")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(response.json()["results"][0]["name"], page2.name)

    def test_pages_list_filter_by_needs_authentication(self):
        """GET /pages/?needs_authentication=boolean"""
        self.client.force_login(self.first_user)
        page1 = self.create_page(name="TEST1", slug="test_1", needs_authentication=False, users=[self.second_user.pk])
        self.create_page(name="TEST2", slug="test_2", needs_authentication=True, users=[self.fourth_user.pk])

        response = self.client.get("/api/pages/?needs_authentication=false")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(response.json()["results"][0]["name"], page1.name)

    def test_pages_list_filter_by_users(self):
        """GET /pages/?userId=user Id"""
        self.client.force_login(self.first_user)

        self.create_page(name="TEST1", slug="test_1", needs_authentication=False, users=[self.second_user.pk])
        page2 = self.create_page(
            name="TEST2", slug="test_2", needs_authentication=True, users=[self.second_user.pk, self.fifth_user.pk]
        )
        self.create_page(name="TEST3", slug="test_3", needs_authentication=True, users=[self.fourth_user.pk])

        response = self.client.get("/api/pages/?userId=" + str(self.fifth_user.pk))
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(response.json()["results"][0]["id"], page2.id)

    def test_pages_list_filter_by_user_roles(self):
        """GET /pages/ - READ users see pages assigned to their user roles"""

        page_manager = self.create_page(
            name="Manager Dashboard", slug="manager_dash", needs_authentication=True, users=[]
        )
        page_manager.user_roles.set([self.manager_role])

        page_viewer = self.create_page(name="Viewer Dashboard", slug="viewer_dash", needs_authentication=True, users=[])
        page_viewer.user_roles.set([self.viewer_role])

        page_multi = self.create_page(
            name="Multi Role Dashboard", slug="multi_dash", needs_authentication=True, users=[]
        )
        page_multi.user_roles.set([self.manager_role, self.viewer_role])

        # User with manager role sees manager pages
        self.client.force_login(self.read_user_manager)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        results = response.json()["results"]
        self.assertEqual(len(results), 2)
        slugs = {page["slug"] for page in results}
        self.assertIn("manager_dash", slugs)
        self.assertIn("multi_dash", slugs)

        # User with viewer role sees viewer pages
        self.client.force_login(self.read_user_viewer)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        results = response.json()["results"]
        self.assertEqual(len(results), 2)
        slugs = {page["slug"] for page in results}
        self.assertIn("viewer_dash", slugs)
        self.assertIn("multi_dash", slugs)

        # User with multiple roles sees all matching pages
        self.client.force_login(self.read_user_multi)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        results = response.json()["results"]
        self.assertEqual(len(results), 3)
        slugs = {page["slug"] for page in results}
        self.assertIn("manager_dash", slugs)
        self.assertIn("viewer_dash", slugs)
        self.assertIn("multi_dash", slugs)

        # READ user without any matching role sees nothing
        self.client.force_login(self.user_no_write_permission)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 0)

        self.client.force_login(self.first_user)
        response = self.client.get("/api/pages/")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(len(response.json()["results"]), 3)

    def test_create_page_with_user_roles_validation(self):
        """POST /pages/ - User roles must belong to user's account"""
        self.client.force_login(self.first_user)

        # Creating page with user roles from same account should succeed
        response = self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "true",
                "name": "Valid Page",
                "slug": "valid_page",
                "content": "test",
                "users": [],
                "user_roles": [self.manager_role.pk],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

        # Creating page with user roles from different account should fail
        response = self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "true",
                "name": "Invalid Page",
                "slug": "invalid_page",
                "content": "test",
                "users": [],
                "user_roles": [self.other_account_role.pk],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("user_roles", response.json())

    def page_payload(self, **kwargs):
        payload = {
            "type": "RAW",
            "needs_authentication": True,
            "name": "Page",
            "slug": "page",
            "content": "<script>fetch('/api/profiles/')</script>",
            "users": [],
            "user_roles": [],
        }
        payload.update(kwargs)
        return payload

    def test_create_page_with_users_from_another_account(self):
        """POST /pages/ - a page cannot be shared with a user of another account"""
        self.client.force_login(self.first_user)

        response = self.client.post("/api/pages/", data=self.page_payload(users=[self.third_user.pk]), format="json")

        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("users", response.json())
        self.assertFalse(Page.objects.filter(slug="page").exists())

    def test_update_page_with_users_or_roles_from_another_account(self):
        """PATCH /pages/<id>/ - the account checks also apply when updating a page"""
        page = self.create_page(name="Page", slug="page", needs_authentication=True, users=[self.first_user])
        self.client.force_login(self.first_user)

        response = self.client.patch(f"/api/pages/{page.pk}/", data={"users": [self.third_user.pk]}, format="json")
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("users", response.json())

        response = self.client.patch(
            f"/api/pages/{page.pk}/", data={"user_roles": [self.other_account_role.pk]}, format="json"
        )
        self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("user_roles", response.json())

        self.assertEqual(list(page.users.all()), [self.first_user])
        self.assertEqual(page.user_roles.count(), 0)

    def test_page_cannot_be_moved_to_another_account(self):
        """account is read-only: it stays the account of the page's author"""
        page = self.create_page(name="Page", slug="page", needs_authentication=True)
        second_account = self.third_user.iaso_profile.account
        self.client.force_login(self.first_user)

        response = self.client.patch(f"/api/pages/{page.pk}/", data={"account": second_account.pk}, format="json")
        self.assertJSONResponse(response, status.HTTP_200_OK)
        page.refresh_from_db()
        self.assertEqual(page.account, self.first_user.iaso_profile.account)

        response = self.client.post(
            "/api/pages/", data=self.page_payload(slug="other", account=second_account.pk), format="json"
        )
        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(Page.objects.get(slug="other").account, self.first_user.iaso_profile.account)

    def test_logged_in_user_cannot_open_a_public_page_of_another_account(self):
        """A public page is served to anonymous visitors and to its own account, not in another account's session"""
        page = self.create_page(name="Public", slug="public_page", needs_authentication=False)

        response = self.client.get(f"/pages/{page.slug}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.client.force_login(self.user_no_iaso_pages_permission)
        response = self.client.get(f"/pages/{page.slug}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.client.force_login(self.third_user)
        response = self.client.get(f"/pages/{page.slug}/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn(page.content, response.content.decode())

    def test_logged_in_user_without_profile_cannot_open_a_public_page(self):
        page = self.create_page(name="Public", slug="public_page", needs_authentication=False)
        superuser = User.objects.create_superuser(username="root", password="root")
        self.client.force_login(superuser)

        response = self.client.get(f"/pages/{page.slug}/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_page_with_no_write_permission(self):
        """POST /pages/ without write page permission should result in a 403"""
        self.client.force_login(self.user_no_write_permission)

        response = self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "false",
                "name": "TEST16",
                "slug": "test16",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_page_delete_without_write_permission(self):
        """DELETE /pages/page_id without write page permission should result in a 403"""
        self.client.force_login(self.first_user)

        self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "false",
                "name": "TEST1",
                "slug": "test1",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )

        self.client.force_login(self.user_no_write_permission)
        page = Page.objects.last().pk

        response = self.client.delete(
            f"/api/pages/{page}/",
            data={
                "type": "RAW",
                "needs_authentication": "false",
                "name": "TEST1",
                "slug": "test1",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)

    def test_create_page(self):
        self.client.force_login(self.first_user)

        response = self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "false",
                "name": "TEST16",
                "slug": "test16",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )

        self.client.force_login(self.third_user)

        self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "true",
                "name": "TEST2",
                "slug": "test2",
                "content": "test",
                "users": [self.third_user.pk],
            },
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_201_CREATED)

    def test_anonymous_access_based_on_needs_authentication(self):
        """Anonymous users can access public pages (needs_authentication=False) but not private pages"""
        page_public = self.create_page(name="Public Page", slug="public_page", needs_authentication=False, users=[])

        page_private = self.create_page(name="Private Page", slug="private_page", needs_authentication=True, users=[])

        response = self.client.get(f"/pages/{page_public.slug}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        response = self.client.get(f"/pages/{page_private.slug}/")
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertIn("/login", response.url)

    def test_update_page(self):
        self.client.force_login(self.first_user)

        self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "false",
                "name": "TEST1",
                "slug": "test1",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )

        page = Page.objects.last().pk

        response = self.client.put(
            f"/api/pages/{page}/",
            data={
                "type": "RAW",
                "needs_authentication": "true",
                "name": "TEST1",
                "slug": "testT1",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)

    def test_page_delete(self):
        self.client.force_login(self.first_user)

        self.client.post(
            "/api/pages/",
            data={
                "type": "RAW",
                "needs_authentication": "false",
                "name": "TEST1",
                "slug": "test1",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )

        page = Page.objects.last().pk

        response = self.client.delete(
            f"/api/pages/{page}/",
            data={
                "type": "RAW",
                "needs_authentication": "false",
                "name": "TEST1",
                "slug": "test1",
                "content": "test",
                "users": [self.first_user.pk],
            },
            format="json",
        )
        self.assertJSONResponse(response, status.HTTP_204_NO_CONTENT)
