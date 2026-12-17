"""Backtest business rules.

``execute_backtest`` loads candles, runs the strategy version through the
runner, simulates fills and stores the result in one ``BacktestRun`` row.
"""

import logging
from decimal import Decimal

from django.core.exceptions import ValidationError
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
from apps.workspaces.services import record_audit_event

from .engine import (
    MAX_BACKTEST_CANDLES,
    BacktestInputError,
    periods_per_year_for,
    simulate,
)
from .models import BacktestRun

logger = logging.getLogger(__name__)

MONEY_QUANT = Decimal("0.0000000001")
QUANTITY_QUANT = Decimal("0.000000000001")
SANDBOX_FAILURE_MESSAGE = "The strategy sandbox failed."


def _money(value: Decimal) -> str:
    return format(Decimal(value).quantize(MONEY_QUANT), "f")


def _quantity(value: Decimal) -> str:
    return format(Decimal(value).quantize(QUANTITY_QUANT), "f")


def _serialise_timestamp(value) -> str:
    return value.isoformat().replace("+00:00", "Z")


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
    parameters: dict | None = None,
    created_by=None,
) -> BacktestRun:
    """Run and store a backtest for one strategy version and instrument.

    Validation errors raise ``ValidationError`` with a field name (or
    ``detail`` for input errors). Sandbox and output failures are stored as a
    failed run and raise ``StrategySandboxError`` / ``StrategyOutputError``.
    """
    if strategy_version.strategy.workspace_id != workspace.id:
        raise ValidationError(
            {"strategy_version": "Strategy version must belong to this workspace."}
        )
    if timeframe not in Candle.Timeframe.values:
        raise ValidationError({"timeframe": "Unknown timeframe."})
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
    try:
        periods_per_year_for(timeframe)
    except BacktestInputError as exc:
        raise ValidationError({"timeframe": str(exc)}) from exc

    parameters = {} if parameters is None else parameters
    if not isinstance(parameters, dict):
        raise ValidationError({"parameters": "Parameters must be a JSON object."})

    queryset = Candle.objects.filter(
        instrument=instrument,
        timeframe=timeframe,
        timestamp__gte=start,
        timestamp__lte=end,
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
    candles = list(queryset)

    run = BacktestRun.objects.create(
        workspace=workspace,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
        start=start,
        end=end,
        initial_capital=initial_capital,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
        parameters=dict(parameters),
        status=BacktestRun.Status.RUNNING,
        created_by=created_by,
    )

    prices = [float(candle.close) for candle in candles]
    try:
        run_result = run_strategy_version(
            version=strategy_version,
            prices=prices,
            parameters=parameters,
            runner=runner,
        )
    except StrategyInputError as exc:
        BacktestRun.objects.filter(pk=run.pk).update(
            status=BacktestRun.Status.FAILED,
            error_message=str(exc),
            updated_at=timezone.now(),
        )
        run.status = BacktestRun.Status.FAILED
        run.error_message = str(exc)
        record_audit_event(
            workspace=workspace,
            action="backtest.failed",
            actor=created_by,
            target_type="backtest_run",
            target_id=str(run.id),
            metadata={"status": run.status},
        )
        raise BacktestExecutionError(run, str(exc), input_error=True) from exc
    except StrategyConcurrencyError as exc:
        BacktestRun.objects.filter(pk=run.pk).update(
            status=BacktestRun.Status.FAILED,
            error_message=SANDBOX_CONCURRENCY_MESSAGE,
            updated_at=timezone.now(),
        )
        run.status = BacktestRun.Status.FAILED
        run.error_message = SANDBOX_CONCURRENCY_MESSAGE
        record_audit_event(
            workspace=workspace,
            action="backtest.failed",
            actor=created_by,
            target_type="backtest_run",
            target_id=str(run.id),
            metadata={"status": run.status},
        )
        raise BacktestExecutionError(
            run, SANDBOX_CONCURRENCY_MESSAGE, concurrency=True
        ) from exc
    except (StrategySandboxError, StrategyOutputError) as exc:
        logger.warning("Backtest failed for %s: %s", strategy_version, exc)
        BacktestRun.objects.filter(pk=run.pk).update(
            status=BacktestRun.Status.FAILED,
            error_message=SANDBOX_FAILURE_MESSAGE,
            updated_at=timezone.now(),
        )
        run.status = BacktestRun.Status.FAILED
        run.error_message = SANDBOX_FAILURE_MESSAGE
        record_audit_event(
            workspace=workspace,
            action="backtest.failed",
            actor=created_by,
            target_type="backtest_run",
            target_id=str(run.id),
            metadata={"status": run.status},
        )
        raise BacktestExecutionError(run, SANDBOX_FAILURE_MESSAGE) from exc

    try:
        result = simulate(
            candles=candles,
            signals=run_result.signals,
            initial_capital=initial_capital,
            fee_rate=fee_rate,
            slippage_bps=slippage_bps,
            timeframe=timeframe,
        )
    except BacktestInputError as exc:
        BacktestRun.objects.filter(pk=run.pk).update(
            status=BacktestRun.Status.FAILED,
            error_message=str(exc),
            updated_at=timezone.now(),
        )
        record_audit_event(
            workspace=workspace,
            action="backtest.failed",
            actor=created_by,
            target_type="backtest_run",
            target_id=str(run.id),
            metadata={"status": BacktestRun.Status.FAILED},
        )
        raise ValidationError({"detail": str(exc)}) from exc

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
    run.status = BacktestRun.Status.COMPLETED
    run.metrics = result.metrics
    run.equity_curve = equity_curve
    run.trades = trades
    run.error_message = ""
    run.save(
        update_fields=[
            "status",
            "metrics",
            "equity_curve",
            "trades",
            "error_message",
            "updated_at",
        ]
    )
    record_audit_event(
        workspace=workspace,
        action="backtest.completed",
        actor=created_by,
        target_type="backtest_run",
        target_id=str(run.id),
        metadata={"status": run.status},
    )
    return run
