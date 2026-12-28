from decimal import Decimal

from rest_framework import serializers

from django.core.exceptions import ValidationError as DjangoValidationError

from .models import (
    PaperAccount,
    PaperExecutionAnomaly,
    PaperFill,
    PaperLedgerEntry,
    PaperOrder,
    PaperOrderEvent,
    PaperRiskDecision,
    PaperStrategyLink,
)


class PaperFillSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaperFill
        fields = ["id", "quantity", "price", "fee", "filled_at"]
        read_only_fields = fields


class PaperLedgerEntrySerializer(serializers.ModelSerializer):
    order_id = serializers.UUIDField(read_only=True, allow_null=True)
    fill_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PaperLedgerEntry
        fields = [
            "id",
            "sequence",
            "entry_type",
            "amount",
            "balance_after",
            "fee",
            "quantity",
            "price",
            "order_id",
            "fill_id",
            "reason",
            "created_by_id",
            "created_at",
        ]
        read_only_fields = fields


class PaperRiskDecisionSerializer(serializers.ModelSerializer):
    account_id = serializers.UUIDField(read_only=True)
    source_link_id = serializers.UUIDField(read_only=True, allow_null=True)
    order_id = serializers.UUIDField(read_only=True, allow_null=True)
    instrument_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PaperRiskDecision
        fields = [
            "id",
            "account_id",
            "source_link_id",
            "order_id",
            "instrument_id",
            "stage",
            "outcome",
            "side",
            "order_type",
            "quantity",
            "price",
            "reasons",
            "context",
            "created_by_id",
            "created_at",
        ]
        read_only_fields = fields


class PaperExecutionAnomalySerializer(serializers.ModelSerializer):
    account_id = serializers.UUIDField(read_only=True)
    source_link_id = serializers.UUIDField(read_only=True, allow_null=True)
    order_id = serializers.UUIDField(read_only=True, allow_null=True)
    fill_id = serializers.UUIDField(read_only=True, allow_null=True)
    instrument_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PaperExecutionAnomaly
        fields = [
            "id",
            "account_id",
            "source_link_id",
            "order_id",
            "fill_id",
            "instrument_id",
            "code",
            "detail",
            "context",
            "created_at",
        ]
        read_only_fields = fields


class PaperOrderEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaperOrderEvent
        fields = [
            "id",
            "sequence",
            "event_type",
            "from_status",
            "to_status",
            "reason",
            "fill_quantity",
            "price",
            "fee",
            "created_at",
        ]
        read_only_fields = fields


class PaperOrderSerializer(serializers.ModelSerializer):
    instrument_id = serializers.UUIDField(read_only=True)
    instrument_symbol = serializers.CharField(source="instrument.symbol", read_only=True)
    fills = PaperFillSerializer(many=True, read_only=True)
    events = PaperOrderEventSerializer(many=True, read_only=True)
    idempotent_replay = serializers.SerializerMethodField()

    def get_idempotent_replay(self, obj) -> bool:
        return bool(getattr(obj, "idempotent_replay", False))

    class Meta:
        model = PaperOrder
        fields = [
            "id",
            "account_id",
            "instrument_id",
            "instrument_symbol",
            "client_order_id",
            "idempotent_replay",
            "side",
            "order_type",
            "quantity",
            "limit_price",
            "stop_price",
            "not_before",
            "expires_at",
            "status",
            "reject_reason",
            "filled_at",
            "fills",
            "events",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PaperAccountSerializer(serializers.ModelSerializer):
    workspace_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PaperAccount
        fields = [
            "id",
            "workspace_id",
            "name",
            "base_currency",
            "initial_cash",
            "cash",
            "fee_rate",
            "slippage_bps",
            "spread_bps",
            "fill_delay_seconds",
            "volume_limit_pct",
            "max_order_value",
            "max_position_value",
            "daily_loss_limit",
            "max_drawdown_pct",
            "is_active",
            "archived_at",
            "trading_paused",
            "paused_at",
            "auto_paused",
            "auto_pause_reason",
            "auto_paused_at",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PaperStrategyLinkSerializer(serializers.ModelSerializer):
    account_id = serializers.UUIDField(read_only=True)
    strategy_id = serializers.UUIDField(source="strategy_version.strategy_id", read_only=True)
    strategy_name = serializers.CharField(source="strategy_version.strategy.name", read_only=True)
    version_id = serializers.UUIDField(source="strategy_version_id", read_only=True)
    version_number = serializers.IntegerField(source="strategy_version.version", read_only=True)
    instrument_id = serializers.UUIDField(read_only=True)
    instrument_symbol = serializers.CharField(source="instrument.symbol", read_only=True)
    instrument_exchange = serializers.CharField(source="instrument.exchange", read_only=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    broker_connection_id = serializers.UUIDField(read_only=True, allow_null=True)
    broker_connection_name = serializers.CharField(
        source="broker_connection.name", read_only=True, allow_null=True
    )

    class Meta:
        model = PaperStrategyLink
        fields = [
            "id",
            "account_id",
            "route",
            "broker_connection_id",
            "broker_connection_name",
            "strategy_id",
            "strategy_name",
            "version_id",
            "version_number",
            "instrument_id",
            "instrument_symbol",
            "instrument_exchange",
            "timeframe",
            "quantity",
            "parameters",
            "max_order_value",
            "max_position_value",
            "is_active",
            "auto_paused",
            "auto_pause_reason",
            "auto_paused_at",
            "last_drift_checked_at",
            "last_drift_status",
            "last_drift_return_gap",
            "last_drift_drawdown_gap",
            "last_signal",
            "last_candle_at",
            "last_error",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PaperStrategyLinkCreateSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    timeframe = serializers.CharField(max_length=4)
    quantity = serializers.DecimalField(max_digits=36, decimal_places=12)
    parameters = serializers.JSONField(required=False, default=dict)
    max_order_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_position_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    route = serializers.ChoiceField(choices=PaperStrategyLink.ROUTE_CHOICES, required=False)
    broker_connection_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_parameters(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Parameters must be a JSON object.")
        return value


class PaperStrategyLinkUpdateSerializer(serializers.Serializer):
    is_active = serializers.BooleanField(required=False)
    quantity = serializers.DecimalField(
        max_digits=36, decimal_places=12, required=False
    )
    parameters = serializers.JSONField(required=False)
    max_order_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_position_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    route = serializers.ChoiceField(choices=PaperStrategyLink.ROUTE_CHOICES, required=False)
    broker_connection_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_parameters(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Parameters must be a JSON object.")
        return value

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one field to update.")
        return attrs


class PaperAccountCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    initial_cash = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, default=Decimal("10000")
    )
    base_currency = serializers.CharField(max_length=12, required=False, default="USD")
    fee_rate = serializers.DecimalField(
        max_digits=10, decimal_places=8, required=False, default=Decimal("0.001")
    )
    slippage_bps = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, default=Decimal("0")
    )
    spread_bps = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, default=Decimal("0")
    )
    fill_delay_seconds = serializers.IntegerField(
        required=False, default=0, min_value=0, max_value=86400
    )
    volume_limit_pct = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, default=Decimal("0")
    )
    max_order_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_position_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    daily_loss_limit = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_drawdown_pct = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, allow_null=True
    )


class PaperAccountRiskLimitsSerializer(serializers.Serializer):
    max_order_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_position_value = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    daily_loss_limit = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_drawdown_pct = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, allow_null=True
    )
    spread_bps = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False
    )
    fill_delay_seconds = serializers.IntegerField(
        required=False, min_value=0, max_value=86400
    )
    volume_limit_pct = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one risk limit field.")
        return attrs


