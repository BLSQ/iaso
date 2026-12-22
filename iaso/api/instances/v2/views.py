from collections.abc import Iterable
from copy import copy
from typing import Any, Optional

from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.generics import get_object_or_404
from rest_framework.renderers import JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response

from hat.api_import.models import APIImport
from iaso.api.instances.v2.audit import finish_audit, start_audit
from iaso.api.instances.v2.common import Batch, InstanceError, not_checked
from iaso.api.instances.v2.creation import (
    PreparedInstance,
    prepare_instance,
    recheck_under_lock,
    save_instances,
    sent_uuids,
)
from iaso.api.instances.v2.edition import PreparedPatch, prepare_patch, save_patch
from iaso.api.instances.v2.permissions import HasInstancesReadPermission, HasInstancesUpdatePermission
from iaso.api.instances.v2.schema import (
    CREATE_EXAMPLES,
    CREATE_MULTIPART,
    DRY_RUN_PARAMETER,
    PATCH_EXAMPLES,
    PATCH_MULTIPART,
    RETRIEVE_EXAMPLES,
)
from iaso.api.instances.v2.serializers import (
    InstancesV2CreateMultipartSerializer,
    InstancesV2CreateResponseSerializer,
    InstancesV2CreateSerializer,
    InstanceV2CreateSerializer,
    InstanceV2ErrorsResponseSerializer,
    InstanceV2PatchMultipartSerializer,
    InstanceV2PatchResponseSerializer,
    InstanceV2PatchSerializer,
    InstanceV2Serializer,
)
from iaso.models import Instance
from iaso.odk.instance_editor import InstanceEditorUnavailable
from iaso.utils.pii import get_allowed_fields


class DryRunSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField(default=False)


NOT_AUTHENTICATED = OpenApiResponse(description="Not authenticated")
NO_PERMISSION = OpenApiResponse(description="Without the permission to edit submissions")


