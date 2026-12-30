"""Parameter sweeps, walk-forward studies and portfolio backtests."""

import itertools
import logging
import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.markets.models import Candle, Instrument
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import StrategyRunner
from apps.workspaces.models import Workspace
from apps.workspaces.services import record_audit_event

from .models import BacktestBatch, BacktestRun, PortfolioBacktest
from .services import (
    BACKTEST_FAILURE_MESSAGE,
    create_backtest_run,
    execute_backtest,
    execute_backtest_run,
)

logger = logging.getLogger(__name__)

MAX_BATCH_RUNS = 100


def _money_text(value) -> str:
    return format(Decimal(str(value)).quantize(Decimal("0.0000000001")), "f")


def _grid_combinations(parameter_grid: dict) -> list[dict]:
    if not isinstance(parameter_grid, dict) or not parameter_grid:
        raise ValidationError({"parameter_grid": "Provide at least one parameter with values."})
    keys = list(parameter_grid)
    values = []
    for key in keys:
        options = parameter_grid[key]
        if not isinstance(options, list) or not options:
            raise ValidationError(
                {"parameter_grid": f"Parameter '{key}' must map to a non-empty list."}
            )
        values.append(options)
    combinations = []
    for combo in itertools.product(*values):
        combinations.append(dict(zip(keys, combo)))
        if len(combinations) > MAX_BATCH_RUNS * 4:
            raise ValidationError(
                {"parameter_grid": f"The grid has too many combinations (limit {MAX_BATCH_RUNS * 4})."}
            )
    return combinations


def create_parameter_sweep(
    *,
    workspace: Workspace,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    start,
    end,
    parameter_grid: dict,
    initial_capital: Decimal = Decimal("10000"),
    fee_rate: Decimal = Decimal("0.001"),
    slippage_bps: Decimal = Decimal("0"),
    engine: str = BacktestRun.Engine.BAR,
    order_time_to_live_bars: int | None = None,
    experiment_name: str = "",
    hypothesis: str = "",
    created_by=None,
) -> BacktestBatch:
    combinations = _grid_combinations(parameter_grid)
    if len(combinations) > MAX_BATCH_RUNS:
        raise ValidationError(
            {"parameter_grid": f"A sweep can have at most {MAX_BATCH_RUNS} runs."}
        )
    with transaction.atomic():
        batch = BacktestBatch.objects.create(
            workspace=workspace,
            kind=BacktestBatch.Kind.SWEEP,
            status=BacktestBatch.Status.PENDING,
            parameters={
                "parameter_grid": parameter_grid,
                "timeframe": timeframe,
                "instrument_id": str(instrument.id),
                "strategy_version_id": str(strategy_version.id),
            },
            total_runs=len(combinations),
            created_by=created_by,
        )
        for combo in combinations:
            create_backtest_run(
                workspace=workspace,
                strategy_version=strategy_version,
                instrument=instrument,
                timeframe=timeframe,
                start=start,
                end=end,
                initial_capital=initial_capital,
                fee_rate=fee_rate,
                slippage_bps=slippage_bps,
                engine=engine,
                order_time_to_live_bars=order_time_to_live_bars,
                parameters=combo,
                created_by=created_by,
                batch_id=batch.id,
            )
        record_audit_event(
            workspace=workspace,
            action="backtest.sweep_created",
            actor=created_by,
            target_type="backtest_batch",
            target_id=str(batch.id),
            metadata={"runs": len(combinations)},
        )
        from .experiments import register_batch_experiment

        register_batch_experiment(
            workspace=workspace,
            batch=batch,
            name=experiment_name,
            hypothesis=hypothesis,
            created_by=created_by,
        )
    return batch


