"""Backtest business rules.

The API validates a request and stores a pending ``BacktestRun``. A Celery
task then calls ``execute_backtest_run``, which loads candles, runs the
strategy version through the runner, simulates fills and stores the result.
"""

import copy
import hashlib
import itertools
import json
import logging
import uuid
from decimal import Decimal

from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.markets.models import Candle, Instrument
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import (
    SANDBOX_CONCURRENCY_MESSAGE,
    StrategyConcurrencyError,
    StrategyInputError,
    StrategyOutputError,
    StrategyRunner,
    StrategySandboxError,
    run_strategy_version,
)
from apps.workspaces.models import Workspace
from apps.workspaces.services import (
    increment_workspace_usage,
    record_audit_event,
)

from .engine import (
    ENGINE_VERSION,
    MAX_BACKTEST_CANDLES,
    BacktestInputError,
    align_signals,
    filter_session_bars,
    periods_per_year_for,
    simulate,
)
from .event_engine import ENGINE_VERSION as EVENT_ENGINE_VERSION, simulate_events
from .models import BacktestBatch, BacktestRun, PortfolioBacktest

logger = logging.getLogger(__name__)

MONEY_QUANT = Decimal("0.0000000001")
QUANTITY_QUANT = Decimal("0.000000000001")
SANDBOX_FAILURE_MESSAGE = "The strategy sandbox failed."
QUEUE_FAILURE_MESSAGE = "Could not queue the backtest. Try again later."
BACKTEST_FAILURE_MESSAGE = "The backtest failed."


def _money(value: Decimal) -> str:
    return format(Decimal(value).quantize(MONEY_QUANT), "f")


def _quantity(value: Decimal) -> str:
    return format(Decimal(value).quantize(QUANTITY_QUANT), "f")


def _serialise_timestamp(value) -> str:
    return value.isoformat().replace("+00:00", "Z")


def engine_version_for(engine: str | None) -> str:
    """Return the engine version string recorded for a run's engine."""
    if engine == BacktestRun.Engine.EVENT:
        return EVENT_ENGINE_VERSION
    return ENGINE_VERSION


def _serialise_order_event(event) -> dict:
    return {
        "sequence": event.sequence,
        "timestamp": _serialise_timestamp(event.timestamp),
        "order_id": event.order_id,
        "status": event.status,
        "side": event.side,
        "order_type": event.order_type,
        "order_quantity": _quantity(event.order_quantity),
        "filled_quantity": _quantity(event.filled_quantity),
        "fill_quantity": _quantity(event.fill_quantity),
        "price": _money(event.price) if event.price is not None else None,
        "fee": _money(event.fee),
        "reason": event.reason,
    }


def _serialise_portfolio_snapshot(snapshot) -> dict:
    return {
        "timestamp": _serialise_timestamp(snapshot.timestamp),
        "cash": _money(snapshot.cash),
        "position": _quantity(snapshot.position),
        "equity": _money(snapshot.equity),
        "realized_pnl": _money(snapshot.realized_pnl),
    }


class BacktestExecutionError(RuntimeError):
    """A stored failed backtest run. ``input_error`` marks a caller error."""

    def __init__(
        self,
        run: BacktestRun,
        message: str,
        *,
        input_error: bool = False,
        concurrency: bool = False,
    ):
        super().__init__(message)
        self.run = run
        self.input_error = input_error
        self.concurrency = concurrency


