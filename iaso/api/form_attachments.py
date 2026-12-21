import typing

from django.core.files.uploadedfile import UploadedFile
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import parsers, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.fields import Field
from rest_framework.response import Response

from iaso.api.permission_checks import AuthenticationEnforcedPermission
from iaso.models import Form, FormAttachment, Project
from iaso.models.forms import form_attachment_upload_to
from iaso.permissions.core_permissions import CORE_FORMS_PERMISSION
from iaso.utils.dates import created_or_updated_on_day
from iaso.utils.encryption import calculate_md5
from iaso.utils.file_utils import AUDIO_EXTENSIONS, DOCUMENT_EXTENSIONS, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from iaso.utils.virus_scan.clamav import scan_uploaded_file_for_virus

from ..utils.doc import format_doc
from .common import ModelViewSet, TimestampField
from .forms.permissions import HasFormPermission
from .query_params import APP_ID


ATTACHMENT_FILE_TYPE_EXTENSIONS = {
    "image": IMAGE_EXTENSIONS,
    "document": DOCUMENT_EXTENSIONS,
    "audio": AUDIO_EXTENSIONS,
    "video": VIDEO_EXTENSIONS,
}


# Fields the list can be sorted on with `order` (prefix with "-" for descending, comma separated).
ATTACHMENT_ORDER_FIELDS = ["id", "name", "md5", "file_size", "created_at", "updated_at"]
ATTACHMENT_DEFAULT_ORDER = "updated_at"


def file_type_filter(file_type: str) -> Q:
    """Matches the attachments whose name ends with one of the extensions of the file type, case insensitive."""
    query = Q()
    for extension in ATTACHMENT_FILE_TYPE_EXTENSIONS[file_type]:
        query |= Q(name__iendswith=f".{extension}")
    return query


class FormAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FormAttachment
        fields = [
            "id",
            "name",
            "file",
            "file_size",
            "md5",
            "form_id",
            "created_at",
            "updated_at",
            "scan_result",
            "scan_timestamp",
        ]

    form_id: Field = serializers.PrimaryKeyRelatedField(source="form", queryset=Form.objects.all())
    file = serializers.FileField(required=True, allow_empty_file=False)  # field is not required in model
    name = serializers.CharField(read_only=True)
    md5 = serializers.CharField(read_only=True)
    created_at = TimestampField(read_only=True)
    updated_at = TimestampField(read_only=True)
    file_size = serializers.IntegerField(read_only=True)
    scan_result = serializers.SerializerMethodField()
    scan_timestamp = serializers.SerializerMethodField()

    def get_scan_result(self, obj: FormAttachment):
        return obj.file_scan_status

    def get_scan_timestamp(self, obj: FormAttachment):
        return obj.file_last_scan.timestamp() if obj.file_last_scan else None

    def validate(self, data: typing.MutableMapping):
        form: Form = data["form"]
        file: UploadedFile | None = data.get("file")
        if form is None:
            raise serializers.ValidationError("Form cannot be null")

        # validate form (access check)
        permission_checker = HasFormPermission()
        if not permission_checker.has_object_permission(self.context["request"], self.context["view"], form):
            raise serializers.ValidationError({"form_id": "Invalid form id"})

        if file:
            dummy_instance = FormAttachment(form=form)
            expected_path = form_attachment_upload_to(dummy_instance, file.name)

            if len(expected_path) > 512:
                raise serializers.ValidationError(
                    {
                        "file": f"The generated file path is too long ({len(expected_path)} characters). Please use a shorter file name."
                    }
                )

        return data

    def create(self, validated_data):
        form: Form = validated_data["form"]
        file: UploadedFile = validated_data["file"]

        scan_result, scan_timestamp = scan_uploaded_file_for_virus(file)
        try:
            previous_attachment = FormAttachment.objects.get(name=file.name, form=form)
            previous_attachment.file = file
            previous_attachment.md5 = calculate_md5(file)
            previous_attachment.file_scan_status = scan_result
            previous_attachment.file_last_scan = scan_timestamp
            previous_attachment.save()
            return previous_attachment
        except FormAttachment.DoesNotExist:
            return FormAttachment.objects.create(
                form=form,
                name=file.name,
                file=file,
                md5=calculate_md5(file),
                file_last_scan=scan_timestamp,
                file_scan_status=scan_result,
            )
        except Exception as e:
            # putting the error in an array to prevent front-end crash
            raise serializers.ValidationError({"file": [e]}) from e


class FormAttachmentsCountsSerializer(serializers.Serializer):
    """Response of `counts`: the number of attachments in total and per file type."""

    all = serializers.IntegerField()
    image = serializers.IntegerField()
    document = serializers.IntegerField()
    audio = serializers.IntegerField()
    video = serializers.IntegerField()


class HasFormAttachmentPermission(HasFormPermission):
    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False

        ok_forms = Form.objects_include_deleted.filter_for_user_and_app_id(
            request.user, request.query_params.get("app_id")
        )

        return ok_forms.filter(id=obj.form_id).exists()