def create_walk_forward(
    *,
    workspace: Workspace,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    start,
    end,
    parameter_grid: dict,
    train_bars: int = 60,
    test_bars: int = 20,
    initial_capital: Decimal = Decimal("10000"),
    fee_rate: Decimal = Decimal("0.001"),
    slippage_bps: Decimal = Decimal("0"),
    engine: str = BacktestRun.Engine.BAR,
    order_time_to_live_bars: int | None = None,
    experiment_name: str = "",
    hypothesis: str = "",
    created_by=None,
) -> BacktestBatch:
    if train_bars < 2 or test_bars < 2:
        raise ValidationError({"train_bars": "Train and test bars must be at least 2."})
    combinations = _grid_combinations(parameter_grid)
    timestamps = list(
        Candle.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            timestamp__gte=start,
            timestamp__lte=end,
        )
        .order_by("timestamp")
        .values_list("timestamp", flat=True)
    )
    step = test_bars
    windows = []
    index = 0
    while index + train_bars + test_bars <= len(timestamps):
        windows.append((index, index + train_bars, index + train_bars + test_bars))
        index += step
    if not windows:
        raise ValidationError(
            {"train_bars": "The range is too short for the train and test window sizes."}
        )
    total_runs = len(windows) * len(combinations) * 2
    if total_runs > MAX_BATCH_RUNS * 2:
        raise ValidationError(
            {"parameter_grid": "The walk-forward study has too many runs. Reduce the grid or windows."}
        )
    with transaction.atomic():
        batch = BacktestBatch.objects.create(
            workspace=workspace,
            kind=BacktestBatch.Kind.WALKFORWARD,
            status=BacktestBatch.Status.PENDING,
            parameters={
                "parameter_grid": parameter_grid,
                "timeframe": timeframe,
                "instrument_id": str(instrument.id),
                "strategy_version_id": str(strategy_version.id),
                "train_bars": train_bars,
                "test_bars": test_bars,
                "windows": len(windows),
            },
            total_runs=total_runs,
            created_by=created_by,
        )
        for window_index, (train_start, train_end, test_end) in enumerate(windows):
            train_start_ts = timestamps[train_start]
            train_end_ts = timestamps[train_end - 1]
            test_start_ts = timestamps[train_end]
            test_end_ts = timestamps[test_end - 1]
            for combo in combinations:
                for segment, seg_start, seg_end in (
                    ("train", train_start_ts, train_end_ts),
                    ("test", test_start_ts, test_end_ts),
                ):
                    params = dict(combo)
                    params["_walkforward"] = {
                        "window": window_index,
                        "segment": segment,
                    }
                    create_backtest_run(
                        workspace=workspace,
                        strategy_version=strategy_version,
                        instrument=instrument,
                        timeframe=timeframe,
                        start=seg_start,
                        end=seg_end,
                        initial_capital=initial_capital,
                        fee_rate=fee_rate,
                        slippage_bps=slippage_bps,
                        engine=engine,
                        order_time_to_live_bars=order_time_to_live_bars,
                        parameters=params,
                        created_by=created_by,
                        batch_id=batch.id,
                    )
        record_audit_event(
            workspace=workspace,
            action="backtest.walkforward_created",
            actor=created_by,
            target_type="backtest_batch",
            target_id=str(batch.id),
            metadata={"runs": total_runs, "windows": len(windows)},
        )
        from .experiments import register_batch_experiment

        register_batch_experiment(
            workspace=workspace,
            batch=batch,
            name=experiment_name,
            hypothesis=hypothesis,
            created_by=created_by,
        )
    return batch


def _metric_value(metrics: dict, key: str) -> Decimal:
    try:
        return Decimal(str((metrics or {}).get(key, "0")))
    except Exception:  # noqa: BLE001
        return Decimal("0")


