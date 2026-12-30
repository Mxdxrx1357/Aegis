from rest_framework import serializers

from .models import SandboxRunRecord, Strategy, StrategyVersion, StrategyVersionApproval
from .services import version_content_hash, version_live_approval_status


def _approval(version):
    try:
        return version.live_approval
    except StrategyVersionApproval.DoesNotExist:
        return None


class StrategySerializer(serializers.ModelSerializer):
    """A strategy with its workspace and creator ids."""

    workspace_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    version_count = serializers.SerializerMethodField()

    def get_version_count(self, obj) -> int:
        return obj.versions.count()

    class Meta:
        model = Strategy
        fields = [
            "id",
            "workspace_id",
            "name",
            "description",
            "created_by_id",
            "version_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class StrategyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    description = serializers.CharField(required=False, allow_blank=True)


class StrategyFromTemplateSerializer(serializers.Serializer):
    template_id = serializers.CharField()
    name = serializers.CharField(max_length=150)


class StrategyTemplateSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField()
    code = serializers.CharField()
    parameters = serializers.JSONField()


class StrategyVersionSerializer(serializers.ModelSerializer):
    """An immutable strategy version."""

    strategy_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    content_hash = serializers.SerializerMethodField()
    live_approval_status = serializers.SerializerMethodField()
    live_approval_requested_by_email = serializers.SerializerMethodField()
    live_approval_requested_at = serializers.SerializerMethodField()
    live_approval_approved_by_email = serializers.SerializerMethodField()
    live_approval_approved_at = serializers.SerializerMethodField()
    live_approval_rejection_reason = serializers.SerializerMethodField()

    class Meta:
        model = StrategyVersion
        fields = [
            "id",
            "strategy_id",
            "version",
            "code",
            "parameters",
            "created_by_id",
            "created_at",
            "content_hash",
            "live_approval_status",
            "live_approval_requested_by_email",
            "live_approval_requested_at",
            "live_approval_approved_by_email",
            "live_approval_approved_at",
            "live_approval_rejection_reason",
        ]
        read_only_fields = fields

    def get_content_hash(self, obj):
        return version_content_hash(obj)

    def get_live_approval_status(self, obj):
        return version_live_approval_status(obj)

    def get_live_approval_requested_by_email(self, obj):
        approval = _approval(obj)
        return approval.requested_by.email if approval and approval.requested_by_id else None

    def get_live_approval_requested_at(self, obj):
        approval = _approval(obj)
        return approval.requested_at if approval else None

    def get_live_approval_approved_by_email(self, obj):
        approval = _approval(obj)
        return approval.approved_by.email if approval and approval.approved_by_id else None

    def get_live_approval_approved_at(self, obj):
        approval = _approval(obj)
        return approval.approved_at if approval else None

    def get_live_approval_rejection_reason(self, obj):
        approval = _approval(obj)
        return approval.rejection_reason if approval else ""


class StrategyVersionCreateSerializer(serializers.Serializer):
    # Code is stored exactly as sent; whitespace-only code is rejected by the
    # service so the error shape stays the same.
    code = serializers.CharField(trim_whitespace=False)
    parameters = serializers.JSONField(required=False)


class StrategyRunSerializer(serializers.Serializer):
    prices = serializers.ListField(child=serializers.FloatField(), allow_empty=False)
    parameters = serializers.DictField(required=False)


class StrategyRunRecordSerializer(serializers.ModelSerializer):
    """One recorded sandbox run of a strategy version."""

    strategy_version_id = serializers.UUIDField(read_only=True, allow_null=True)
    duration_ms = serializers.SerializerMethodField()

    class Meta:
        model = SandboxRunRecord
        fields = [
            "id",
            "strategy_version_id",
            "trigger",
            "status",
            "error",
            "started_at",
            "finished_at",
            "duration_ms",
        ]
        read_only_fields = fields

    def get_duration_ms(self, obj):
        if obj.finished_at is None:
            return None
        return max(0, int((obj.finished_at - obj.started_at).total_seconds() * 1000))
