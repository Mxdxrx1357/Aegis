from rest_framework import serializers

from apps.reporting.services import REPORT_SECTIONS

from .models import (
    Alert,
    AlertDelivery,
    ApiToken,
    AuditLog,
    Comment,
    Membership,
    ServiceHeartbeat,
    ShareLink,
    Workspace,
    WorkspaceInvitation,
    WorkspaceNotificationSettings,
)


class WorkspaceSerializer(serializers.ModelSerializer):
    """A workspace with the caller's role in it."""

    role = serializers.CharField(source="caller_role", read_only=True)

    class Meta:
        model = Workspace
        fields = [
            "id",
            "name",
            "slug",
            "is_active",
            "live_trading_paused",
            "role",
            "created_at",
            "updated_at",
        ]


class WorkspaceMemberSerializer(serializers.ModelSerializer):
    user_id = serializers.UUIDField(read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "user_id", "email", "full_name", "role", "created_at"]
        read_only_fields = fields


class WorkspaceMemberRoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Membership.Role.choices)


class WorkspaceInvitationSerializer(serializers.ModelSerializer):
    workspace_id = serializers.UUIDField(read_only=True)
    invited_by_email = serializers.EmailField(
        source="invited_by.email", read_only=True, allow_null=True
    )
    status = serializers.SerializerMethodField()

    def get_status(self, obj) -> str:
        from django.utils import timezone

        if obj.accepted_at is not None:
            return "accepted"
        if obj.expires_at <= timezone.now():
            return "expired"
        return "pending"

    class Meta:
        model = WorkspaceInvitation
        fields = [
            "id",
            "workspace_id",
            "email",
            "role",
            "status",
            "invited_by_email",
            "expires_at",
            "accepted_at",
            "created_at",
        ]
        read_only_fields = fields


class WorkspaceInvitationCreateSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    role = serializers.ChoiceField(
        choices=Membership.Role.choices, default=Membership.Role.MEMBER
    )

    def validate_email(self, value: str) -> str:
        return value.strip().lower()


class WorkspaceInvitationAcceptSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)