def _validate_inputs(
    *,
    workspace: Workspace,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    start,
    end,
    initial_capital: Decimal,
    fee_rate: Decimal,
    slippage_bps: Decimal,
    max_participation_rate: Decimal | None = None,
    market_impact_bps: Decimal = Decimal("0"),
    limit_offset_bps: Decimal | None = None,
    engine: str = BacktestRun.Engine.BAR,
    order_time_to_live_bars: int | None = None,
    signal_timeframe: str = "",
    parameters,
) -> dict:
    if strategy_version.strategy.workspace_id != workspace.id:
        raise ValidationError(
            {"strategy_version": "Strategy version must belong to this workspace."}
        )
    if timeframe not in Candle.Timeframe.values:
        raise ValidationError({"timeframe": "Unknown timeframe."})
    if signal_timeframe and signal_timeframe not in Candle.Timeframe.values:
        raise ValidationError({"signal_timeframe": "Unknown timeframe."})
    if start is None or end is None:
        raise ValidationError({"start": "Start and end are required."})
    if end <= start:
        raise ValidationError({"end": "End must be after start."})
    if initial_capital <= 0:
        raise ValidationError({"initial_capital": "Initial capital must be greater than zero."})
    if not (Decimal("0") <= fee_rate < Decimal("1")):
        raise ValidationError({"fee_rate": "Fee rate must be at least 0 and less than 1."})
    if slippage_bps < 0:
        raise ValidationError({"slippage_bps": "Slippage cannot be negative."})
    if max_participation_rate is not None and max_participation_rate < 0:
        raise ValidationError({"max_participation_rate": "Participation rate cannot be negative."})
    if max_participation_rate is not None and max_participation_rate > 1:
        raise ValidationError({"max_participation_rate": "Participation rate cannot exceed 1."})
    if market_impact_bps < 0:
        raise ValidationError({"market_impact_bps": "Market impact cannot be negative."})
    if limit_offset_bps is not None and limit_offset_bps < 0:
        raise ValidationError({"limit_offset_bps": "Limit offset cannot be negative."})
    if engine not in BacktestRun.Engine.values:
        raise ValidationError({"engine": "Unknown engine."})
    if order_time_to_live_bars is not None:
        if engine != BacktestRun.Engine.EVENT:
            raise ValidationError(
                {
                    "order_time_to_live_bars": (
                        "Order time-to-live is only supported by the event engine."
                    )
                }
            )
        if order_time_to_live_bars < 1:
            raise ValidationError(
                {"order_time_to_live_bars": "Order time-to-live must be at least 1 bar."}
            )
    if engine == BacktestRun.Engine.EVENT:
        if max_participation_rate is not None and max_participation_rate <= 0:
            raise ValidationError(
                {
                    "max_participation_rate": (
                        "The event engine requires a participation rate above zero."
                    )
                }
            )
        if limit_offset_bps is not None and limit_offset_bps >= Decimal("10000"):
            raise ValidationError(
                {"limit_offset_bps": "Limit offset must be less than 10000 bps."}
            )
    if instrument.market in {Instrument.Market.EQUITY, Instrument.Market.ETF, Instrument.Market.INDEX}:
        market = "equity"
    elif instrument.market == Instrument.Market.FOREX:
        market = "forex"
    else:
        market = "crypto"
    try:
        periods_per_year_for(timeframe, market)
    except BacktestInputError as exc:
        raise ValidationError({"timeframe": str(exc)}) from exc

    parameters = {} if parameters is None else parameters
    if not isinstance(parameters, dict):
        raise ValidationError({"parameters": "Parameters must be a JSON object."})

    total = Candle.objects.filter(
        instrument=instrument,
        timeframe=timeframe,
        timestamp__gte=start,
        timestamp__lte=end,
    ).count()
    if total < 2:
        raise ValidationError(
            {"candles": "At least two candles are needed for this instrument, timeframe and range."}
        )
    if total > MAX_BACKTEST_CANDLES:
        raise ValidationError(
            {
                "candles": (
                    f"The range has {total} candles. Limit it to {MAX_BACKTEST_CANDLES} candles."
                )
            }
        )
    if signal_timeframe and signal_timeframe != timeframe:
        signal_total = Candle.objects.filter(
            instrument=instrument,
            timeframe=signal_timeframe,
            timestamp__gte=start,
            timestamp__lte=end,
        ).count()
        if signal_total > MAX_BACKTEST_CANDLES:
            raise ValidationError(
                {
                    "signal_timeframe": (
                        f"The signal range has {signal_total} candles. "
                        f"Limit it to {MAX_BACKTEST_CANDLES} candles."
                    )
                }
            )
    return dict(parameters)


def _load_candles(run: BacktestRun) -> list[Candle]:
    if run.candle_snapshot:
        queryset = Candle.objects.filter(pk__in=run.candle_snapshot).order_by("timestamp")
        candles = list(queryset)
        if len(candles) >= 2:
            return candles
    queryset = Candle.objects.filter(
        instrument=run.instrument,
        timeframe=run.timeframe,
        timestamp__gte=run.start,
        timestamp__lte=run.end,
    ).order_by("timestamp")
    total = queryset.count()
    if total < 2:
        raise ValidationError(
            {"candles": "At least two candles are needed for this instrument, timeframe and range."}
        )
    if total > MAX_BACKTEST_CANDLES:
        raise ValidationError(
            {
                "candles": (
                    f"The range has {total} candles. Limit it to {MAX_BACKTEST_CANDLES} candles."
                )
            }
        )
    return list(queryset)


