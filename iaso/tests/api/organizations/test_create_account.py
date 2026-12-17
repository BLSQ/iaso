from django.contrib import auth
from django.urls import reverse
from rest_framework import status

from iaso import models as m
from iaso.permissions.core_permissions import CORE_ACCOUNTS_CREATE_PERMISSION
from iaso.test import APITestCase


class OrganizationAccountCreateAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = m.Account.objects.create(name="account", modules=["DEFAULT"])
        cls.organization = cls.account.organization
        cls.data_source = m.DataSource.objects.create(name="pyramid", organization=cls.organization)
        cls.source_version = m.SourceVersion.objects.create(data_source=cls.data_source, number=1)
        cls.other_version = m.SourceVersion.objects.create(data_source=cls.data_source, number=2)
        cls.account.default_version = cls.source_version
        cls.account.save()

        cls.other_account = m.Account.objects.create(name="other account")
        other_source = m.DataSource.objects.create(name="other pyramid", organization=cls.other_account.organization)
        cls.other_organization_version = m.SourceVersion.objects.create(data_source=other_source, number=1)

        cls.user = cls.create_user_with_profile(
            username="creator", account=cls.account, permissions=[CORE_ACCOUNTS_CREATE_PERMISSION]
        )
        cls.user_without_permission = cls.create_user_with_profile(username="reader", account=cls.account)

    def url(self, organization=None):
        organization = organization or self.organization
        return reverse("organization-accounts-list", kwargs={"organization_pk": organization.pk})

    def test_anonymous_user_is_refused(self):
        response = self.client.post(self.url(), {"name": "workspace"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_user_without_the_permission_is_refused(self):
        self.client.force_authenticate(self.user_without_permission)
        response = self.client.post(self.url(), {"name": "workspace"})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_another_organization_is_not_found(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url(self.other_account.organization), {"name": "workspace"})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_create_uses_the_current_account_default_version(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url(), {"name": "workspace"})

        data = self.assertJSONResponse(response, status.HTTP_201_CREATED)
        account = m.Account.objects.get(name="workspace")
        self.assertEqual(data["id"], account.id)
        self.assertEqual(data["organization"], {"id": self.organization.id, "name": self.organization.name})
        self.assertEqual(account.default_version, self.source_version)

    def test_create_with_a_source_version_of_the_organization(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url(), {"name": "workspace", "source_version_id": self.other_version.id})

        self.assertJSONResponse(response, status.HTTP_201_CREATED)
        self.assertEqual(m.Account.objects.get(name="workspace").default_version, self.other_version)

    def test_source_version_of_another_organization_is_refused(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.url(), {"name": "workspace", "source_version_id": self.other_organization_version.id}
        )

        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("source_version_id", data)
        self.assertFalse(m.Account.objects.filter(name="workspace").exists())

    def test_source_version_is_required_when_the_current_account_has_none_in_the_organization(self):
        self.account.default_version = self.other_organization_version
        self.account.save()
        self.client.force_authenticate(self.user)

        response = self.client.post(self.url(), {"name": "workspace"})

        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("source_version_id", data)

    def test_existing_account_name_is_refused(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url(), {"name": "other account"})

        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", data)

    def test_superusers_and_staff_users_are_refused(self):
        for field in ["is_superuser", "is_staff"]:
            with self.subTest(field):
                user = self.create_user_with_profile(
                    username=field, account=self.account, permissions=[CORE_ACCOUNTS_CREATE_PERMISSION], **{field: True}
                )
                self.client.force_authenticate(user)
                response = self.client.post(self.url(), {"name": "workspace"})

                self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)
                self.assertFalse(m.Account.objects.filter(name="workspace").exists())
                user.refresh_from_db()
                self.assertEqual(user.username, field)

    def test_creator_stays_logged_in_and_can_switch_to_the_new_account(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url(), {"name": "workspace"})
        self.assertJSONResponse(response, status.HTTP_201_CREATED)

        response = self.client.post(
            reverse("accounts-switch"), {"account_id": m.Account.objects.get(name="workspace").id}
        )

        self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(auth.get_user(self.client).iaso_profile.account.name, "workspace")
