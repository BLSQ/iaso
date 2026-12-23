import datetime
import typing

from decimal import Decimal

import django_filters

from django.core.files.uploadedfile import UploadedFile
from django.db.models import Count, Q, QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import parsers, permissions, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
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
from .common import ChoiceInFilter, ModelViewSet, TimestampField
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


class FormAttachmentFilter(django_filters.FilterSet):
    form_id = django_filters.NumberFilter(method="filter_form_id", help_text="404 if the form doesn't exist")
    search = django_filters.CharFilter(
        field_name="name", lookup_expr="icontains", help_text="Text contained in the name, case insensitive"
    )
    created_in = django_filters.DateFilter(
        method="filter_created_in",
        input_formats=["%Y-%m-%d"],
        help_text="Attachments created or updated on that day (yyyy-MM-dd, UTC)",
    )
    file_type = ChoiceInFilter(
        method="filter_file_type",
        choices=[(file_type, file_type) for file_type in ATTACHMENT_FILE_TYPE_EXTENSIONS],
        help_text="One or several file types, separated by commas",
    )
    order = django_filters.OrderingFilter(
        fields=[(field, field) for field in ATTACHMENT_ORDER_FIELDS],
        help_text=f'Fields to sort on, separated by commas, "-" for descending. Default: {ATTACHMENT_DEFAULT_ORDER}',
    )

    class Meta:
        model = FormAttachment
        fields = []

    @staticmethod
    def filter_form_id(queryset: QuerySet, _: str, form_id: Decimal) -> QuerySet:
        if not Form.objects.filter(id=form_id).exists():
            raise NotFound(f"Form not found for {form_id}")
        return queryset.filter(form_id=form_id)

    @staticmethod
    def filter_created_in(queryset: QuerySet, name: str, day: datetime.date) -> QuerySet:
        return queryset.filter(created_or_updated_on_day(day.isoformat(), name))

    @staticmethod
    def filter_file_type(queryset: QuerySet, _: str, file_types: list[str]) -> QuerySet:
        query = Q()
        for file_type in filter(None, file_types):  # "image," gives an empty value
            query |= file_type_filter(file_type)
        return queryset.filter(query)


class FormAttachmentCountsFilter(FormAttachmentFilter):
    """Same filters as the list, but `file_type` is only validated: each file type is counted, whichever is selected."""

    order = None

    @staticmethod
    def filter_file_type(queryset: QuerySet, _: str, file_types: list[str]) -> QuerySet:
        return queryset


APP_ID_PARAMETER = OpenApiParameter(
    APP_ID,
    location=OpenApiParameter.QUERY,
    description="Only the attachments of this project. Required for anonymous users, who get an empty list without it.",
)


class HasFormAttachmentPermission(HasFormPermission):
    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False

        ok_forms = Form.objects_include_deleted.filter_for_user_and_app_id(
            request.user, request.query_params.get("app_id")
        )

        return ok_forms.filter(id=obj.form_id).exists()


@extend_schema(tags=["Form attachments"])
@extend_schema_view(list=extend_schema(parameters=[APP_ID_PARAMETER]))
@format_doc(CORE_FORMS_PERMISSION=CORE_FORMS_PERMISSION)
class FormAttachmentsViewSet(ModelViewSet):
    """Form Attachments API

    Read-only methods are accessible to anonymous users. All other actions are restricted to authenticated users
    having the "{CORE_FORMS_PERMISSION}" permission.

    GET /api/formattachments/?form_id=<form_id>
    GET /api/formattachments/?form_id=<form_id>&created_in=<yyyy-MM-dd>
    GET /api/formattachments/?form_id=<form_id>&search=<text>
    GET /api/formattachments/?form_id=<form_id>&file_type=<image,document,audio,video>
    GET /api/formattachments/?form_id=<form_id>&order=<-updated_at,name,...>
    GET /api/formattachments/counts/?form_id=<form_id>
    GET /api/formattachments/<id>/
    POST /api/formattachments/
    DELETE /api/formattachments/<id>/
    """

    permission_classes = [AuthenticationEnforcedPermission, HasFormAttachmentPermission]
    serializer_class = FormAttachmentSerializer
    filterset_class = FormAttachmentFilter
    queryset = FormAttachment.objects.all()
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser)
    http_method_names = ["get", "post", "head", "delete", "options", "trace"]

    def get_queryset(self):
        app_id = self.request.query_params.get(APP_ID)
        if self.request.user.is_anonymous and app_id is not None:
            try:
                Project.objects.get_for_user_and_app_id(self.request.user, app_id)
            except Project.DoesNotExist:
                raise NotFound(f"Project not found for {app_id}") from None

        return FormAttachment.objects.filter_for_user_and_app_id(self.request.user, app_id).order_by(
            ATTACHMENT_DEFAULT_ORDER
        )

    @extend_schema(
        filters=True,
        parameters=[OpenApiParameter(APP_ID, description="Only the attachments of this project")],
        responses={200: FormAttachmentsCountsSerializer},
    )
    @action(
        detail=False,
        methods=["get"],
        filterset_class=FormAttachmentCountsFilter,
        permission_classes=[AuthenticationEnforcedPermission, permissions.IsAuthenticated, HasFormAttachmentPermission],
    )
    def counts(self, request):
        """Number of attachments in total and per file type, in one query. Used by the file type tiles.

        Unlike the list, not accessible to anonymous users.
        """
        queryset = self.filter_queryset(self.get_queryset())
        counts = queryset.aggregate(
            all=Count("id"),
            **{
                file_type: Count("id", filter=file_type_filter(file_type))
                for file_type in ATTACHMENT_FILE_TYPE_EXTENSIONS
            },
        )
        return Response(FormAttachmentsCountsSerializer(counts).data)
