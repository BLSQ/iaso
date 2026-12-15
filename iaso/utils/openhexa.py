"""
Utilities for OpenHEXA integration.

Provides configuration management and decorators for accessing OpenHEXA workspace settings.
"""

import logging

from functools import wraps

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.response import Response

from iaso.models.openhexa import OpenHEXAWorkspace


logger = logging.getLogger(__name__)


def sanitize_openhexa_pipeline_config(config):
    """Drop JSON nulls that OpenHEXA rejects as ``INVALID_CONFIG``.

    Optional list params from the sampling UI often arrive as ``[None, None, None]``.
    Null items are replaced with empty strings so aligned per-level parameters stay
    in order (``["", "", ""]``), which OpenHEXA accepts for ``List[str]``.
    """
    if not isinstance(config, dict):
        return config

    cleaned = {}
    for key, value in config.items():
        if value is None:
            continue
        if isinstance(value, list):
            cleaned[key] = ["" if item is None else item for item in value]
        else:
            cleaned[key] = value
    return cleaned


def get_openhexa_config(account):
    """
    Retrieve OpenHexa configuration from OpenHEXAWorkspace and OpenHEXAInstance models.

    Args:
        account: The account to retrieve OpenHEXA configuration for

    Returns:
        tuple: (openhexa_url, openhexa_token, workspace_slug, workspace)

    Raises:
        ValidationError: If configuration not found or invalid
    """
    try:
        # Fetch OpenHEXAWorkspace for this account
        try:
            workspace = OpenHEXAWorkspace.objects.select_related("openhexa_instance").get(account=account)
        except OpenHEXAWorkspace.DoesNotExist:
            logger.warning(f"No OpenHEXA workspace configured for account '{account.name}' (ID: {account.id})")
            raise ValidationError(_("No OpenHEXA workspace configured for your account")) from None
        except OpenHEXAWorkspace.MultipleObjectsReturned:
            logger.warning(f"Multiple OpenHEXA workspaces found for account '{account.name}' (ID: {account.id})")
            raise ValidationError(_("Multiple OpenHEXA workspaces configured for your account")) from None

        # Get workspace slug
        workspace_slug = workspace.slug
        if not workspace_slug:
            logger.warning(f"OpenHEXA workspace for account '{account.name}' has no slug configured")
            raise ValidationError(_("OpenHEXA workspace has no slug configured"))

        # Get OpenHEXA instance configuration
        openhexa_instance = workspace.openhexa_instance
        openhexa_url = openhexa_instance.url
        openhexa_token = openhexa_instance.token

        if not openhexa_url:
            logger.warning(f"OpenHEXA instance '{openhexa_instance.name}' has no URL configured")
            raise ValidationError(_("OpenHEXA instance has no URL configured"))

        if not openhexa_token:
            logger.warning(f"OpenHEXA instance '{openhexa_instance.name}' has no token configured")
            raise ValidationError(_("OpenHEXA instance has no token configured"))

        # Validate that the URL contains 'graphql'
        if "graphql" not in openhexa_url.lower():
            logger.warning(f"OpenHexa URL does not contain 'graphql': {openhexa_url}")
            raise ValidationError(_("OpenHEXA URL must contain 'graphql'"))

        return openhexa_url, openhexa_token, workspace_slug, workspace

    except ValidationError:
        # Re-raise ValidationErrors from inner try block
        raise
    except Exception as e:
        logger.warning(f"Could not fetch OpenHEXA config for account {account.id}: {e!s}")
        raise ValidationError(_("OpenHexa configuration not found")) from None


def with_openhexa_config(func):
    """
    Generic decorator for standalone functions that need OpenHEXA config.

    The decorator calls get_openhexa_config() and injects the result as 'openhexa_config' kwarg.
    Raises ValidationError if configuration is invalid (caller must handle).

    Usage in management commands, tasks, or standalone functions:
        @with_openhexa_config
        def process_data(account, data, openhexa_config=None):
            openhexa_url, openhexa_token, workspace_slug, workspace = openhexa_config
            # ... rest of logic
    """

    @wraps(func)
    def wrapper(account, *args, **kwargs):
        config = get_openhexa_config(account)  # Raises ValidationError if invalid
        kwargs["openhexa_config"] = config
        return func(account, *args, **kwargs)

    return wrapper


def require_openhexa_config(func):
    """
    Decorator that ensures OpenHEXA config is available before executing the view method.

    The decorator extracts account from request.user, calls get_openhexa_config(),
    and injects the result as 'openhexa_config' kwarg.
    If configuration is invalid, returns a 422 error response.

    Usage in ViewSet methods:
        @require_openhexa_config
        def my_view(self, request, openhexa_config=None):
            openhexa_url, openhexa_token, workspace_slug, workspace = openhexa_config
            # ... rest of logic
    """

    @wraps(func)
    def wrapper(self, request, *args, **kwargs):
        try:
            # Extract account from user (iaso_profile is optional, but account is required on profile)
            if not hasattr(request.user, "iaso_profile") or request.user.iaso_profile is None:
                logger.warning(f"User {request.user.id} has no iaso_profile")
                return Response({"error": _("User profile not found")}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)

            account = request.user.iaso_profile.account
            config = get_openhexa_config(account)
            kwargs["openhexa_config"] = config
            return func(self, request, *args, **kwargs)
        except ValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)

    return wrapper