@extend_schema(tags=["Form attachments"])
@format_doc(CORE_FORMS_PERMISSION=CORE_FORMS_PERMISSION)
class FormAttachmentsViewSet(ModelViewSet):
    """Form Attachments API

    Read-only methods are accessible to anonymous users. All other actions are restricted to authenticated users
    having the "{CORE_FORMS_PERMISSION}" permission.

    GET /api/formattachments/?form_id=<form_id>
    GET /api/formattachments/?form_id=<form_id>&created_in=<yyyy-MM-dd>
    GET /api/formattachments/?form_id=<form_id>&search=<text>
    GET /api/formattachments/?form_id=<form_id>&file_type=<image|document|audio|video>
    GET /api/formattachments/?form_id=<form_id>&order=<-updated_at|name|...>
    GET /api/formattachments/counts/?form_id=<form_id>
    GET /api/formattachments/<id>/
    POST /api/formattachments/
    DELETE /api/formattachments/<id>/
    """

    permission_classes = [AuthenticationEnforcedPermission, HasFormAttachmentPermission]
    serializer_class = FormAttachmentSerializer
    queryset = FormAttachment.objects.all()
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser)
    http_method_names = ["get", "post", "head", "delete", "options", "trace"]

    def get_queryset(self):
        queryset = self._get_filtered_queryset()

        file_type = self.request.query_params.get("file_type")
        if file_type:
            if file_type not in ATTACHMENT_FILE_TYPE_EXTENSIONS:
                raise ValidationError(
                    f"Parameter 'file_type' must be one of {', '.join(ATTACHMENT_FILE_TYPE_EXTENSIONS)}, received '{file_type}'"
                )
            queryset = queryset.filter(file_type_filter(file_type))

        queryset = queryset.order_by(*self._get_order())
        return queryset.distinct()

    def _get_order(self) -> list[str]:
        """The `order` param as a list of fields, restricted to ATTACHMENT_ORDER_FIELDS (400 otherwise)."""
        order_param = self.request.query_params.get("order") or ATTACHMENT_DEFAULT_ORDER
        orders = [order.strip() for order in order_param.split(",") if order.strip()]
        invalid_orders = [order for order in orders if order.removeprefix("-") not in ATTACHMENT_ORDER_FIELDS]
        if invalid_orders:
            raise ValidationError(
                f"Parameter 'order' must use the fields {', '.join(ATTACHMENT_ORDER_FIELDS)}, "
                f"received '{', '.join(invalid_orders)}'"
            )
        return orders or [ATTACHMENT_DEFAULT_ORDER]

    @extend_schema(responses={200: FormAttachmentsCountsSerializer})
    @action(detail=False, methods=["get"])
    def counts(self, request):
        """Number of attachments in total and per file type, in one query. Used by the file type tiles."""
        queryset = self._get_filtered_queryset()
        counts = queryset.aggregate(
            all=Count("id", distinct=True),
            **{
                file_type: Count("id", distinct=True, filter=file_type_filter(file_type))
                for file_type in ATTACHMENT_FILE_TYPE_EXTENSIONS
            },
        )
        return Response(FormAttachmentsCountsSerializer(counts).data)

    def _get_filtered_queryset(self):
        """The user's attachments, with every filter but `file_type` (form, search, created_in).

        `file_type` is left out because `counts` needs it: each file type tile counts its own
        type, whichever type is selected. `get_queryset` adds the `file_type` filter on top.
        """
        app_id = self.request.query_params.get(APP_ID)
        if self.request.user.is_anonymous:
            if app_id is not None:
                try:
                    Project.objects.get_for_user_and_app_id(self.request.user, app_id)
                    queryset = FormAttachment.objects.filter(form__projects__app_id=app_id)
                except Project.DoesNotExist:
                    raise NotFound(f"Project not found for {app_id}") from None
            else:
                queryset = FormAttachment.objects.none()

        else:
            profile = self.request.user.iaso_profile
            queryset = FormAttachment.objects.filter(form__projects__account=profile.account)
            if app_id is not None:
                queryset = queryset.filter(form__projects__app_id=app_id)

        # We don't send attachments for deleted forms
        queryset = queryset.filter(form__deleted_at=None)
        form_id = self.request.query_params.get("form_id", None)
        if form_id:
            try:
                Form.objects.get(id=form_id)
                queryset = queryset.filter(form__id=form_id)
            except Form.DoesNotExist:
                raise NotFound(f"Form not found for {form_id}") from None

        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(name__icontains=search)

        created_in = self.request.query_params.get("created_in")
        if created_in:
            queryset = queryset.filter(created_or_updated_on_day(created_in, "created_in"))
        return queryset

    def delete(self, request, pk=None):
        attachment: FormAttachment = FormAttachment.objects.get(id=pk)
        if attachment is None:
            raise NotFound("Form attachment not found")
        attachment.file.delete()
        attachment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
