from rest_framework import serializers

from .models import Alert, AuditLog, Workspace, WorkspaceNotificationSettings


class WorkspaceSerializer(serializers.ModelSerializer):
    """A workspace with the caller's role in it."""

    role = serializers.CharField(source="caller_role", read_only=True)

    class Meta:
        model = Workspace
        fields = ["id", "name", "slug", "is_active", "role", "created_at", "updated_at"]


class AlertSerializer(serializers.ModelSerializer):
    class Meta:
        model = Alert
        fields = [
            "id",
            "kind",
            "summary",
            "detail",
            "source_type",
            "source_id",
            "is_resolved",
            "resolved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, allow_null=True)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "action",
            "actor_email",
            "target_type",
            "target_id",
            "metadata",
            "created_at",
        ]
        read_only_fields = fields


class WorkspaceCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    slug = serializers.SlugField(max_length=63, required=False, allow_blank=True)


class NotificationSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkspaceNotificationSettings
        fields = ["email_enabled", "webhook_url", "updated_at"]
        read_only_fields = ["updated_at"]


class NotificationSettingsUpdateSerializer(serializers.Serializer):
    email_enabled = serializers.BooleanField(required=False)
    webhook_url = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one notification setting.")
        return attrs
