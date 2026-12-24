import uuid

from django.contrib.auth.models import Permission, User
from django.db import transaction

from iaso.api.setup_account.utils import DEFAULT_PROJECT_FEATURE_FLAGS
from iaso.models import (
    Account,
    FeatureFlag,
    OrgUnitType,
    Profile,
    Project,
    ProjectFeatureFlags,
    SourceVersion,
    TenantUser,
)
from iaso.models.tenant_users import UserCreationData
from iaso.plugins import set_up_account


@transaction.atomic
def create_account_in_organization(
    *, name: str, source_version: SourceVersion, creator: User, template_account: Account
) -> Account:
    """
    Creates an account (workspace) in the organization that owns `source_version`'s pyramid.

    The account gets `source_version` as default version, a project linked to that pyramid and to the
    organization's org-unit types, and a user for `creator` with every permission of its modules.
    Modules, feature flags, translations and configuration are copied from `template_account`, then each
    active plugin sets up its own data.

    `creator` must be the authenticated user. Superusers and staff users are refused with
    `UsernameAlreadyExistsError`: their accounts are managed in the Django admin.
    """
    account = _create_account(name, source_version, template_account)
    _create_project(account, source_version)
    _create_creator_account_user(account, creator)
    set_up_account(account, template_account)
    return account


def _create_account(name: str, source_version: SourceVersion, template_account: Account) -> Account:
    account = Account.objects.create(
        name=name,
        organization=source_version.data_source.organization,
        default_version=source_version,
        modules=list(template_account.modules or []),
        custom_translations=template_account.custom_translations,
        enforce_password_validation=template_account.enforce_password_validation,
        anthropic_api_key=template_account.anthropic_api_key,
        user_manual_path=template_account.user_manual_path,
        forum_path=template_account.forum_path,
    )
    account.feature_flags.set(template_account.feature_flags.all())
    return account


def _create_project(account: Account, source_version: SourceVersion) -> Project:
    project = Project.objects.create(
        name="Main Project",
        account=account,
        app_id=str(uuid.uuid4()),
        needs_authentication=True,
    )
    ProjectFeatureFlags.objects.bulk_create(
        ProjectFeatureFlags(project=project, featureflag=feature_flag)
        for feature_flag in FeatureFlag.objects.filter(code__in=DEFAULT_PROJECT_FEATURE_FLAGS)
    )
    project.data_sources.add(source_version.data_source)
    project.unit_types.add(*OrgUnitType.objects.filter(organization=account.organization))
    return project


def _create_creator_account_user(account: Account, creator: User) -> User:
    main_user = creator.tenant_user.main_user if TenantUser.is_multi_account_user(creator) else creator
    new_user, _, account_user = TenantUser.objects.create_user_or_tenant_user(
        UserCreationData(
            account=account,
            username=main_user.username,
            email=main_user.email,
            first_name=main_user.first_name,
            last_name=main_user.last_name,
        ),
        # The username is the creator's own: they are adding an account to themselves.
        allow_link=True,
    )
    account_user = new_user or account_user

    creator_profile = getattr(creator, "iaso_profile", None)
    Profile.objects.create(
        account=account,
        user=account_user,
        language=creator_profile.language if creator_profile else None,
    )
    module_permission_codenames = [permission.codename for permission in account.permissions_from_active_modules]
    account_user.user_permissions.set(Permission.objects.filter(codename__in=module_permission_codenames))
    return account_user
