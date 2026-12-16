import logging

from unittest.mock import patch

import jwt

from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from rest_framework import status

from iaso import models as m
from iaso.test import APITestCase
from plugins.wfp_auth.views import ExtraData


User = get_user_model()


class WFPAuthTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account, cls.data_source, cls.version, cls.project = cls.create_account_datasource_version_project(
            source_name="Data source", account_name="Account", project_name="Project", app_id="test_app_id"
        )

    @patch("requests.get")
    def test_complete_login_ok(self, mock_get):
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(m.Profile.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)

        # Mock `requests.get()` response.
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={
                    "token": "f4k3-t0k3n",
                },
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(User.objects.count(), 1)
        new_user = User.objects.get(email="john@doe.com")
        self.assertEqual(new_user.username, "john@doe.com")
        self.assertEqual(new_user.first_name, "John")
        self.assertEqual(new_user.last_name, "Doe")

        new_profile = m.Profile.objects.get(user=new_user)
        self.assertEqual(new_profile.account, self.account)

        new_social_account = SocialAccount.objects.get(uid="test_app_id_john@doe.com")
        self.assertEqual(new_social_account.provider, "wfp")
        self.assertEqual(new_social_account.extra_data, extra_data)
        self.assertEqual(new_social_account.user, new_user)

    @patch("requests.get")
    def test_complete_login_ok_with_existing_username(self, mock_get):
        """
        Avoid an IntegrityError when another user already has the same username.
        Create an entry in `TenantUser` instead.
        """
        other_account = m.Account.objects.create(name="Other account")
        self.create_user_with_profile(username="john@doe.com", email="foo@bar.com", account=other_account)

        # Mock `requests.get()` response.
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={
                    "token": "f4k3-t0k3n",
                },
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        # Users.
        self.assertEqual(User.objects.count(), 3)
        main_user = User.objects.get(username="john@doe.com")
        account_user_1 = User.objects.get(username="john@doe.com_other_account")
        account_user_2 = User.objects.get(username="john@doe.com_account")

        # Iaso Profiles.
        self.assertFalse(hasattr(main_user, "iaso_profile"))
        self.assertEqual(account_user_1.iaso_profile.account, other_account)
        self.assertEqual(account_user_2.iaso_profile.account, self.account)

        # Tenant Users.
        self.assertEqual(m.TenantUser.objects.count(), 2)
        self.assertEqual(main_user.tenant_users.count(), 2)
        self.assertEqual(m.TenantUser.objects.filter(account_user=account_user_1).count(), 1)
        self.assertEqual(m.TenantUser.objects.filter(account_user=account_user_2).count(), 1)

        # Social Account.
        self.assertEqual(SocialAccount.objects.count(), 1)
        new_social_account = SocialAccount.objects.get(uid="test_app_id_john@doe.com")
        self.assertEqual(new_social_account.provider, "wfp")
        self.assertEqual(new_social_account.extra_data, extra_data)
        self.assertEqual(new_social_account.user, account_user_2)

    @patch("requests.get")
    def test_complete_login_fail(self, mock_get):
        self.create_user_with_profile(username="john@doe.com", email="foo@bar.com", account=self.account)

        # Mock `requests.get()` response.
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={
                    "token": "f4k3-t0k3n",
                },
            )
        data = self.assertJSONResponse(response, status.HTTP_409_CONFLICT)
        self.assertEqual(data["details"], "Username already exists for this account.")

    @patch("requests.get")
    def test_multi_tenant_token(self, mock_get):
        """
        When a multi-tenant user authenticates via WFP, the token should be for the tenant-specific user, not the main user.
        """
        main_user = User.objects.create(username="main_user", email="main_user@example.com")
        main_user.save()

        tenant_user = self.create_user_with_profile(
            username="tenant_user", email="tenant_user@example.com", account=self.account
        )
        tenant_user.set_unusable_password()
        tenant_user.save()
        m.TenantUser.objects.create(main_user=main_user, account_user=tenant_user)

        # Data returned by WFP.
        extra_data: ExtraData = {
            "email": main_user.email,
            "sub": main_user.email,
            "given_name": "Foo",
            "family_name": "Bar",
        }
        SocialAccount.objects.create(
            uid=f"{self.project.app_id}_main_user@example.com",  # This is the uid as we generate it.
            provider="wfp",
            extra_data=extra_data,
            user=tenant_user,  # The social account object should point to the tenant user.
        )

        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data
        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}",
                format="json",
                data={"token": "f4k3-t0k3n"},
            )
        data = self.assertJSONResponse(response, status.HTTP_200_OK)

        # Extract the JWT token and decode it to check which user it belongs to.
        access_token = data["access"]
        payload = jwt.decode(access_token, settings.SECRET_KEY, algorithms=["HS256"])
        token_user_id = payload["user_id"]
        self.assertEqual(token_user_id, tenant_user.id)  # It should be the tenant user.

    def test_web_callback_cancelled_login_does_not_crash(self):
        """Cancelling WFP login must redirect, not 500, even when SSO_PROVIDERS is empty.

        WFP is not in SSO_PROVIDERS; allauth still reverses socialaccount_login_cancelled.
        """
        response = self.client.get("/wfp_auth/wfp/login/callback/?error=access_denied")
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(response.url, reverse("socialaccount_login_cancelled"))

    def test_web_callback_error_page_renders_without_crashing(self):
        """A generic WFP SSO error on the web callback must render a page, not 500."""
        response = self.client.get("/wfp_auth/wfp/login/callback/?error=server_error")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @patch("requests.get")
    def test_complete_login_existing_user_with_same_email(self, mock_get):
        """A user of the account with the same email is linked to the social account, not duplicated."""
        existing_user = self.create_user_with_profile(username="john", email="john@doe.com", account=self.account)
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={"token": "f4k3-t0k3n"},
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(User.objects.count(), 1)
        social_account = SocialAccount.objects.get(provider="wfp")
        self.assertEqual(social_account.user, existing_user)

    @patch("requests.get")
    def test_complete_login_multiple_users_with_same_email(self, mock_get):
        """Several users of the account with the email: the first one (lowest id) is linked.

        Current behaviour, unlike the WHO provider which refuses the login. To change if both providers are aligned.
        """
        first_user = self.create_user_with_profile(username="john1", email="john@doe.com", account=self.account)
        self.create_user_with_profile(username="john2", email="john@doe.com", account=self.account)
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={"token": "f4k3-t0k3n"},
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        social_account = SocialAccount.objects.get(provider="wfp")
        self.assertEqual(social_account.user, first_user)

    @patch("requests.get")
    def test_complete_login_unknown_app_id(self, mock_get):
        """Current behaviour: an unknown app id ends in the generic error handler (500)."""
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}):
            response = self.client.post(
                "/wfp_auth/wfp/token/?app_id=unknown_app_id&app_version=2501",
                format="json",
                data={"token": "f4k3-t0k3n"},
            )
        data = self.assertJSONResponse(response, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(data["message"], "Error login account")
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(SocialAccount.objects.count(), 0)

    def test_token_missing(self):
        response = self.client.post(
            f"/wfp_auth/wfp/token/?app_id={self.project.app_id}",
            format="json",
            data={},
        )
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(data["message"], "missing token")

    @patch("requests.get")
    def test_complete_login_new_user_notifies_recipients(self, mock_get):
        """A new user triggers one email per configured recipient."""
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data
        wfp_settings = {
            "IASO_ACCOUNT_NAME": "Account",
            "EMAIL_RECIPIENTS_NEW_ACCOUNT": ["admin1@example.com", " admin2@example.com "],
        }

        with patch("plugins.wfp_auth.views.WFP2Adapter.settings", new=wfp_settings):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={"token": "f4k3-t0k3n"},
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        recipients = [email.to for email in mail.outbox]
        self.assertEqual(recipients, [["admin1@example.com"], ["admin2@example.com"]])
        self.assertIn("john@doe.com", mail.outbox[0].subject)

    @patch("requests.get")
    def test_complete_login_new_user_without_recipients(self, mock_get):
        """Without recipients, no email is sent and a warning is logged."""
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, logging.CRITICAL)
        extra_data: ExtraData = {
            "email": "john@doe.com",
            "sub": "john@doe.com",
            "given_name": "John",
            "family_name": "Doe",
        }
        mock_response = mock_get.return_value
        mock_response.json.return_value = extra_data

        with (
            patch("plugins.wfp_auth.views.WFP2Adapter.settings", new={"IASO_ACCOUNT_NAME": "Account"}),
            self.assertLogs("plugins.wfp_auth.views", level="WARNING") as logs,
        ):
            response = self.client.post(
                f"/wfp_auth/wfp/token/?app_id={self.project.app_id}&app_version=2501",
                format="json",
                data={"token": "f4k3-t0k3n"},
            )
        self.assertJSONResponse(response, status.HTTP_200_OK)

        self.assertEqual(mail.outbox, [])
        self.assertIn("not sending mail", logs.output[0])