class PaperControlSerializer(serializers.Serializer):
    auto_trading_paused = serializers.BooleanField()


class PaperAccountControlSerializer(serializers.Serializer):
    trading_paused = serializers.BooleanField()


class PaperOrderCreateSerializer(serializers.Serializer):
    instrument_id = serializers.UUIDField()
    side = serializers.ChoiceField(choices=PaperOrder.Side.choices)
    order_type = serializers.ChoiceField(
        choices=PaperOrder.OrderType.choices, required=False, default=PaperOrder.OrderType.MARKET
    )
    quantity = serializers.DecimalField(max_digits=36, decimal_places=12)
    limit_price = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    stop_price = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    client_order_id = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True, default=None)


class PaperAccountCloneSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)


class PaperAccountArchiveSerializer(serializers.Serializer):
    archived = serializers.BooleanField()


class PaperAccountCashAdjustmentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=28, decimal_places=10)
    reason = serializers.CharField(max_length=200)


class PaperBulkControlSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["pause", "resume"])
    scope = serializers.ChoiceField(choices=["accounts", "links", "all"], required=False, default="accounts")
    account_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_empty=True
    )


class PortfolioLimitsUpdateSerializer(serializers.Serializer):
    max_gross_exposure = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_net_exposure = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_instrument_exposure = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_account_exposure = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_link_exposure = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
    max_daily_loss = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one portfolio limit field.")
        return attrs


class RebalanceTargetSerializer(serializers.Serializer):
    instrument_id = serializers.UUIDField()
    target_weight = serializers.DecimalField(
        max_digits=10, decimal_places=6, min_value=Decimal("0"), max_value=Decimal("1")
    )
    account_id = serializers.UUIDField(required=False, allow_null=True)


class RebalanceSimulationSerializer(serializers.Serializer):
    targets = RebalanceTargetSerializer(many=True, allow_empty=False)

    def validate_targets(self, targets):
        seen = set()
        total = Decimal("0")
        for target in targets:
            instrument_id = target["instrument_id"]
            if instrument_id in seen:
                raise serializers.ValidationError(
                    "Each instrument can appear only once in a rebalance simulation."
                )
            seen.add(instrument_id)
            total += target["target_weight"]
        if total > Decimal("1"):
            raise serializers.ValidationError(
                "Target weights cannot add up to more than 1 (100%)."
            )
        return targets


class PortfolioOptimizationSerializer(serializers.Serializer):
    instrument_ids = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False
    )
    risk_aversion = serializers.FloatField(min_value=0.000001, required=False, default=1.0)
    max_weight = serializers.FloatField(min_value=0.000001, max_value=1.0, required=False, allow_null=True)
    allow_short = serializers.BooleanField(required=False, default=False)
    lookback = serializers.IntegerField(min_value=3, max_value=5000, required=False, default=252)
