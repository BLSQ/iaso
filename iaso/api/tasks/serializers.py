from typing import Optional

from django.utils import timezone
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from iaso.api.common import TimestampField, UserSerializer
from iaso.models.base import ERRORED, KILLED, RUNNING, SUCCESS
from iaso.models.task import Task, TaskLog


class TaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task

        # Do not include the params, it can contain sensitive information such as passwords
        fields = [
            "id",
            "created_at",
            "started_at",
            "ended_at",
            "progress_value",
            "end_value",
            "created_by",
            "launcher",
            "result",
            "status",
            "name",
            "should_be_killed",
            "progress_message",
            "external",
            "heartbeat_at",
        ]

        read_only_fields = ["launcher_name", "external"]

    created_by = UserSerializer(read_only=True, allow_null=True)
    launcher = UserSerializer(read_only=True, allow_null=True)
    ended_at = TimestampField(read_only=True, allow_null=True)
    created_at = TimestampField(read_only=True)
    started_at = TimestampField(read_only=True, allow_null=True)
    heartbeat_at = serializers.SerializerMethodField(
        help_text="Last time the worker running the task reported it was alive. Null if no worker holds the task."
    )

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_heartbeat_at(self, task) -> Optional[float]:
        lease = getattr(task, "lease", None)
        return lease.heartbeat_at.timestamp() if lease else None

    def update(self, task, validated_data):
        if validated_data["should_be_killed"] is not None:
            task.should_be_killed = validated_data["should_be_killed"]
            if task.external:
                task.status = KILLED
            task.save()
        return task


class DeploymentStatusTaskSerializer(serializers.ModelSerializer):
    launcher = serializers.CharField(source="launcher.username", allow_null=True)
    created_at = TimestampField(read_only=True)
    started_at = TimestampField(read_only=True)

    class Meta:
        model = Task
        fields = ["id", "name", "status", "created_at", "started_at", "launcher"]
        read_only_fields = fields


class DeploymentStatusTaskGroupSerializer(serializers.Serializer):
    name = serializers.CharField(read_only=True)
    QUEUED = serializers.IntegerField(read_only=True)
    RUNNING = serializers.IntegerField(read_only=True)
    tasks = DeploymentStatusTaskSerializer(many=True, read_only=True)


class DeploymentStatusSerializer(serializers.Serializer):
    can_deploy = serializers.BooleanField(read_only=True)
    blocking_tasks_count = serializers.IntegerField(read_only=True)
    statuses = serializers.DictField(child=serializers.IntegerField(), read_only=True)
    blocking_tasks = DeploymentStatusTaskGroupSerializer(many=True, read_only=True)


class TaskPresignedUrlSerializer(serializers.Serializer):
    presigned_url = serializers.URLField(
        read_only=True,
        allow_null=True,
        help_text="Temporary URL to download the file produced by the task. Null if the file has expired.",
    )
    expires_at = serializers.DateTimeField(
        read_only=True,
        allow_null=True,
        help_text="Date after which the file can no longer be downloaded. Null if the file does not expire.",
    )


class ExternalTaskSerializer(TaskSerializer):
    def update(self, task, validated_data):
        has_progress_message = validated_data.get("progress_message", None) is not None
        has_status = validated_data.get("status", None) is not None
        has_progress_value = validated_data.get("progress_value", None) is not None
        has_end_value = validated_data.get("end_value", None) is not None
        if (has_status or has_progress_value or has_progress_message or has_end_value) and not task.external:
            raise serializers.ValidationError({"external": "Cannot modify non external tasks"})
        if validated_data.get("should_be_killed", None) is not None:
            task.should_be_killed = validated_data["should_be_killed"]
            if validated_data["should_be_killed"]:
                task.status = KILLED
        if has_status:
            task.status = validated_data["status"]
            if (
                validated_data["status"] == SUCCESS
                or validated_data["status"] == ERRORED
                or validated_data["status"] == KILLED
            ):
                task.ended_at = timezone.now()
        if has_progress_message:
            task.progress_message = validated_data["progress_message"]
        if has_progress_value:
            task.progress_value = validated_data["progress_value"]
        if has_end_value:
            task.end_value = validated_data["end_value"]
        task.save()
        return task


class ExternalTaskPostSerializer(serializers.Serializer):
    slug = serializers.CharField()
    config = data = serializers.JSONField()
    id_field = data = serializers.JSONField()

    def validate(self, attrs):
        validated_data = super().validate(attrs)
        request = self.context["request"]
        slug = request.data.get("slug", None)
        config = request.data.get("config", None)
        id_field = request.data.get("id_field", {})
        error = {}

        if slug is None:
            error["slug"] = "This field is mandatory"

        id_field_count = len(id_field.keys())
        if id_field_count > 1:
            error["non_field_errors"] = f"id_field should only have one property, got {id_field_count}"

        if error:
            raise serializers.ValidationError(error)

        res = {**validated_data}
        res["slug"] = slugify(slug)
        res["config"] = config
        res["id_field"] = id_field
        return res

    def create(self, validated_data):
        request = self.context["request"]
        user = request.user
        name = (
            f"{validated_data['slug']}-{next(iter(validated_data['id_field'].values()))}"
            if validated_data.get("id_field", None)
            else f"{validated_data['slug']}"
        )
        task = Task.objects.create(
            created_by=user,
            launcher=user,
            account=user.iaso_profile.account,
            name=name,
            status=RUNNING,
            external=True,
            started_at=timezone.now(),
            should_be_killed=False,
        )
        task.save()
        return task


class TaskLogSerializer(serializers.Serializer):
    created_at = TimestampField()
    message = serializers.CharField()

    class Meta:
        model = TaskLog
        fields = ["created_at", "message"]
        read_only_fields = ["created_at", "message"]


class TaskLogsQueryParamsSerializer(serializers.Serializer):
    order = serializers.ChoiceField(
        choices=["created_at", "-created_at", "id", "-id"], default="created_at", required=False
    )
