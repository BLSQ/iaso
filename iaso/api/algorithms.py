from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, viewsets

from iaso.api.common import HasPermission
from iaso.models import MatchingAlgorithm, Project
from iaso.permissions.core_permissions import CORE_LINKS_PERMISSION
from iaso.utils.doc import format_doc


class AlgorithmsSerializer(serializers.ModelSerializer):
    class Meta:
        model = MatchingAlgorithm
        fields = ["id", "name", "description", "created_at", "projects"]
        read_only_fields = ["created_at"]


@extend_schema(tags=["Algorithms"])
@format_doc(CORE_LINKS_PERMISSION=CORE_LINKS_PERMISSION)
class AlgorithmsViewSet(viewsets.ModelViewSet):
    """Algorithms API

    This API is restricted to authenticated users having the "{CORE_LINKS_PERMISSION}" permission

    GET /api/algorithms/
    """

    permission_classes = [permissions.IsAuthenticated, HasPermission(CORE_LINKS_PERMISSION)]

    serializer_class = AlgorithmsSerializer
    http_method_names = ["get", "post", "put", "head", "options", "trace", "delete"]

    def get_queryset(self):
        user = self.request.user
        projects = Project.objects.filter(account=user.iaso_profile.account)
        algos = MatchingAlgorithm.objects.filter(Q(projects__in=projects) | Q(projects=None)).order_by("id").distinct()
        return algos