def _summarize_batch(batch: BacktestBatch, runs: list[BacktestRun]) -> dict:
    summaries = []
    for run in runs:
        params = dict(run.parameters or {})
        walkforward = params.pop("_walkforward", None)
        summaries.append(
            {
                "run_id": str(run.id),
                "status": run.status,
                "parameters": params,
                "walkforward": walkforward,
                "metrics": {
                    key: (run.metrics or {}).get(key)
                    for key in ("total_return", "max_drawdown", "sharpe", "final_equity", "trade_count")
                },
            }
        )
    completed = [run for run in runs if run.status == BacktestRun.Status.COMPLETED]
    best = max(
        completed,
        key=lambda run: _metric_value(run.metrics or {}, "total_return"),
        default=None,
    )
    metrics = {
        "run_count": len(runs),
        "completed_count": len(completed),
        "failed_count": sum(1 for run in runs if run.status == BacktestRun.Status.FAILED),
        "best_run_id": str(best.id) if best else None,
        "best_total_return": (best.metrics or {}).get("total_return") if best else None,
        "best_parameters": (best.parameters or {}) if best else None,
        "runs": summaries,
    }
    if batch.kind == BacktestBatch.Kind.WALKFORWARD:
        folds = {}
        for run in runs:
            params = dict(run.parameters or {})
            wf = params.pop("_walkforward", None) or {}
            segment = wf.get("segment")
            window = wf.get("window", 0)
            key = str(window)
            folds.setdefault(key, {"window": window, "train": [], "test": []})
            if segment in ("train", "test"):
                folds[key][segment].append(run)
        fold_summary = []
        for key in sorted(folds, key=lambda item: int(item)):
            fold = folds[key]
            train_runs = fold["train"]
            best_train = max(
                train_runs,
                key=lambda run: _metric_value(run.metrics or {}, "total_return"),
                default=None,
            )
            if best_train is None:
                continue
            best_params = dict(best_train.parameters or {})
            best_params.pop("_walkforward", None)
            matching_test = next(
                (
                    run
                    for run in fold["test"]
                    if dict(run.parameters or {}).get("_walkforward", {}).get("window")
                    == fold["window"]
                    and {
                        key: value
                        for key, value in dict(run.parameters or {}).items()
                        if key != "_walkforward"
                    }
                    == best_params
                ),
                None,
            )
            fold_summary.append(
                {
                    "window": fold["window"],
                    "best_parameters": best_params,
                    "train_metrics": best_train.metrics,
                    "test_run_id": str(matching_test.id) if matching_test else None,
                    "test_metrics": matching_test.metrics if matching_test else None,
                    "test_status": matching_test.status if matching_test else None,
                }
            )
        metrics["folds"] = fold_summary
        metrics["fold_count"] = len(fold_summary)
    return metrics


def execute_backtest_batch(batch_id, *, runner: StrategyRunner) -> BacktestBatch | None:
    """Run every pending run in a batch and store the aggregate summary."""
    batch = BacktestBatch.objects.filter(pk=batch_id).first()
    if batch is None:
        return None
    if batch.status not in (BacktestBatch.Status.PENDING, BacktestBatch.Status.RUNNING):
        return batch
    BacktestBatch.objects.filter(pk=batch.pk).update(
        status=BacktestBatch.Status.RUNNING, updated_at=timezone.now()
    )
    batch.status = BacktestBatch.Status.RUNNING
    try:
        runs = list(BacktestRun.objects.filter(batch_id=batch.id).order_by("created_at", "id"))
        for run in runs:
            if run.status == BacktestRun.Status.PENDING:
                execute_backtest_run(run.id, runner=runner)
        runs = list(BacktestRun.objects.filter(batch_id=batch.id).order_by("created_at", "id"))
        batch.metrics = _summarize_batch(batch, runs)
        batch.completed_runs = sum(
            1 for run in runs if run.status == BacktestRun.Status.COMPLETED
        )
        batch.status = BacktestBatch.Status.COMPLETED
        batch.error_message = ""
    except Exception:  # noqa: BLE001
        logger.exception("Backtest batch %s failed unexpectedly", batch.id)
        batch.status = BacktestBatch.Status.FAILED
        batch.error_message = BACKTEST_FAILURE_MESSAGE
    batch.save(
        update_fields=[
            "status",
            "metrics",
            "completed_runs",
            "error_message",
            "updated_at",
        ]
    )
    record_audit_event(
        workspace=batch.workspace,
        action="backtest.batch_finished",
        actor=batch.created_by,
        target_type="backtest_batch",
        target_id=str(batch.id),
        metadata={"status": batch.status, "completed_runs": batch.completed_runs},
    )
    from .experiments import sync_batch_experiment

    sync_batch_experiment(batch)
    return batch


