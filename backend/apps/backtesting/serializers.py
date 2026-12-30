from decimal import Decimal

from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from apps.markets.models import Candle

from .models import (
    BacktestBatch,
    BacktestRun,
    Experiment,
    ExperimentVerification,
    PortfolioBacktest,
)


class BacktestRunListSerializer(serializers.ModelSerializer):
    """Summary of a backtest run (no curve or trade rows)."""

    strategy_id = serializers.UUIDField(source="strategy_version.strategy_id", read_only=True)
    strategy_name = serializers.CharField(source="strategy_version.strategy.name", read_only=True)
    version = serializers.IntegerField(source="strategy_version.version", read_only=True)
    version_id = serializers.UUIDField(source="strategy_version_id", read_only=True)
    instrument_id = serializers.UUIDField(read_only=True)
    instrument_symbol = serializers.CharField(source="instrument.symbol", read_only=True)
    cached = serializers.SerializerMethodField()

    def get_cached(self, obj) -> bool:
        return bool(getattr(obj, "cache_hit", False))

    class Meta:
        model = BacktestRun
        fields = [
            "id",
            "workspace_id",
            "batch_id",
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
            "max_participation_rate",
            "market_impact_bps",
            "limit_offset_bps",
            "engine",
            "order_time_to_live_bars",
            "parameters",
            "engine_version",
            "data_hash",
            "status",
            "error_message",
            "metrics",
            "cached",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BacktestRunDetailSerializer(BacktestRunListSerializer):
    """Full backtest run with equity curve and trades."""

    class Meta(BacktestRunListSerializer.Meta):
        fields = [
            *BacktestRunListSerializer.Meta.fields,
            "equity_curve",
            "trades",
            "order_events",
            "portfolio",
        ]
        read_only_fields = fields


class BacktestCreateSerializer(serializers.Serializer):
    strategy_id = serializers.UUIDField()
    version_id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    timeframe = serializers.ChoiceField(choices=Candle.Timeframe.choices)
    signal_timeframe = serializers.ChoiceField(choices=Candle.Timeframe.choices, required=False, allow_blank=True)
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
    max_participation_rate = serializers.DecimalField(
        max_digits=10, decimal_places=8, required=False, allow_null=True, default=None
    )
    market_impact_bps = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, default=Decimal("0")
    )
    limit_offset_bps = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, allow_null=True, default=None
    )
    engine = serializers.ChoiceField(
        choices=BacktestRun.Engine.choices,
        required=False,
        default=BacktestRun.Engine.BAR,
    )
    order_time_to_live_bars = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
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
        if attrs.get("max_participation_rate") is not None and attrs["max_participation_rate"] < 0:
            raise serializers.ValidationError(
                {"max_participation_rate": "Participation rate cannot be negative."}
            )
        if attrs["market_impact_bps"] < 0:
            raise serializers.ValidationError(
                {"market_impact_bps": "Market impact cannot be negative."}
            )
        if attrs.get("limit_offset_bps") is not None and attrs["limit_offset_bps"] < 0:
            raise serializers.ValidationError(
                {"limit_offset_bps": "Limit offset cannot be negative."}
            )
        engine = attrs.get("engine", BacktestRun.Engine.BAR)
        if attrs.get("order_time_to_live_bars") is not None and engine != BacktestRun.Engine.EVENT:
            raise serializers.ValidationError(
                {
                    "order_time_to_live_bars": (
                        "Order time-to-live is only supported by the event engine."
                    )
                }
            )
        if engine == BacktestRun.Engine.EVENT:
            if (
                attrs.get("max_participation_rate") is not None
                and attrs["max_participation_rate"] <= 0
            ):
                raise serializers.ValidationError(
                    {
                        "max_participation_rate": (
                            "The event engine requires a participation rate above zero."
                        )
                    }
                )
            if (
                attrs.get("limit_offset_bps") is not None
                and attrs["limit_offset_bps"] >= Decimal("10000")
            ):
                raise serializers.ValidationError(
                    {"limit_offset_bps": "Limit offset must be less than 10000 bps."}
                )
        return attrs


class BacktestBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = BacktestBatch
        fields = [
            "id",
            "workspace_id",
            "kind",
            "status",
            "parameters",
            "total_runs",
            "completed_runs",
            "metrics",
            "error_message",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BacktestSweepCreateSerializer(BacktestCreateSerializer):
    parameter_grid = serializers.DictField()
    experiment_name = serializers.CharField(
        max_length=160, required=False, allow_blank=True
    )
    hypothesis = serializers.CharField(required=False, allow_blank=True)

    def validate_parameter_grid(self, value):
        if not value:
            raise serializers.ValidationError("Provide at least one parameter with values.")
        for key, options in value.items():
            if not isinstance(options, list) or not options:
                raise serializers.ValidationError(
                    f"Parameter '{key}' must map to a non-empty list."
                )
        return value


class BacktestWalkForwardCreateSerializer(BacktestSweepCreateSerializer):
    train_bars = serializers.IntegerField(min_value=2, default=60)
    test_bars = serializers.IntegerField(min_value=2, default=20)


class PortfolioLegSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    weight = serializers.DecimalField(
        max_digits=12, decimal_places=6, required=False, default=Decimal("1")
    )
    parameters = serializers.DictField(required=False)


class PortfolioBacktestCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)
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
    legs = PortfolioLegSerializer(many=True)


class PortfolioBacktestSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortfolioBacktest
        fields = [
            "id",
            "workspace_id",
            "name",
            "timeframe",
            "start",
            "end",
            "initial_capital",
            "fee_rate",
            "slippage_bps",
            "legs",
            "status",
            "error_message",
            "metrics",
            "equity_curve",
            "leg_results",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

class ExperimentVerificationSerializer(serializers.ModelSerializer):
    """One stored verification report with its reproducibility flags."""

    class Meta:
        model = ExperimentVerification
        fields = [
            "id",
            "experiment_id",
            "kind",
            "reproducible",
            "run_available",
            "definition_changed",
            "matched",
            "data_changed",
            "engine_changed",
            "changed_fields",
            "report",
            "verified_by_id",
            "created_at",
        ]
        read_only_fields = fields


class ExperimentSerializer(serializers.ModelSerializer):
    """A registered research experiment with its pinned definition and result."""

    state = serializers.SerializerMethodField()
    last_verification = serializers.SerializerMethodField()

    class Meta:
        model = Experiment
        fields = [
            "id",
            "workspace_id",
            "kind",
            "state",
            "name",
            "hypothesis",
            "fingerprint",
            "definition",
            "data_hash",
            "engine_version",
            "run_id",
            "batch_id",
            "metrics",
            "created_by_id",
            "created_at",
            "updated_at",
            "last_verification",
        ]
        read_only_fields = fields

    def get_state(self, obj):
        """Return ``pre_registered`` until a result snapshot is pinned."""
        if obj.kind == Experiment.Kind.BATCH:
            return "registered" if obj.metrics else "pre_registered"
        return "registered" if obj.run_id is not None else "pre_registered"

    def get_last_verification(self, obj):
        """Return the newest stored verification report, if any."""
        prefetched = getattr(obj, "latest_verifications", None)
        if prefetched is not None:
            latest = prefetched[0] if prefetched else None
        else:
            latest = obj.verifications.order_by("-created_at", "-id").first()
        return (
            ExperimentVerificationSerializer(latest).data
            if latest is not None
            else None
        )


class ExperimentRegisterSerializer(serializers.Serializer):
    """Input for registering a completed run or a sweep/walk-forward batch."""

    run_id = serializers.UUIDField(required=False)
    batch_id = serializers.UUIDField(required=False)
    name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    hypothesis = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if ("run_id" in attrs) == ("batch_id" in attrs):
            raise serializers.ValidationError(
                "Provide exactly one of run_id or batch_id."
            )
        return attrs


class ExperimentAttachSerializer(serializers.Serializer):
    """Input for attaching a completed run to a pre-registered experiment."""

    run_id = serializers.UUIDField()


class ExperimentPreRegisterSerializer(BacktestCreateSerializer):
    """Input for pinning a planned backtest before any run exists."""

    name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    hypothesis = serializers.CharField(required=False, allow_blank=True)
