from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.response import Response

from iaso.api.common import HasPermission
from iaso.api.tasks.serializers import TaskSerializer
from iaso.models import Project
from iaso.permissions.core_permissions import CORE_MOBILE_APP_OFFLINE_SETUP_PERMISSION
from iaso.tasks.export_mobile_app_setup_for_user import export_mobile_app_setup_for_user


class ExportMobileSetupSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(required=True)
    project_id = serializers.IntegerField(required=True)
    password = serializers.CharField(required=True)
    # Forwarded to the task as is. Used by plugins (trypelim).
    options = serializers.DictField(required=False, default=dict)

    def validate_password(self, password):
        validate_password(password)
        return password

    def validate(self, attrs):
        """The user and the project must be in the account of the user creating the export, and the user must have
        access to the project."""
        account = self.context["request"].user.iaso_profile.account

        user = User.objects.filter(id=attrs["user_id"], iaso_profile__account=account).first()
        if user is None:
            raise serializers.ValidationError({"user_id": "User not found."})

        project = Project.objects.filter(id=attrs["project_id"], account=account).first()
        if project is None:
            raise serializers.ValidationError({"project_id": "Project not found."})

        # A user without projects has access to all the projects of the account.
        user_projects = user.iaso_profile.projects
        if user_projects.exists() and not user_projects.filter(id=project.id).exists():
            raise serializers.ValidationError({"project_id": "The user doesn't have access to this project."})

        return attrs


@extend_schema(tags=["Export mobile setup", "Tasks"])
class ExportMobileSetupViewSet(viewsets.ViewSet):
    """Export mobile app setup"""

    permission_classes = [
        permissions.IsAuthenticated,
        HasPermission(CORE_MOBILE_APP_OFFLINE_SETUP_PERMISSION),
    ]

    def create(self, request):
        serializer = ExportMobileSetupSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        task = export_mobile_app_setup_for_user(
            user_id=serializer.validated_data["user_id"],
            project_id=serializer.validated_data["project_id"],
            password=serializer.validated_data["password"],
            options=serializer.validated_data["options"],
            user=request.user,
        )

        return Response(
            {"task": TaskSerializer(instance=task).data},
            status=status.HTTP_201_CREATED,
        )