def create_portfolio_backtest(
    *,
    workspace: Workspace,
    name: str,
    timeframe: str,
    start,
    end,
    legs: list[dict],
    initial_capital: Decimal = Decimal("10000"),
    fee_rate: Decimal = Decimal("0.001"),
    slippage_bps: Decimal = Decimal("0"),
    created_by=None,
) -> PortfolioBacktest:
    if start is None or end is None or end <= start:
        raise ValidationError({"end": "End must be after start."})
    if initial_capital <= 0:
        raise ValidationError({"initial_capital": "Initial capital must be greater than zero."})
    if not isinstance(legs, list) or len(legs) < 2:
        raise ValidationError({"legs": "A portfolio backtest needs at least two legs."})
    if len(legs) > 20:
        raise ValidationError({"legs": "A portfolio backtest can have at most 20 legs."})
    normalized = []
    weights_total = Decimal("0")
    for index, leg in enumerate(legs):
        if not isinstance(leg, dict):
            raise ValidationError({"legs": f"Leg {index + 1} must be an object."})
        version = StrategyVersion.objects.filter(
            pk=leg.get("version_id"),
            strategy__workspace_id=workspace.id,
        ).first()
        if version is None:
            raise ValidationError({"legs": f"Leg {index + 1} strategy version is not found."})
        instrument = Instrument.objects.filter(pk=leg.get("instrument_id")).first()
        if instrument is None:
            raise ValidationError({"legs": f"Leg {index + 1} instrument is not found."})
        weight = Decimal(str(leg.get("weight", "1")))
        if weight <= 0:
            raise ValidationError({"legs": f"Leg {index + 1} weight must be greater than zero."})
        normalized.append(
            {
                "version_id": str(version.id),
                "instrument_id": str(instrument.id),
                "weight": format(weight, "f"),
                "parameters": leg.get("parameters") or {},
            }
        )
        weights_total += weight
    # Normalise the weights so they sum to one.
    for leg in normalized:
        leg["normalized_weight"] = format(Decimal(leg["weight"]) / weights_total, "f")
    portfolio = PortfolioBacktest.objects.create(
        workspace=workspace,
        name=(name or "").strip()[:120],
        timeframe=timeframe,
        start=start,
        end=end,
        initial_capital=initial_capital,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
        legs=normalized,
        status=PortfolioBacktest.Status.PENDING,
        created_by=created_by,
    )
    record_audit_event(
        workspace=workspace,
        action="backtest.portfolio_created",
        actor=created_by,
        target_type="portfolio_backtest",
        target_id=str(portfolio.id),
        metadata={"legs": len(normalized)},
    )
    return portfolio


def _combined_curve(curves: list[list[dict]], weights: list[Decimal]) -> list[dict]:
    # Each leg already trades its allocated share of the portfolio capital, so
    # the combined curve is the sum of the leg equity values.
    points: dict = {}
    for curve, _weight in zip(curves, weights):
        for point in curve:
            ts = point["timestamp"]
            if ts not in points:
                points[ts] = Decimal("0")
            points[ts] += Decimal(str(point["equity"]))
    return [
        {"timestamp": ts, "equity": _money_text(points[ts])}
        for ts in sorted(points)
    ]


def _curve_metrics(equity_curve: list[dict], initial_capital: Decimal) -> dict:
    if not equity_curve:
        return {
            "final_equity": _money_text(initial_capital),
            "total_return": "0",
            "max_drawdown": "0",
        }
    equities = [Decimal(str(point["equity"])) for point in equity_curve]
    peak = equities[0]
    max_drawdown = Decimal("0")
    for equity in equities:
        if equity > peak:
            peak = equity
        if peak > 0:
            drawdown = (peak - equity) / peak
            if drawdown > max_drawdown:
                max_drawdown = drawdown
    final = equities[-1]
    total_return = (final - initial_capital) / initial_capital if initial_capital > 0 else Decimal("0")
    risk_metrics = {}
    if len(equities) > 1:
        try:
            from apps.analytics.risk import (
                conditional_value_at_risk,
                value_at_risk,
            )

            returns = [
                float((equities[i] / equities[i - 1]) - Decimal("1"))
                for i in range(1, len(equities))
            ]
            risk_metrics = {
                "value_at_risk_95": format(
                    Decimal(str(value_at_risk(returns, confidence=0.95))).quantize(
                        Decimal("0.0000000001")
                    ),
                    "f",
                ),
                "conditional_value_at_risk_95": format(
                    Decimal(
                        str(conditional_value_at_risk(returns, confidence=0.95))
                    ).quantize(Decimal("0.0000000001")),
                    "f",
                ),
            }
        except Exception:  # noqa: BLE001
            risk_metrics = {}
    metrics = {
        "final_equity": _money_text(final),
        "total_return": format(total_return.quantize(Decimal("0.0000000001")), "f"),
        "max_drawdown": format(max_drawdown.quantize(Decimal("0.0000000001")), "f"),
    }
    metrics.update(risk_metrics)
    return metrics