class AlertSerializer(serializers.ModelSerializer):
    severity = serializers.CharField(read_only=True)
    acknowledged_by_email = serializers.EmailField(
        source="acknowledged_by.email", read_only=True, allow_null=True
    )
    assigned_to_email = serializers.EmailField(
        source="assigned_to.email", read_only=True, allow_null=True
    )
    is_read = serializers.SerializerMethodField()

    def get_is_read(self, obj) -> bool:
        read_ids = self.context.get("read_alert_ids")
        if read_ids is not None:
            return str(obj.id) in read_ids
        return False

    class Meta:
        model = Alert
        fields = [
            "id",
            "kind",
            "severity",
            "summary",
            "detail",
            "source_type",
            "source_id",
            "request_id",
            "is_resolved",
            "resolved_at",
            "acknowledged_at",
            "acknowledged_by_email",
            "snoozed_until",
            "assigned_to",
            "assigned_to_email",
            "escalated_at",
            "is_read",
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


class AlertDeliverySerializer(serializers.ModelSerializer):
    alert_summary = serializers.CharField(source="alert.summary", read_only=True)
    alert_kind = serializers.CharField(source="alert.kind", read_only=True)
    alert_severity = serializers.CharField(source="alert.severity", read_only=True)

    class Meta:
        model = AlertDelivery
        fields = [
            "id",
            "alert_id",
            "alert_summary",
            "alert_kind",
            "alert_severity",
            "channel",
            "event",
            "recipient",
            "status",
            "error",
            "attempt_count",
            "last_attempt_at",
            "next_attempt_at",
            "sent_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class NotificationSettingsSerializer(serializers.ModelSerializer):
    quiet_hours_start = serializers.TimeField(
        format="%H:%M", allow_null=True, required=False
    )
    quiet_hours_end = serializers.TimeField(
        format="%H:%M", allow_null=True, required=False
    )

    class Meta:
        model = WorkspaceNotificationSettings
        fields = [
            "email_enabled",
            "webhook_url",
            "telegram_chat_id",
            "quiet_hours_start",
            "quiet_hours_end",
            "email_min_severity",
            "webhook_min_severity",
            "escalation_minutes",
            "webhook_format",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]


class NotificationSettingsUpdateSerializer(serializers.Serializer):
    email_enabled = serializers.BooleanField(required=False)
    webhook_url = serializers.CharField(max_length=500, required=False, allow_blank=True)
    quiet_hours_start = serializers.TimeField(
        format="%H:%M", required=False, allow_null=True
    )
    quiet_hours_end = serializers.TimeField(
        format="%H:%M", required=False, allow_null=True
    )
    email_min_severity = serializers.ChoiceField(
        choices=Alert.Severity.choices, required=False
    )
    webhook_min_severity = serializers.ChoiceField(
        choices=Alert.Severity.choices, required=False
    )
    escalation_minutes = serializers.IntegerField(
        required=False, min_value=0, max_value=1440
    )
    webhook_format = serializers.ChoiceField(
        choices=["auto", "generic", "slack", "discord", "teams", "telegram"], required=False
    )
    telegram_chat_id = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one notification setting.")
        return attrs


class AlertSnoozeSerializer(serializers.Serializer):
    snoozed_until = serializers.DateTimeField()


class AlertAssignSerializer(serializers.Serializer):
    assigned_to = serializers.UUIDField(required=False, allow_null=True)


class ApiTokenSerializer(serializers.ModelSerializer):
    created_by_email = serializers.EmailField(
        source="created_by.email", read_only=True, allow_null=True
    )
    status = serializers.SerializerMethodField()

    def get_status(self, obj) -> str:
        from django.utils import timezone

        if obj.revoked_at is not None:
            return "revoked"
        if obj.expires_at is not None and obj.expires_at <= timezone.now():
            return "expired"
        return "active"

    class Meta:
        model = ApiToken
        fields = [
            "id",
            "workspace_id",
            "name",
            "prefix",
            "scopes",
            "status",
            "expires_at",
            "revoked_at",
            "last_used_at",
            "request_count",
            "error_count",
            "rate_limit_per_minute",
            "expiry_reminder_sent_at",
            "created_by_email",
            "created_at",
        ]
        read_only_fields = fields


class ApiTokenCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    scopes = serializers.ListField(
        child=serializers.ChoiceField(choices=ApiToken.SCOPE_CHOICES),
        required=False,
        allow_empty=False,
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
    rate_limit_per_minute = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=100000
    )

    def validate_expires_at(self, value):
        from django.utils import timezone

        if value is not None and value <= timezone.now():
            raise serializers.ValidationError("Expiry must be in the future.")
        return value


class ApiTokenUpdateSerializer(serializers.Serializer):
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
    rate_limit_per_minute = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=100000
    )

    def validate(self, attrs):
        if "expires_at" not in attrs and "rate_limit_per_minute" not in attrs:
            raise serializers.ValidationError(
                "Provide expires_at or rate_limit_per_minute."
            )
        return attrs

    def validate_expires_at(self, value):
        from django.utils import timezone

        if value is not None and value <= timezone.now():
            raise serializers.ValidationError("Expiry must be in the future.")
        return value


class ServiceHeartbeatSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceHeartbeat
        fields = ["service", "last_seen", "detail", "updated_at"]
        read_only_fields = fields


class CommentSerializer(serializers.ModelSerializer):
    author_email = serializers.EmailField(source="author.email", read_only=True, allow_null=True)

    class Meta:
        model = Comment
        fields = ["id", "author_email", "target_type", "target_id", "body", "created_at", "updated_at"]
        read_only_fields = ["id", "author_email", "target_type", "target_id", "created_at", "updated_at"]


class CommentCreateSerializer(serializers.Serializer):
    target_type = serializers.ChoiceField(choices=Comment.TargetType.choices)
    target_id = serializers.UUIDField()
    body = serializers.CharField(max_length=2000)

    def validate_body(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Comment cannot be empty.")
        return cleaned


class ShareLinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShareLink
        fields = ["id", "backtest_run_id", "section", "expires_at", "revoked_at", "created_at"]
        read_only_fields = fields


class ShareLinkCreateSerializer(serializers.Serializer):
    backtest_run_id = serializers.UUIDField(required=False, allow_null=True)
    section = serializers.ChoiceField(
        choices=REPORT_SECTIONS,
        required=False,
        allow_blank=True,
    )
    expires_in_days = serializers.IntegerField(required=False, min_value=1, max_value=90, default=7)

    def validate(self, attrs):
        has_run = attrs.get("backtest_run_id") is not None
        has_section = bool(attrs.get("section"))
        if not has_run and not has_section:
            raise serializers.ValidationError("Provide backtest_run_id or section.")
        if has_run and has_section:
            raise serializers.ValidationError("Provide only one of backtest_run_id or section.")
        return attrs