def _fail_run(run: BacktestRun, message: str) -> None:
    updated = BacktestRun.objects.filter(
        pk=run.pk, status__in=[BacktestRun.Status.PENDING, BacktestRun.Status.RUNNING]
    ).update(
        status=BacktestRun.Status.FAILED,
        error_message=message,
        updated_at=timezone.now(),
    )
    if not updated:
        run.refresh_from_db()
        return
    run.status = BacktestRun.Status.FAILED
    run.error_message = message
    record_audit_event(
        workspace=run.workspace,
        action="backtest.failed",
        actor=run.created_by,
        target_type="backtest_run",
        target_id=str(run.id),
        metadata={"status": run.status},
    )


def fail_backtest_run(run: BacktestRun, message: str) -> None:
    """Store a failed status for a pending or running backtest."""
    _fail_run(run, message)


def create_backtest_run(
    *,
    workspace: Workspace,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    start,
    end,
    initial_capital: Decimal = Decimal("10000"),
    fee_rate: Decimal = Decimal("0.001"),
    slippage_bps: Decimal = Decimal("0"),
    max_participation_rate: Decimal | None = None,
    market_impact_bps: Decimal = Decimal("0"),
    limit_offset_bps: Decimal | None = None,
    engine: str = BacktestRun.Engine.BAR,
    order_time_to_live_bars: int | None = None,
    signal_timeframe: str = "",
    parameters: dict | None = None,
    created_by=None,
    status: str = BacktestRun.Status.PENDING,
    batch_id=None,
) -> BacktestRun:
    """Validate a backtest request and store a run in ``status``.

    Bad input raises ``ValidationError`` with a field name. The run does not
    execute strategy code; callers enqueue it or call ``execute_backtest``.
    """
    parameters = _validate_inputs(
        workspace=workspace,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
        start=start,
        end=end,
        initial_capital=initial_capital,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
        max_participation_rate=max_participation_rate,
        market_impact_bps=market_impact_bps,
        limit_offset_bps=limit_offset_bps,
        engine=engine,
        order_time_to_live_bars=order_time_to_live_bars,
        signal_timeframe=signal_timeframe,
        parameters=parameters,
    )
    data_hash = _candle_fingerprint(instrument, timeframe, start, end)
    cache_key = _backtest_cache_key(
        workspace=workspace,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
        start=start,
        end=end,
        initial_capital=initial_capital,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
        max_participation_rate=max_participation_rate,
        market_impact_bps=market_impact_bps,
        limit_offset_bps=limit_offset_bps,
        engine=engine,
        order_time_to_live_bars=order_time_to_live_bars,
        signal_timeframe=signal_timeframe,
        parameters=parameters,
        batch_id=batch_id,
        candle_fingerprint=data_hash,
    )
    if status == BacktestRun.Status.PENDING:
        cached = (
            BacktestRun.objects.filter(
                workspace=workspace,
                cache_key=cache_key,
                status=BacktestRun.Status.COMPLETED,
            )
            .select_related("strategy_version__strategy", "instrument")
            .order_by("-created_at", "-id")
            .first()
        )
        if cached is not None:
            cached.cache_hit = True
            return cached
    increment_workspace_usage(workspace=workspace, metric="backtests", amount=1)
    return BacktestRun.objects.create(
        workspace=workspace,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
        signal_timeframe=signal_timeframe,
        start=start,
        end=end,
        initial_capital=initial_capital,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
        max_participation_rate=max_participation_rate,
        market_impact_bps=market_impact_bps,
        limit_offset_bps=limit_offset_bps,
        engine=engine,
        order_time_to_live_bars=order_time_to_live_bars,
        parameters=parameters,
        status=status,
        created_by=created_by,
        batch_id=batch_id,
        cache_key=cache_key,
        engine_version=engine_version_for(engine),
        data_hash=data_hash,
    )