def execute_portfolio_backtest(
    portfolio_id, *, runner: StrategyRunner
) -> PortfolioBacktest | None:
    portfolio = (
        PortfolioBacktest.objects.select_related("workspace", "created_by")
        .filter(pk=portfolio_id)
        .first()
    )
    if portfolio is None:
        return None
    if portfolio.status not in (
        PortfolioBacktest.Status.PENDING,
        PortfolioBacktest.Status.RUNNING,
    ):
        return portfolio
    PortfolioBacktest.objects.filter(pk=portfolio.pk).update(
        status=PortfolioBacktest.Status.RUNNING, updated_at=timezone.now()
    )
    portfolio.status = PortfolioBacktest.Status.RUNNING
    try:
        curves = []
        weights = []
        leg_results = []
        for index, leg in enumerate(portfolio.legs or []):
            version = StrategyVersion.objects.get(pk=leg["version_id"])
            instrument = Instrument.objects.get(pk=leg["instrument_id"])
            weight = Decimal(str(leg.get("normalized_weight") or leg["weight"]))
            leg_capital = (portfolio.initial_capital * weight).quantize(Decimal("0.0000000001"))
            try:
                run = execute_backtest(
                    workspace=portfolio.workspace,
                    strategy_version=version,
                    instrument=instrument,
                    timeframe=portfolio.timeframe,
                    start=portfolio.start,
                    end=portfolio.end,
                    runner=runner,
                    initial_capital=leg_capital,
                    fee_rate=portfolio.fee_rate,
                    slippage_bps=portfolio.slippage_bps,
                    parameters=leg.get("parameters") or {},
                    created_by=portfolio.created_by,
                )
                curves.append(run.equity_curve or [])
                weights.append(weight)
                leg_results.append(
                    {
                        "index": index,
                        "version_id": str(version.id),
                        "instrument_id": str(instrument.id),
                        "weight": format(weight, "f"),
                        "run_id": str(run.id),
                        "status": run.status,
                        "metrics": run.metrics,
                        "error_message": run.error_message,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                leg_results.append(
                    {
                        "index": index,
                        "version_id": str(version.id),
                        "instrument_id": str(instrument.id),
                        "weight": format(weight, "f"),
                        "status": "failed",
                        "error": str(exc),
                    }
                )
        portfolio.leg_results = leg_results
        completed_legs = [item for item in leg_results if item["status"] == "completed"]
        if not completed_legs:
            portfolio.status = PortfolioBacktest.Status.FAILED
            portfolio.error_message = "All portfolio legs failed."
            portfolio.metrics = {"leg_count": len(leg_results), "completed_count": 0}
            portfolio.equity_curve = []
        else:
            portfolio.equity_curve = _combined_curve(curves, weights) if len(curves) == len(weights) else []
            metrics = _curve_metrics(portfolio.equity_curve, portfolio.initial_capital)
            metrics.update(
                {
                    "leg_count": len(leg_results),
                    "completed_count": len(completed_legs),
                    "failed_count": len(leg_results) - len(completed_legs),
                }
            )
            portfolio.metrics = metrics
            portfolio.status = PortfolioBacktest.Status.COMPLETED
            portfolio.error_message = ""
    except Exception:  # noqa: BLE001
        logger.exception("Portfolio backtest %s failed unexpectedly", portfolio.id)
        portfolio.status = PortfolioBacktest.Status.FAILED
        portfolio.error_message = BACKTEST_FAILURE_MESSAGE
    portfolio.save(
        update_fields=[
            "status",
            "metrics",
            "equity_curve",
            "leg_results",
            "error_message",
            "updated_at",
        ]
    )
    record_audit_event(
        workspace=portfolio.workspace,
        action="backtest.portfolio_finished",
        actor=portfolio.created_by,
        target_type="portfolio_backtest",
        target_id=str(portfolio.id),
        metadata={"status": portfolio.status},
    )
    return portfolio


def enqueue_backtest_batch(batch: BacktestBatch) -> None:
    from .tasks import enqueue_batch

    enqueue_batch(batch)


def enqueue_portfolio_backtest(portfolio: PortfolioBacktest) -> None:
    from .tasks import enqueue_portfolio

    enqueue_portfolio(portfolio)
