from rest_framework import serializers

from .models import Strategy, StrategyVersion


class StrategySerializer(serializers.ModelSerializer):
    """A strategy with its workspace and creator ids."""

    workspace_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = Strategy
        fields = [
            "id",
            "workspace_id",
            "name",
            "description",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class StrategyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    description = serializers.CharField(required=False, allow_blank=True)


class StrategyVersionSerializer(serializers.ModelSerializer):
    """An immutable strategy version."""

    strategy_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)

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
        ]
        read_only_fields = fields


class StrategyVersionCreateSerializer(serializers.Serializer):
    # Code is stored exactly as sent; whitespace-only code is rejected by the
    # service so the error shape stays the same.
    code = serializers.CharField(trim_whitespace=False)
    parameters = serializers.JSONField(required=False)


class StrategyRunSerializer(serializers.Serializer):
    prices = serializers.ListField(child=serializers.FloatField(), allow_empty=False)
    parameters = serializers.DictField(required=False)
