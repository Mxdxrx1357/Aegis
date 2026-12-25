from rest_framework import serializers

from apps.markets.models import Candle

from .models import (
    BrokerConnection,
    BrokerIncident,
    BrokerOrder,
    BrokerReconciliationReport,
    BrokerStrategyLink,
)


class BrokerConnectionSerializer(serializers.ModelSerializer):
    workspace_id = serializers.UUIDField(read_only=True)
    created_by_email = serializers.EmailField(
        source="created_by.email", read_only=True, allow_null=True
    )
    live_requested_by_email = serializers.EmailField(
        source="live_approval_requested_by.email", read_only=True, allow_null=True
    )
    live_approved_by_email = serializers.EmailField(
        source="live_approved_by.email", read_only=True, allow_null=True
    )

    class Meta:
        model = BrokerConnection
        fields = [
            "id",
            "workspace_id",
            "name",
            "provider",
            "mode",
            "base_url",
            "status",
            "last_error",
            "last_checked_at",
            "is_active",
            "symbol_map",
            "live_approval_status",
            "live_requested_by_email",
            "live_approval_requested_at",
            "live_approved_by_email",
            "live_approved_at",
            "live_rejection_reason",
            "created_by_email",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BrokerConnectionUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    symbol_map = serializers.DictField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one field to update.")
        return attrs


class BrokerLiveApprovalSerializer(serializers.Serializer):
    accept_risk = serializers.BooleanField(required=False, default=False)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class BrokerConnectionCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    provider = serializers.ChoiceField(choices=BrokerConnection.PROVIDER_CHOICES)
    mode = serializers.ChoiceField(
        choices=BrokerConnection.MODE_CHOICES, required=False
    )
    base_url = serializers.URLField(required=False, allow_blank=True)
    credentials = serializers.DictField(required=False)


class BrokerOrderSerializer(serializers.ModelSerializer):
    connection_id = serializers.UUIDField(read_only=True)
    instrument_id = serializers.UUIDField(read_only=True, allow_null=True)
    replayed = serializers.SerializerMethodField()

    def get_replayed(self, obj) -> bool:
        return bool(getattr(obj, "idempotent_replay", False))

    class Meta:
        model = BrokerOrder
        fields = [
            "id",
            "connection_id",
            "instrument_id",
            "symbol",
            "broker_symbol",
            "side",
            "order_type",
            "quantity",
            "limit_price",
            "status",
            "broker_order_id",
            "client_order_id",
            "replayed",
            "filled_quantity",
            "filled_price",
            "error",
            "submitted_at",
            "filled_at",
            "canceled_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BrokerOrderCreateSerializer(serializers.Serializer):
    client_order_id = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )
    instrument_id = serializers.UUIDField(required=False, allow_null=True)
    symbol = serializers.CharField(required=False, allow_blank=True, max_length=40)
    side = serializers.ChoiceField(choices=BrokerOrder.SIDE_CHOICES)
    order_type = serializers.ChoiceField(choices=BrokerOrder.TYPE_CHOICES)
    quantity = serializers.DecimalField(max_digits=24, decimal_places=8)
    limit_price = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, allow_null=True
    )


class BrokerStrategyLinkSerializer(serializers.ModelSerializer):
    connection_id = serializers.UUIDField(read_only=True)
    strategy_version_id = serializers.UUIDField(read_only=True)
    strategy_id = serializers.UUIDField(
        source="strategy_version.strategy_id", read_only=True
    )
    strategy_name = serializers.CharField(
        source="strategy_version.strategy.name", read_only=True
    )
    instrument_id = serializers.UUIDField(read_only=True)
    symbol = serializers.CharField(source="instrument.symbol", read_only=True)

    class Meta:
        model = BrokerStrategyLink
        fields = [
            "id",
            "connection_id",
            "strategy_version_id",
            "strategy_id",
            "strategy_name",
            "instrument_id",
            "symbol",
            "timeframe",
            "quantity",
            "parameters",
            "max_order_value",
            "max_position_value",
            "is_active",
            "last_signal",
            "last_candle_at",
            "last_error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BrokerStrategyLinkCreateSerializer(serializers.Serializer):
    strategy_version_id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    timeframe = serializers.ChoiceField(choices=Candle.Timeframe.choices)
    quantity = serializers.DecimalField(max_digits=24, decimal_places=8)
    parameters = serializers.DictField(required=False)
    max_order_value = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, allow_null=True
    )
    max_position_value = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, allow_null=True
    )


class BrokerStrategyLinkUpdateSerializer(serializers.Serializer):
    is_active = serializers.BooleanField(required=False)
    quantity = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False
    )
    parameters = serializers.DictField(required=False)
    max_order_value = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, allow_null=True
    )
    max_position_value = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, allow_null=True
    )


class BrokerReconciliationReportSerializer(serializers.ModelSerializer):
    connection_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = BrokerReconciliationReport
        fields = [
            "id",
            "connection_id",
            "status",
            "mismatch_count",
            "summary",
            "error",
            "created_at",
        ]
        read_only_fields = fields


class BrokerIncidentSerializer(serializers.ModelSerializer):
    connection_id = serializers.UUIDField(read_only=True)
    connection_name = serializers.CharField(source="connection.name", read_only=True)
    acknowledged_by_email = serializers.EmailField(
        source="acknowledged_by.email", read_only=True, allow_null=True
    )
    resolved_by_email = serializers.EmailField(
        source="resolved_by.email", read_only=True, allow_null=True
    )

    class Meta:
        model = BrokerIncident
        fields = [
            "id",
            "connection_id",
            "connection_name",
            "kind",
            "severity",
            "status",
            "summary",
            "detail",
            "metadata",
            "opened_at",
            "last_seen_at",
            "acknowledged_by_email",
            "acknowledged_at",
            "resolved_by_email",
            "resolved_at",
        ]
        read_only_fields = fields