def _normalise_parameter(value):
    if isinstance(value, dict):
        return {str(key): _normalise_parameter(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_normalise_parameter(item) for item in value]
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return value


def _backtest_cache_key(
    *,
    workspace: Workspace,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    start,
    end,
    initial_capital: Decimal,
    fee_rate: Decimal,
    slippage_bps: Decimal,
    max_participation_rate: Decimal | None,
    market_impact_bps: Decimal,
    limit_offset_bps: Decimal | None = None,
    engine: str = BacktestRun.Engine.BAR,
    order_time_to_live_bars: int | None = None,
    signal_timeframe: str = "",
    parameters: dict | None = None,
    batch_id=None,
    candle_fingerprint: str = "",
) -> str:
    payload = {
        "workspace": str(workspace.id),
        "strategy_version": str(strategy_version.id),
        "instrument": str(instrument.id),
        "timeframe": timeframe,
        "signal_timeframe": signal_timeframe or "",
        "start": _serialise_timestamp(start),
        "end": _serialise_timestamp(end),
        "initial_capital": format(Decimal(initial_capital).normalize(), "f"),
        "fee_rate": format(Decimal(fee_rate).normalize(), "f"),
        "slippage_bps": format(Decimal(slippage_bps).normalize(), "f"),
        "max_participation_rate": (
            format(Decimal(max_participation_rate).normalize(), "f")
            if max_participation_rate is not None
            else None
        ),
        "market_impact_bps": format(Decimal(market_impact_bps).normalize(), "f"),
        "limit_offset_bps": (
            format(Decimal(limit_offset_bps).normalize(), "f")
            if limit_offset_bps is not None
            else None
        ),
        "engine": engine,
        "order_time_to_live_bars": order_time_to_live_bars,
        "parameters": _normalise_parameter(parameters or {}),
        "batch_id": str(batch_id) if batch_id else "",
        "candles": candle_fingerprint,
        "engine_version": engine_version_for(engine),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _candle_fingerprint(instrument, timeframe: str, start, end) -> str:
    """Hash the candle rows used by a run so data repairs bust the cache."""
    digest = hashlib.sha256()
    rows = (
        Candle.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            timestamp__gte=start,
            timestamp__lte=end,
        )
        .order_by("timestamp")
        .values_list("timestamp", "open", "high", "low", "close", "volume")
    )
    for timestamp, open_price, high, low, close, volume in rows.iterator():
        line = "|".join(
            (
                _serialise_timestamp(timestamp),
                format(Decimal(open_price).normalize(), "f"),
                format(Decimal(high).normalize(), "f"),
                format(Decimal(low).normalize(), "f"),
                format(Decimal(close).normalize(), "f"),
                format(Decimal(volume).normalize(), "f"),
            )
        )
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _compute_run(run: BacktestRun, *, runner: StrategyRunner):
    """Compute metrics, equity curve and trades without saving the run."""
    candles = _load_candles(run)
    if not run.candle_snapshot:
        run.candle_snapshot = [str(candle.pk) for candle in candles]
        if run.status in (BacktestRun.Status.PENDING, BacktestRun.Status.RUNNING):
            run.save(update_fields=["candle_snapshot", "updated_at"])
    signal_candles = candles
    if run.signal_timeframe and run.signal_timeframe != run.timeframe:
        signal_query = Candle.objects.filter(
            instrument=run.instrument,
            timeframe=run.signal_timeframe,
            timestamp__gte=run.start,
            timestamp__lte=run.end,
        ).order_by("timestamp")
        signal_total = signal_query.count()
        if signal_total > MAX_BACKTEST_CANDLES:
            raise ValidationError(
                {
                    "signal_timeframe": (
                        f"The signal range has {signal_total} candles. "
                        f"Limit it to {MAX_BACKTEST_CANDLES} candles."
                    )
                }
            )
        signal_candles = list(signal_query)
        if len(signal_candles) < 2:
            raise ValidationError(
                {"candles": "At least two signal candles are needed for this range."}
            )
    tz = run.instrument.timezone or "UTC"
    if run.instrument.market in {Instrument.Market.EQUITY, Instrument.Market.ETF, Instrument.Market.INDEX}:
        market = "equity"
    elif run.instrument.market == Instrument.Market.FOREX:
        market = "forex"
    else:
        market = "crypto"
    candles = filter_session_bars(candles, market, tz)
    signal_candles = filter_session_bars(signal_candles, market, tz)
    if len(candles) < 2:
        raise ValidationError({"candles": "At least two in-session candles are needed for this range."})
    if len(signal_candles) < 2:
        raise ValidationError({"candles": "At least two in-session signal candles are needed for this range."})
    prices = [float(candle.close) for candle in signal_candles]
    strategy_parameters = dict(run.parameters or {})
    strategy_parameters.pop("_walkforward", None)
    try:
        run_result = run_strategy_version(
            version=run.strategy_version,
            prices=prices,
            parameters=strategy_parameters,
            runner=runner,
            trigger="backtest",
        )
    except StrategyInputError as exc:
        _fail_run(run, str(exc))
        raise BacktestExecutionError(run, str(exc), input_error=True) from exc
    except StrategyConcurrencyError as exc:
        _fail_run(run, SANDBOX_CONCURRENCY_MESSAGE)
        raise BacktestExecutionError(run, SANDBOX_CONCURRENCY_MESSAGE, concurrency=True) from exc
    except (StrategySandboxError, StrategyOutputError) as exc:
        logger.warning("Backtest failed for %s: %s", run.strategy_version, exc)
        _fail_run(run, SANDBOX_FAILURE_MESSAGE)
        raise BacktestExecutionError(run, SANDBOX_FAILURE_MESSAGE) from exc

    try:
        if run.instrument.market in {Instrument.Market.EQUITY, Instrument.Market.ETF, Instrument.Market.INDEX}:
            market = "equity"
        elif run.instrument.market == Instrument.Market.FOREX:
            market = "forex"
        else:
            market = "crypto"
        signals = run_result.signals
        if run.signal_timeframe and run.signal_timeframe != run.timeframe:
            signals = align_signals(
                candles,
                signal_candles,
                run_result.signals,
                signal_timeframe=run.signal_timeframe,
            )
        if (run.engine or BacktestRun.Engine.BAR) == BacktestRun.Engine.EVENT:
            event_result = simulate_events(
                candles=candles,
                signals=signals,
                initial_capital=run.initial_capital,
                fee_rate=run.fee_rate,
                slippage_bps=run.slippage_bps,
                timeframe=run.timeframe,
                market=market,
                max_participation_rate=run.max_participation_rate,
                market_impact_bps=run.market_impact_bps,
                limit_offset_bps=run.limit_offset_bps,
                order_time_to_live_bars=run.order_time_to_live_bars,
            )
            equity_curve = [
                {"timestamp": _serialise_timestamp(timestamp), "equity": _money(equity)}
                for timestamp, equity in event_result.equity_curve
            ]
            trades = [
                {
                    "timestamp": _serialise_timestamp(fill.timestamp),
                    "order_id": fill.order_id,
                    "side": fill.side,
                    "quantity": _quantity(fill.quantity),
                    "price": _money(fill.price),
                    "fee": _money(fill.fee),
                }
                for fill in event_result.fills
            ]
            order_events = [
                _serialise_order_event(event) for event in event_result.order_events
            ]
            portfolio = [
                _serialise_portfolio_snapshot(snapshot)
                for snapshot in event_result.portfolio
            ]
            return event_result.metrics, equity_curve, trades, order_events, portfolio
        result = simulate(
            candles=candles,
            signals=signals,
            initial_capital=run.initial_capital,
            fee_rate=run.fee_rate,
            slippage_bps=run.slippage_bps,
            timeframe=run.timeframe,
            market=market,
            max_participation_rate=run.max_participation_rate,
            market_impact_bps=run.market_impact_bps,
            limit_offset_bps=run.limit_offset_bps,
        )
    except BacktestInputError as exc:
        _fail_run(run, str(exc))
        raise BacktestExecutionError(run, str(exc), input_error=True) from exc

    equity_curve = [
        {"timestamp": _serialise_timestamp(timestamp), "equity": _money(equity)}
        for timestamp, equity in result.equity_curve
    ]
    trades = [
        {
            "timestamp": _serialise_timestamp(trade.timestamp),
            "side": trade.side,
            "quantity": _quantity(trade.quantity),
            "price": _money(trade.price),
            "fee": _money(trade.fee),
        }
        for trade in result.trades
    ]
    return result.metrics, equity_curve, trades, [], []


def _execute_run(run: BacktestRun, *, runner: StrategyRunner) -> BacktestRun:
    """Execute one running run and store its result."""
    metrics, equity_curve, trades, order_events, portfolio = _compute_run(
        run, runner=runner
    )
    run.status = BacktestRun.Status.COMPLETED
    run.metrics = metrics
    run.equity_curve = equity_curve
    run.trades = trades
    run.order_events = order_events
    run.portfolio = portfolio
    run.error_message = ""
    run.engine_version = engine_version_for(run.engine)
    run.data_hash = _candle_fingerprint(
        run.instrument, run.timeframe, run.start, run.end
    )
    run.save(
        update_fields=[
            "status",
            "metrics",
            "equity_curve",
            "trades",
            "order_events",
            "portfolio",
            "error_message",
            "engine_version",
            "data_hash",
            "updated_at",
        ]
    )
    record_audit_event(
        workspace=run.workspace,
        action="backtest.completed",
        actor=run.created_by,
        target_type="backtest_run",
        target_id=str(run.id),
        metadata={"status": run.status},
    )
    return run


def _normalize_metrics(value):
    """Normalize metrics so JSON round-trips (e.g. Postgres JSONB) compare equal."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        result = float(value)
        if result == 0.0:
            result = 0.0
        return result
    if isinstance(value, dict):
        return {key: _normalize_metrics(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_metrics(item) for item in value]
    return value


def verify_backtest_run(run: BacktestRun, *, runner: StrategyRunner) -> dict:
    """Rerun a completed backtest from its stored inputs and compare results."""
    if run.status != BacktestRun.Status.COMPLETED:
        raise ValidationError({"detail": "Only a completed backtest can be verified."})
    rerun = copy.copy(run)
    rerun.candle_snapshot = list(run.candle_snapshot or [])
    metrics, equity_curve, trades, order_events, portfolio = _compute_run(
        rerun, runner=runner
    )
    changed_fields = []
    if _normalize_metrics(metrics) != _normalize_metrics(run.metrics):
        changed_fields.append("metrics")
    if equity_curve != run.equity_curve:
        changed_fields.append("equity_curve")
    if trades != run.trades:
        changed_fields.append("trades")
    if order_events != (run.order_events or []):
        changed_fields.append("order_events")
    if portfolio != (run.portfolio or []):
        changed_fields.append("portfolio")
    current_data_hash = _candle_fingerprint(
        run.instrument, run.timeframe, run.start, run.end
    )
    data_changed = bool(run.data_hash) and current_data_hash != run.data_hash
    current_engine_version = engine_version_for(run.engine)
    engine_changed = (
        bool(run.engine_version) and run.engine_version != current_engine_version
    )
    matched = not changed_fields
    record_audit_event(
        workspace=run.workspace,
        action="backtest.verified",
        actor=None,
        target_type="backtest_run",
        target_id=str(run.id),
        metadata={
            "matched": matched,
            "changed_fields": changed_fields,
            "data_changed": data_changed,
            "engine_changed": engine_changed,
        },
    )
    return {
        "run_id": str(run.id),
        "matched": matched,
        "changed_fields": changed_fields,
        "data_changed": data_changed,
        "engine_changed": engine_changed,
        "stored_engine_version": run.engine_version,
        "current_engine_version": current_engine_version,
        "stored_data_hash": run.data_hash,
        "current_data_hash": current_data_hash,
        "stored_metrics": run.metrics,
        "rerun_metrics": metrics,
    }


def execute_backtest(
    *,
    workspace: Workspace,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    start,
    end,
    runner: StrategyRunner,
    initial_capital: Decimal = Decimal("10000"),
    fee_rate: Decimal = Decimal("0.001"),
    slippage_bps: Decimal = Decimal("0"),
    max_participation_rate: Decimal | None = None,
    market_impact_bps: Decimal = Decimal("0"),
    limit_offset_bps: Decimal | None = None,
    engine: str = BacktestRun.Engine.BAR,
    order_time_to_live_bars: int | None = None,
    signal_timeframe: str = "",
    parameters: dict | None = None,
    created_by=None,
    run: BacktestRun | None = None,
    batch_id=None,
) -> BacktestRun:
    """Run and store a backtest for one strategy version and instrument.

    If ``run`` is given, it must already be marked running. Otherwise the
    inputs are validated and a running run is created. Expected failures are
    stored on the run and raised as ``BacktestExecutionError``.
    """
    if run is None:
        run = create_backtest_run(
            workspace=workspace,
            strategy_version=strategy_version,
            instrument=instrument,
            timeframe=timeframe,
            start=start,
            end=end,
            initial_capital=initial_capital,
            fee_rate=fee_rate,
            slippage_bps=slippage_bps,
            max_participation_rate=max_participation_rate,
            market_impact_bps=market_impact_bps,
            limit_offset_bps=limit_offset_bps,
            engine=engine,
            order_time_to_live_bars=order_time_to_live_bars,
            signal_timeframe=signal_timeframe,
            parameters=parameters,
            created_by=created_by,
            status=BacktestRun.Status.RUNNING,
        )
    return _execute_run(run, runner=runner)


def execute_backtest_run(run_id, *, runner: StrategyRunner) -> BacktestRun | None:
    """Claim one pending run and execute it. Safe to call more than once."""
    run = (
        BacktestRun.objects.select_related(
            "workspace",
            "strategy_version__strategy",
            "instrument",
            "created_by",
        )
        .filter(pk=run_id)
        .first()
    )
    if run is None:
        return None
    if run.status != BacktestRun.Status.PENDING:
        return run
    claimed = BacktestRun.objects.filter(
        pk=run.pk, status=BacktestRun.Status.PENDING
    ).update(status=BacktestRun.Status.RUNNING, updated_at=timezone.now())
    if not claimed:
        run.refresh_from_db()
        return run
    run.status = BacktestRun.Status.RUNNING
    try:
        return _execute_run(run, runner=runner)
    except BacktestExecutionError:
        run.refresh_from_db()
        return run
    except ValidationError as exc:
        _fail_run(run, "; ".join(exc.messages))
        return run
    except Exception:
        logger.exception("Unexpected backtest failure for run %s", run_id)
        _fail_run(run, BACKTEST_FAILURE_MESSAGE)
        return run

TIMEFRAME_STEPS = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
    "1w": timedelta(weeks=1),
    "1mo": timedelta(days=30),
}


def backtest_data_quality(*, instrument, timeframe, start, end):
    """Return a small report about candle coverage for a backtest range."""
    from apps.markets.models import Candle

    step = TIMEFRAME_STEPS.get(timeframe)
    if step is None:
        raise ValidationError({"timeframe": "Unknown timeframe."})

    candles = list(
        Candle.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            timestamp__gte=start,
            timestamp__lte=end,
        ).order_by("timestamp")
    )
    timestamps = [candle.timestamp for candle in candles]
    gaps = []
    for previous, current in zip(timestamps, timestamps[1:]):
        if current - previous > step:
            gaps.append(
                {
                    "start": previous.isoformat(),
                    "end": current.isoformat(),
                    "missing": int((current - previous) / step) - 1,
                }
            )
    expected_count = 0
    if end >= start:
        expected_count = int((end - start) / step) + 1
    missing_count = max(0, expected_count - len(timestamps))
    last_timestamp = timestamps[-1] if timestamps else None
    stale = bool(last_timestamp) and last_timestamp < end - step
    return {
        "instrument_id": str(instrument.id),
        "timeframe": timeframe,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "candle_count": len(timestamps),
        "expected_count": expected_count,
        "missing_count": missing_count,
        "gaps": gaps,
        "first_timestamp": timestamps[0].isoformat() if timestamps else None,
        "last_timestamp": last_timestamp.isoformat() if last_timestamp else None,
        "stale": stale,
    }


def backtest_candle_range(*, instrument, timeframe):
    """Return stored candle coverage for one instrument and timeframe.

    Used by the backtest form to prefill a range that has data instead of a
    hard-coded date that may predate every stored candle.
    """
    from django.db.models import Count, Max, Min

    from apps.markets.models import Candle

    if timeframe not in TIMEFRAME_STEPS:
        raise ValidationError({"timeframe": "Unknown timeframe."})

    summary = Candle.objects.filter(
        instrument=instrument, timeframe=timeframe
    ).aggregate(count=Count("id"), first=Min("timestamp"), last=Max("timestamp"))
    first = summary["first"]
    last = summary["last"]
    return {
        "instrument_id": str(instrument.id),
        "timeframe": timeframe,
        "candle_count": summary["count"],
        "first_timestamp": first.isoformat() if first else None,
        "last_timestamp": last.isoformat() if last else None,
    }
