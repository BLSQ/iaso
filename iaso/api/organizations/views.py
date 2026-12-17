from django.contrib.auth import update_session_auth_hash
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from iaso.api.accounts.serializers.list import AccountListSerializer
from iaso.api.common import HasPermission
from iaso.api.organizations.serializers import OrganizationAccountCreateSerializer
from iaso.models import Organization, TenantUser
from iaso.models.tenant_users import UsernameAlreadyExistsError
from iaso.permissions.core_permissions import CORE_ACCOUNTS_CREATE_PERMISSION
from iaso.services.organization.create_account import create_account_in_organization


@extend_schema(tags=["Organizations"])
class OrganizationAccountViewSet(GenericViewSet):
    """Accounts (workspaces) of an organization. Users create them in the organization of their current account."""

    permission_classes = [IsAuthenticated, HasPermission(CORE_ACCOUNTS_CREATE_PERMISSION)]
    serializer_class = OrganizationAccountCreateSerializer

    @extend_schema(responses={201: AccountListSerializer})
    def create(self, request, organization_pk=None):
        iaso_profile = getattr(request.user, "iaso_profile", None)
        if iaso_profile is None:
            raise PermissionDenied
        template_account = iaso_profile.account
        organization = get_object_or_404(
            Organization.objects.filter(id=template_account.organization_id), pk=organization_pk
        )
        serializer = OrganizationAccountCreateSerializer(
            data=request.data, organization=organization, template_account=template_account
        )
        serializer.is_valid(raise_exception=True)

        was_multi_account_user = TenantUser.is_multi_account_user(request.user)
        try:
            account = create_account_in_organization(
                name=serializer.validated_data["name"],
                source_version=serializer.validated_data["source_version"],
                creator=request.user,
                template_account=template_account,
            )
        except UsernameAlreadyExistsError as e:
            raise PermissionDenied(
                _("Superusers and staff users can't create an account here: use the Django admin.")
            ) from e
        if not was_multi_account_user:
            # The creator's user became an account user with a new username and an unusable password:
            # keep their session valid so they can switch to the new account.
            request.user.refresh_from_db()
            update_session_auth_hash(request, request.user)

        return Response(AccountListSerializer(account).data, status=status.HTTP_201_CREATED)
