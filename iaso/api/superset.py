import requests

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from iaso.api.permission_checks import AuthenticationEnforcedPermission


@extend_schema(tags=["Superset token"])
class SupersetTokenViewSet(viewsets.ViewSet):
    """
    POST /api/superset/token

    This endpoint creates a "guest token" to embed private Superset dashboards
    in an iframe in Iaso (typically via a "Page")

    See:
    https://www.npmjs.com/package/@superset-ui/embedded-sdk
    """

    permission_classes = [AuthenticationEnforcedPermission, AllowAny]

    def create(self, request):
        dashboard_id = request.data.get("dashboard_id")

        if not dashboard_id:
            return Response({"error": "dashboard_id required"}, status=status.HTTP_400_BAD_REQUEST)

        base_url = settings.SUPERSET_URL

        if not base_url:
            return Response({"error": "no superset configured"}, status=status.HTTP_404_NOT_FOUND)

        headers = {"Content-Type": "application/json"}

        # Log in to Superset to get access_token
        payload = {
            "username": settings.SUPERSET_ADMIN_USERNAME,
            "password": settings.SUPERSET_ADMIN_PASSWORD,
            "provider": "db",
            "refresh": True,
        }
        response = requests.post(base_url + "/api/v1/security/login", json=payload, headers=headers)
        access_token = response.json()["access_token"]
        headers["Authorization"] = f"Bearer {access_token}"

        # Fetch CSRF token
        response = requests.get(base_url + "/api/v1/security/csrf_token/", headers=headers)
        headers["X-CSRF-TOKEN"] = response.json()["result"]
        headers["Cookie"] = response.headers.get("Set-Cookie")
        headers["Referer"] = base_url

        row_level_security_clauses = []

        # Fetch Guest token
        if hasattr(request, "user") and request.user.is_authenticated:
            current_user = request.user
            user_data = {
                "username": current_user.username,
                "first_name": current_user.first_name,
                "last_name": current_user.last_name,
            }
            # Restrict trypelim users to the rows of their own coordination: Superset adds this clause to every
            # query of the embedded dashboard, so a user can't read the figures of another coordination. Read the
            # profile with getattr because it only exists when the trypelim plugin is active and set up for the user.
            trypelim_profile = getattr(current_user, "trypelim_profile", None)
            if trypelim_profile and trypelim_profile.coordination:
                coordination_name = trypelim_profile.coordination.name.replace("'", "''")
                row_level_security_clauses = [{"clause": f"\"Coordination\"='{coordination_name}'"}]
        else:
            user_data = {
                "username": "guest",
                "first_name": "Guest",
                "last_name": "",
            }

        payload = {
            "user": user_data,
            "resources": [{"type": "dashboard", "id": dashboard_id}],
            "rls": row_level_security_clauses,
        }

        response = requests.post(base_url + "/api/v1/security/guest_token/", json=payload, headers=headers)
        guest_token = response.json()["token"]

        return Response({"token": guest_token}, status=status.HTTP_201_CREATED)
