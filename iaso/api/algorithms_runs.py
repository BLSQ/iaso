import importlib

from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, permissions, viewsets
from rest_framework.response import Response

from iaso.api.common.permissions import ReadOnlyOrHasPermission
from iaso.models import AlgorithmRun, DataSource, MatchingAlgorithm, SourceVersion
from iaso.permissions.core_permissions import CORE_LINKS_PERMISSION
from iaso.utils.doc import format_doc


@extend_schema(tags=["Algorithm runs"])
@format_doc(CORE_LINKS_PERMISSION=CORE_LINKS_PERMISSION)
class AlgorithmsRunsViewSet(viewsets.ViewSet):
    """Algorithms runs API

    Reading the runs of the user's account is open to authenticated users (algorithm run pick list of the org unit
    details links tab). Launching and deleting require the "{CORE_LINKS_PERMISSION}" permission.

    GET /api/algorithmsruns/
    GET /api/algorithmsruns/<id>
    PUT /api/algorithmsruns/<id>
    DELETE /api/algorithmsruns/<id>
    """

    permission_classes = [permissions.IsAuthenticated, ReadOnlyOrHasPermission(CORE_LINKS_PERMISSION)]

    def get_queryset(self):
        sources = DataSource.objects.filter_for_user(self.request.user)
        return AlgorithmRun.objects.filter(version_1__data_source__in=sources, version_2__data_source__in=sources)

    def list(self, request):
        limit = request.GET.get("limit", None)
        page_offset = request.GET.get("page", 1)
        orders = request.GET.get("order", "created_at").split(",")
        algorithm_id = request.GET.get("algorithmId", None)
        origin = request.GET.get("origin", None)
        destination = request.GET.get("destination", None)
        origin_version = request.GET.get("originVersion", None)
        destination_version = request.GET.get("destinationVersion", None)
        launcher_id = request.GET.get("launcher", None)

        queryset = self.get_queryset()

        if algorithm_id:
            queryset = queryset.filter(algorithm__id=algorithm_id)
        if origin:
            queryset = queryset.filter(version_2__data_source__id=origin)
        if destination:
            queryset = queryset.filter(version_1__data_source__id=destination)
        if origin_version:
            queryset = queryset.filter(version_2__number=origin_version)
        if destination_version:
            queryset = queryset.filter(version_1__number=destination_version)
        if launcher_id:
            queryset = queryset.filter(launcher=launcher_id)

        queryset = queryset.order_by(*orders)

        if limit:
            limit = int(limit)
            page_offset = int(page_offset)

            paginator = Paginator(queryset, limit)
            res = {"count": paginator.count}
            if page_offset > paginator.num_pages:
                page_offset = paginator.num_pages
            page = paginator.page(page_offset)

            res["runs"] = [x.as_dict() for x in page.object_list]
            res["has_next"] = page.has_next()
            res["has_previous"] = page.has_previous()
            res["page"] = page_offset
            res["pages"] = paginator.num_pages
            res["limit"] = limit
            return Response(res)
        return Response([x.as_list() for x in queryset])

    def create(self, request):
        algo_id = request.data.get("algo")
        version_1 = request.data.get("destination")
        version_2 = request.data.get("source")
        launcher = self.request.user
        sources = DataSource.objects.filter_for_user(self.request.user)

        v1 = SourceVersion.objects.get(id=version_1)
        v2 = SourceVersion.objects.get(id=version_2)

        if v1.data_source not in sources or v2.data_source not in sources:
            raise exceptions.PermissionDenied()

        run = AlgorithmRun(algorithm_id=algo_id, version_1=v1, version_2=v2, launcher=launcher)
        run.save()
        return Response(run.as_dict())

    def retrieve(self, request, pk=None):
        run_item = get_object_or_404(self.get_queryset(), pk=pk)
        return Response(run_item.as_dict())

    def destroy(self, request, pk=None):
        run_item = get_object_or_404(self.get_queryset(), pk=pk)
        run_item.delete()
        return Response(True)

    def update(self, request, pk=None):
        algo_id = request.data.get("algoId", -1)
        source_origin_id = request.data.get("sourceOriginId", -1)
        version_origin = request.data.get("versionOrigin", -1)
        source_destination_id = request.data.get("sourceDestinationId", -1)
        version_destination = request.data.get("versionDestination", -1)

        algorithm = MatchingAlgorithm.objects.get(id=algo_id)
        sources = DataSource.objects.filter_for_user(self.request.user)
        source_1 = get_object_or_404(sources, id=source_origin_id)
        version_1 = SourceVersion.objects.get(number=version_origin, data_source=source_1)
        source_2 = get_object_or_404(sources, id=source_destination_id)
        version_2 = SourceVersion.objects.get(number=version_destination, data_source=source_2)
        algo_module = importlib.import_module(algorithm.name)
        algo = algo_module.Algorithm()
        algo.match(version_1, version_2, request.user)
        return Response(True)
