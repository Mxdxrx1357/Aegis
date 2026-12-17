from decimal import Decimal

from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from apps.markets.models import Candle

from .models import BacktestRun


class BacktestRunListSerializer(serializers.ModelSerializer):
    """Summary of a backtest run (no curve or trade rows)."""

    strategy_id = serializers.UUIDField(source="strategy_version.strategy_id", read_only=True)
    strategy_name = serializers.CharField(source="strategy_version.strategy.name", read_only=True)
    version = serializers.IntegerField(source="strategy_version.version", read_only=True)
    version_id = serializers.UUIDField(source="strategy_version_id", read_only=True)
    instrument_id = serializers.UUIDField(read_only=True)
    instrument_symbol = serializers.CharField(source="instrument.symbol", read_only=True)

    class Meta:
        model = BacktestRun
        fields = [
            "id",
            "workspace_id",
            "strategy_id",
            "strategy_name",
            "version_id",
            "version",
            "instrument_id",
            "instrument_symbol",
            "timeframe",
            "start",
            "end",
            "initial_capital",
            "fee_rate",
            "slippage_bps",
            "parameters",
            "status",
            "error_message",
            "metrics",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BacktestRunDetailSerializer(BacktestRunListSerializer):
    """Full backtest run with equity curve and trades."""

    class Meta(BacktestRunListSerializer.Meta):
        fields = [*BacktestRunListSerializer.Meta.fields, "equity_curve", "trades"]
        read_only_fields = fields


class BacktestCreateSerializer(serializers.Serializer):
    strategy_id = serializers.UUIDField()
    version_id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    timeframe = serializers.ChoiceField(choices=Candle.Timeframe.choices)
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    initial_capital = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, default=Decimal("10000")
    )
    fee_rate = serializers.DecimalField(
        max_digits=10, decimal_places=8, required=False, default=Decimal("0.001")
    )
    slippage_bps = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, default=Decimal("0")
    )
    parameters = serializers.DictField(required=False)

    def to_internal_value(self, data):
        raw = data if hasattr(data, "get") else {}
        for field in ("start", "end"):
            value = raw.get(field)
            if isinstance(value, str):
                parsed = parse_datetime(value)
                if parsed is None:
                    raise serializers.ValidationError(
                        {field: "Use an ISO 8601 datetime, for example 2025-01-01T00:00:00Z."}
                    )
                if parsed.tzinfo is None:
                    raise serializers.ValidationError(
                        {field: "Datetime must include a timezone offset, for example Z."}
                    )
        return super().to_internal_value(data)

    def validate(self, attrs):
        if attrs["end"] <= attrs["start"]:
            raise serializers.ValidationError({"end": "End must be after start."})
        if attrs["initial_capital"] <= 0:
            raise serializers.ValidationError(
                {"initial_capital": "Initial capital must be greater than zero."}
            )
        if not (0 <= attrs["fee_rate"] < 1):
            raise serializers.ValidationError(
                {"fee_rate": "Fee rate must be at least 0 and less than 1."}
            )
        if attrs["slippage_bps"] < 0:
            raise serializers.ValidationError(
                {"slippage_bps": "Slippage cannot be negative."}
            )
        return attrs