@extend_schema(tags=["Instances", "v2"])
class InstancesV2ViewSet(viewsets.GenericViewSet):
    """Instances (form submissions) written from their flat content (`Instance.json` shape) instead of their XML: the
    XML is built and checked by odk_cli, as ODK Collect would. The guide: `write_instances_with_the_api_v2` in the docs."""

    permission_classes = [permissions.IsAuthenticated, HasInstancesUpdatePermission]
    serializer_class = InstanceV2Serializer
    renderer_classes = [JSONRenderer]

    def get_permissions(self):
        if self.action == "retrieve":
            return [permissions.IsAuthenticated(), HasInstancesReadPermission()]
        return super().get_permissions()

    def get_queryset(self):
        user = self.request.user
        # without its content (a mobile upload half done), an instance has nothing to read back
        return (
            Instance.objects.filter_for_user(user)
            .filter_on_user_projects(user)
            .filter(json__isnull=False)
            .select_related("form")
        )

    @extend_schema(
        responses={
            200: InstanceV2Serializer,
            401: NOT_AUTHENTICATED,
            403: OpenApiResponse(description="Without the permission to read submissions"),
            404: OpenApiResponse(description="No such instance for this user"),
        },
        examples=RETRIEVE_EXAMPLES,
    )
    def retrieve(self, request: Request, pk=None) -> Response:
        """An instance in the shape `POST` and `PATCH` take: `content` is its flat content (`Instance.json`), with
        `_version`; `updated_at`, to detect a concurrent change; `hidden_fields`, the questions removed from `content`
        (personal data, without the permission to see it)."""
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(
        request={
            "application/json": InstanceV2PatchSerializer,
            "multipart/form-data": PATCH_MULTIPART,
        },
        parameters=[DRY_RUN_PARAMETER],
        responses={
            200: OpenApiResponse(
                InstanceV2PatchResponseSerializer, description="Saved; dry_run: the instance as it would be"
            ),
            400: OpenApiResponse(InstanceV2ErrorsResponseSerializer, description="Refused: nothing was saved"),
            401: NOT_AUTHENTICATED,
            403: OpenApiResponse(
                description="Without the permission to edit submissions, or to see the form's personal data, or the "
                "instance is locked"
            ),
            404: OpenApiResponse(description="No such instance for this user"),
        },
        examples=PATCH_EXAMPLES,
    )
    def partial_update(self, request: Request, pk=None) -> Response:
        """Changes an instance's org unit, period and content (a merge patch on its flat content), checked by odk_cli
        as an edit in ODK Collect: the instance must be valid afterwards, but for the problems it already had on
        questions the patch doesn't answer (reported in `warnings`).

        With files: as for `POST`; a binary answer can also name a file the instance has."""
        dry_run, data, files, errors = _read_request(request, InstanceV2PatchMultipartSerializer)
        if errors:
            return _refused_request(errors)
        api_import = start_audit(request, data, files, instance_id=pk)
        response, instance = self._partial_update(request, pk, data, files, dry_run)
        finish_audit(api_import, response, instance.project if instance else None)
        response.data["import_id"] = api_import.id
        return response

    def _partial_update(
        self, request: Request, pk, data: Any, files: dict[str, UploadedFile], dry_run: bool
    ) -> tuple[Response, Optional[Instance]]:
        """The response, and the instance when found."""
        body = InstanceV2PatchSerializer(data=data)
        if not body.is_valid():
            return _refused_request(_serializer_errors(body.errors)), None

        with transaction.atomic():
            queryset = self.get_queryset().select_related("form_version", "org_unit", "project")
            try:
                # DRF's: an id that isn't a number is a 404 too
                instance = get_object_or_404(queryset.select_for_update(of=("self",)), pk=pk)
            except Http404:
                return Response({"detail": "No such instance"}, status=status.HTTP_404_NOT_FOUND), None
            if not instance.can_user_modify(request.user):
                locked = Response(
                    {"detail": "This instance is locked by a higher level"}, status=status.HTTP_403_FORBIDDEN
                )
                return locked, instance
            if get_allowed_fields(instance.form, request.user) is not None:
                # not only its response: the errors and warnings quote answers, and a repeat is patched by position,
                # which `GET` shifts when it hides a whole repeat instance
                hidden = Response(
                    {"detail": "This form has personal data you can't see: you can't change its submissions"},
                    status=status.HTTP_403_FORBIDDEN,
                )
                return hidden, instance
            try:
                patch, errors = prepare_patch(request.user, instance, body.validated_data, files)
            except InstanceEditorUnavailable as failure:
                return _refused_request([not_checked(failure)]), instance
            if errors:
                return _refused_request(errors), instance
            warnings = [warning.as_json() for warning in patch.warnings]
            if dry_run:
                return Response({"instance": self.get_serializer(_preview(patch)).data, "warnings": warnings}), instance
            instance = save_patch(patch, request.user)
        return Response({"instance": self.get_serializer(instance).data, "warnings": warnings}), instance

    @extend_schema(
        request={
            "application/json": InstancesV2CreateSerializer,
            "multipart/form-data": CREATE_MULTIPART,
        },
        parameters=[DRY_RUN_PARAMETER],
        responses={
            201: OpenApiResponse(InstancesV2CreateResponseSerializer, description="Created"),
            200: OpenApiResponse(InstancesV2CreateResponseSerializer, description="dry_run: every instance is valid"),
            400: OpenApiResponse(
                PolymorphicProxySerializer(
                    component_name="InstancesV2CreateRefused",
                    serializers=[InstancesV2CreateResponseSerializer, InstanceV2ErrorsResponseSerializer],
                    resource_type_field_name=None,
                ),
                description="Refused, nothing was saved: `results` gives every instance's problems, `errors` the "
                "request's own (its body, its files)",
            ),
            401: NOT_AUTHENTICATED,
            403: NO_PERMISSION,
        },
        examples=CREATE_EXAMPLES,
    )
    def create(self, request: Request) -> Response:
        """Creates 1 to 100 instances, all or none: one refused instance refuses the whole request. Each one is
        checked by odk_cli as ODK Collect would: required questions, constraints, relevance, choices; the form's
        calculations are computed by the server.

        With files (images, documents...): multipart, the JSON in a `payload` part, one part per file; a binary
        question's answer is the name of its part.

        The same instance sent again with its `uuid` answers `unchanged` (a retry after a timeout is safe), with anything
        different `CONFLICT`.
        Every request is kept, refused or not, as an API import (`import_id`)."""
        dry_run, data, files, errors = _read_request(request, InstancesV2CreateMultipartSerializer)
        if errors:
            return _refused_request(errors)
        api_import = start_audit(request, data, files)
        batch = Batch(request.user, files)
        response = self._create(request, batch, data, dry_run, api_import)
        finish_audit(api_import, response, batch.project)
        response.data["import_id"] = api_import.id
        return response

    def _create(self, request: Request, batch: Batch, data: Any, dry_run: bool, api_import: APIImport) -> Response:
        body = InstancesV2CreateSerializer(data=data)
        if not body.is_valid():
            return _refused_request(_serializer_errors(body.errors))
        results: list[dict[str, Any]] = []
        prepared: list[PreparedInstance] = []
        batch.prefetch_instances(sent_uuids(body.validated_data["instances"]))
        for index, item in enumerate(body.validated_data["instances"]):
            ref = item["ref"] if isinstance(item.get("ref"), str) else str(index)
            envelope = InstanceV2CreateSerializer(data=item)
            if not envelope.is_valid():
                results.append(_refused(ref, list(_serializer_errors(envelope.errors))))
                continue
            try:
                prepared_instance, errors = prepare_instance(batch, ref, envelope.validated_data)
            except InstanceEditorUnavailable as failure:
                # the next ones aren't checked: odk_cli would most likely fail on them too
                results.append(_refused(ref, [not_checked(failure)]))
                break
            if errors:
                results.append(_refused(ref, errors))
                continue
            prepared.append(prepared_instance)
            results.append({"ref": ref, "status": "valid"})

        if len(prepared) < len(results):
            return Response({"results": results}, status=status.HTTP_400_BAD_REQUEST)
        if batch.unused_files():
            # every file sent must be one of an instance: a typo in an answer mustn't lose it silently
            return _refused_request(
                InstanceError("INVALID", name, "Not the answer of any instance") for name in batch.unused_files()
            )
        if dry_run:
            return Response(
                {"results": [_result(prepared_instance) for prepared_instance in prepared]}, status=status.HTTP_200_OK
            )

        with transaction.atomic():
            problems = recheck_under_lock(batch, prepared)
            if problems:
                # saved meanwhile by another request with another content: refused as if it had been first
                results = [
                    _refused(prepared_instance.ref, problems[prepared_instance.ref])
                    if prepared_instance.ref in problems
                    else _result(prepared_instance)
                    for prepared_instance in prepared
                ]
                return Response({"results": results}, status=status.HTTP_400_BAD_REQUEST)
            instances = save_instances(prepared, request.user, api_import, batch.form_versions_cache)
        return Response(
            {
                "results": [
                    {**_result(prepared_instance), "status": prepared_instance.status, "id": instance.id}
                    for prepared_instance, instance in zip(prepared, instances)
                ]
            },
            status=status.HTTP_201_CREATED,
        )


def _read_request(
    request: Request, multipart_serializer
) -> tuple[bool, Any, dict[str, UploadedFile], list[InstanceError]]:
    """`dry_run`, the JSON body and the files by name (multipart: the JSON in a `payload` part), or the problems."""
    query = DryRunSerializer(data=request.query_params)
    if not query.is_valid():
        return False, None, {}, list(_serializer_errors(query.errors))
    dry_run = query.validated_data["dry_run"]
    if not request.content_type.startswith("multipart/"):
        return dry_run, request.data, {}, []
    multipart = multipart_serializer(data=request.data)
    if not multipart.is_valid():
        return dry_run, None, {}, list(_serializer_errors(multipart.errors))
    return dry_run, multipart.validated_data["payload"], {name: request.FILES[name] for name in request.FILES}, []


def _refused_request(errors: Iterable[InstanceError]) -> Response:
    return Response({"errors": [error.as_json() for error in errors]}, status=status.HTTP_400_BAD_REQUEST)


def _preview(patch: PreparedPatch) -> Instance:
    """The instance as the patch would save it, nothing saved."""
    instance = copy(patch.instance)
    if patch.org_unit is not None:
        instance.org_unit = patch.org_unit
    if patch.period_changed:
        instance.period = patch.period
    if patch.json is not None:
        instance.json = patch.json
    return instance


def _result(prepared_instance: PreparedInstance) -> dict[str, Any]:
    result = {
        "ref": prepared_instance.ref,
        "status": "valid",
        "uuid": prepared_instance.uuid,
        "form_version": prepared_instance.form_version.version_id,
    }
    if prepared_instance.entity:
        result["entity_uuid"] = prepared_instance.entity[0]
    if prepared_instance.warnings:
        result["warnings"] = [warning.as_json() for warning in prepared_instance.warnings]
    return result


def _refused(ref: str, errors: list[InstanceError]) -> dict[str, Any]:
    return {"ref": ref, "status": "refused", "errors": [error.as_json() for error in errors]}


def _serializer_errors(errors: Any, prefix: str = ""):
    """DRF's nested errors as `InstanceError`s, `field` as a dotted path (`location.latitude`)."""
    if isinstance(errors, dict):
        for name, value in errors.items():
            yield from _serializer_errors(value, f"{prefix}.{name}" if prefix else name)
    elif isinstance(errors, list):
        for value in errors:
            if isinstance(value, (dict, list)):
                yield from _serializer_errors(value, prefix)
            else:
                yield InstanceError("INVALID", prefix or None, str(value))
