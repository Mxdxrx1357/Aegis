"""Experiment registry for reproducible research.

A research experiment is a completed backtest run pinned by its definition:
strategy version, instrument, time window, execution settings, parameters,
engine version and a hash of the candle data. The registry keeps a readable
snapshot of the definition and the result metrics, and is keyed by a
deterministic fingerprint so registering the same experiment twice (from the
same run or an equivalent rerun) returns the existing record instead of a
duplicate.

An experiment can also be registered before any result exists. A single-run
experiment is pre-registered from a backtest request (strategy version,
instrument, window, execution settings and parameters); the planned definition
and the current candle data hash are pinned at that point. When a completed
run with the same fingerprint appears it attaches to the pre-registered record.
A sweep or walk-forward study is pinned as one batch-level experiment whose
definition covers the batch parameters and every planned run; its metrics
snapshot follows the batch when it completes.

``verify_experiment`` reruns the pinned backtest from its stored inputs and
reports whether the result still reproduces (same metrics, curve and trades),
whether the stored definition still matches the run, and whether the candle
data or engine version changed since registration. A batch experiment verifies
every completed run in the batch and compares the rebuilt batch summary with
the registered snapshot.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.workspaces.models import Workspace
from apps.workspaces.services import record_audit_event

from .models import BacktestBatch, BacktestRun, Experiment, ExperimentVerification
from .services import (
    _candle_fingerprint,
    _normalise_parameter,
    _normalize_metrics,
    _serialise_timestamp,
    _validate_inputs,
    engine_version_for,
    verify_backtest_run,
)

NAME_MAX_LENGTH = 160

# Fields that identify an experiment. Display-only fields (symbol, exchange,
# strategy name) are left out so the fingerprint only depends on what decides
# the result.
_FINGERPRINT_FIELDS = (
    "strategy_version_id",
    "instrument_id",
    "timeframe",
    "signal_timeframe",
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
)


def _decimal_text(value) -> str | None:
    if value is None:
        return None
    return format(Decimal(value).normalize(), "f")


def experiment_definition(run: BacktestRun) -> dict:
    """Return the canonical, readable definition of ``run`` as an experiment."""
    version = run.strategy_version
    return {
        "strategy_id": str(version.strategy_id),
        "strategy_name": version.strategy.name,
        "strategy_version_id": str(run.strategy_version_id),
        "strategy_version": version.version,
        "instrument_id": str(run.instrument_id),
        "instrument_symbol": run.instrument.symbol,
        "instrument_exchange": run.instrument.exchange,
        "timeframe": run.timeframe,
        "signal_timeframe": run.signal_timeframe or "",
        "start": _serialise_timestamp(run.start),
        "end": _serialise_timestamp(run.end),
        "initial_capital": _decimal_text(run.initial_capital),
        "fee_rate": _decimal_text(run.fee_rate),
        "slippage_bps": _decimal_text(run.slippage_bps),
        "max_participation_rate": _decimal_text(run.max_participation_rate),
        "market_impact_bps": _decimal_text(run.market_impact_bps),
        "limit_offset_bps": _decimal_text(run.limit_offset_bps),
        "engine": run.engine,
        "order_time_to_live_bars": run.order_time_to_live_bars,
        "parameters": _normalise_parameter(run.parameters or {}),
        "engine_version": run.engine_version or engine_version_for(run.engine),
        "data_hash": run.data_hash or "",
    }


def experiment_fingerprint(run: BacktestRun) -> str:
    """Return the deterministic SHA-256 fingerprint of ``run`` as an experiment."""
    definition = experiment_definition(run)
    payload = {field: definition[field] for field in _FINGERPRINT_FIELDS}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _default_name(run: BacktestRun) -> str:
    version = run.strategy_version
    name = (
        f"{version.strategy.name} v{version.version} on {run.instrument.symbol} "
        f"({run.timeframe}, {_serialise_timestamp(run.start)} to "
        f"{_serialise_timestamp(run.end)})"
    )
    return name[:NAME_MAX_LENGTH]


def _clean_text(name, hypothesis, default_name) -> tuple[str, str]:
    cleaned_name = (name or "").strip() or default_name
    if len(cleaned_name) > NAME_MAX_LENGTH:
        raise ValidationError(
            {"name": f"Name must be at most {NAME_MAX_LENGTH} characters."}
        )
    return cleaned_name, (hypothesis or "").strip()


def planned_run_definition(
    *,
    workspace: Workspace,
    strategy_version,
    instrument,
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
) -> dict:
    """Validate a backtest request and return its pinned experiment definition.

    The definition and fingerprint are built from an unsaved ``BacktestRun``
    with the same fields ``create_backtest_run`` would store, so a completed
    run for this request later hashes to the same fingerprint as long as the
    candle data has not changed. No run or usage record is created.
    """
    normalized = _validate_inputs(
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
    planned = BacktestRun(
        workspace=workspace,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
        signal_timeframe=signal_timeframe or "",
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
        parameters=normalized,
        engine_version=engine_version_for(engine),
        data_hash=data_hash,
    )
    return experiment_definition(planned)


def _fingerprint_from_definition(definition: dict) -> str:
    payload = {field: definition[field] for field in _FINGERPRINT_FIELDS}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def pre_register_experiment(
    *,
    workspace: Workspace,
    strategy_version,
    instrument,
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
    name: str = "",
    hypothesis: str = "",
    created_by=None,
) -> tuple[Experiment, bool]:
    """Pin a planned backtest in the registry before any run exists.

    Returns ``(experiment, created)``. The fingerprint is computed from the
    planned definition and the current candle data hash, so a completed run
    created from the same request (with unchanged candle data) attaches to
    this record through ``register_experiment`` or ``attach_experiment_run``.
    Pre-registering the same request twice returns the existing record and
    leaves its name and hypothesis untouched.
    """
    definition = planned_run_definition(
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
    fingerprint = _fingerprint_from_definition(definition)
    default_name = (
        f"{definition['strategy_name']} v{definition['strategy_version']} on "
        f"{definition['instrument_symbol']} ({definition['timeframe']}, "
        f"{definition['start']} to {definition['end']})"
    )
    cleaned_name, cleaned_hypothesis = _clean_text(name, hypothesis, default_name)
    try:
        with transaction.atomic():
            experiment, created = Experiment.objects.get_or_create(
                workspace=workspace,
                fingerprint=fingerprint,
                defaults={
                    "kind": Experiment.Kind.RUN,
                    "name": cleaned_name,
                    "hypothesis": cleaned_hypothesis,
                    "definition": definition,
                    "data_hash": definition["data_hash"],
                    "engine_version": definition["engine_version"],
                    "run": None,
                    "batch": None,
                    "metrics": {},
                    "created_by": created_by,
                },
            )
            if created:
                record_audit_event(
                    workspace=workspace,
                    action="experiment.pre_registered",
                    actor=created_by,
                    target_type="experiment",
                    target_id=str(experiment.id),
                    metadata={
                        "fingerprint": fingerprint,
                        "name": experiment.name,
                        "kind": Experiment.Kind.RUN,
                    },
                )
    except IntegrityError:
        experiment = Experiment.objects.get(
            workspace=workspace, fingerprint=fingerprint
        )
        created = False
    return experiment, created


def attach_experiment_run(
    *, experiment: Experiment, run: BacktestRun, actor=None
) -> Experiment:
    """Attach a completed run to a pre-registered experiment with the same definition.

    The run must belong to the experiment's workspace, be completed and carry
    a data hash and engine version, and its fingerprint must equal the
    registered fingerprint. Attaching to an experiment that already pins a run
    is a no-op (an equivalent rerun leaves the pinned run untouched).
    """
    if experiment.kind != Experiment.Kind.RUN or experiment.batch_id is not None:
        raise ValidationError(
            {"run_id": "Only a single-run experiment can pin a backtest run."}
        )
    if run.workspace_id != experiment.workspace_id:
        raise ValidationError(
            {"run_id": "Backtest run must belong to this workspace."}
        )
    if run.status != BacktestRun.Status.COMPLETED:
        raise ValidationError(
            {"run_id": "Only a completed backtest can be attached."}
        )
    if not run.data_hash or not run.engine_version:
        raise ValidationError(
            {
                "run_id": "Backtest run has no data hash or engine version, "
                "so it cannot be pinned reproducibly."
            }
        )
    if experiment_fingerprint(run) != experiment.fingerprint:
        raise ValidationError(
            {
                "run_id": "Backtest run does not match the registered experiment "
                "definition (strategy, window, settings, parameters, engine "
                "version or candle data differ)."
            }
        )
    if experiment.run_id is not None:
        return experiment
    updated = Experiment.objects.filter(
        pk=experiment.pk, run__isnull=True
    ).update(
        run=run,
        metrics=run.metrics,
        data_hash=run.data_hash,
        engine_version=run.engine_version,
    )
    experiment.refresh_from_db()
    if updated:
        record_audit_event(
            workspace=experiment.workspace,
            action="experiment.run_attached",
            actor=actor,
            target_type="experiment",
            target_id=str(experiment.id),
            metadata={
                "fingerprint": experiment.fingerprint,
                "run_id": str(run.id),
                "name": experiment.name,
            },
        )
    return experiment

def register_experiment(
    *,
    workspace: Workspace,
    run: BacktestRun,
    name: str = "",
    hypothesis: str = "",
    created_by=None,
) -> tuple[Experiment, bool]:
    """Pin a completed backtest run in the workspace's experiment registry.

    Returns ``(experiment, created)``. The fingerprint of the run's definition
    is the registry key: registering the same run again, or an equivalent run
    with the same data, engine version and settings, returns the existing
    experiment with ``created=False`` and leaves its pinned run, metrics and
    hypothesis untouched.
    """
    if run.workspace_id != workspace.id:
        raise ValidationError(
            {"run_id": "Backtest run must belong to this workspace."}
        )
    if run.status != BacktestRun.Status.COMPLETED:
        raise ValidationError(
            {"run_id": "Only a completed backtest can be registered."}
        )
    if not run.data_hash or not run.engine_version:
        raise ValidationError(
            {
                "run_id": "Backtest run has no data hash or engine version, "
                "so it cannot be pinned reproducibly."
            }
        )
    cleaned_name, cleaned_hypothesis = _clean_text(name, hypothesis, _default_name(run))
    definition = experiment_definition(run)
    fingerprint = experiment_fingerprint(run)

    try:
        with transaction.atomic():
            experiment, created = Experiment.objects.get_or_create(
                workspace=workspace,
                fingerprint=fingerprint,
                defaults={
                    "kind": Experiment.Kind.RUN,
                    "name": cleaned_name,
                    "hypothesis": cleaned_hypothesis,
                    "definition": definition,
                    "data_hash": run.data_hash,
                    "engine_version": run.engine_version,
                    "run": run,
                    "batch": None,
                    "metrics": run.metrics,
                    "created_by": created_by,
                },
            )
            if created:
                record_audit_event(
                    workspace=workspace,
                    action="experiment.registered",
                    actor=created_by,
                    target_type="experiment",
                    target_id=str(experiment.id),
                    metadata={
                        "fingerprint": fingerprint,
                        "run_id": str(run.id),
                        "name": experiment.name,
                    },
                )
    except IntegrityError:
        # Another request registered the same fingerprint at the same time.
        experiment = Experiment.objects.get(
            workspace=workspace, fingerprint=fingerprint
        )
        created = False
    if (
        not created
        and experiment.kind == Experiment.Kind.RUN
        and experiment.run_id is None
    ):
        # A pre-registered experiment gets its result the first time a
        # matching completed run is registered.
        experiment = attach_experiment_run(
            experiment=experiment, run=run, actor=created_by
        )
    return experiment, created


def _batch_runs(batch: BacktestBatch) -> list[BacktestRun]:
    return list(
        BacktestRun.objects.filter(batch_id=batch.id)
        .select_related("strategy_version__strategy", "instrument", "workspace")
        .order_by("created_at", "id")
    )


def batch_definition(batch: BacktestBatch) -> dict:
    """Return the canonical, readable definition of a sweep/walk-forward batch."""
    runs = _batch_runs(batch)
    return {
        "kind": Experiment.Kind.BATCH,
        "batch_kind": batch.kind,
        "parameters": _normalise_parameter(batch.parameters or {}),
        "runs": [
            {
                "fingerprint": experiment_fingerprint(run),
                "definition": experiment_definition(run),
            }
            for run in runs
        ],
    }


def _batch_fingerprint_from_definition(definition: dict) -> str:
    payload = {
        "kind": definition["kind"],
        "batch_kind": definition["batch_kind"],
        "parameters": definition["parameters"],
        "runs": [item["fingerprint"] for item in definition["runs"]],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def batch_fingerprint(batch: BacktestBatch) -> str:
    """Return the deterministic SHA-256 fingerprint of a whole batch study."""
    return _batch_fingerprint_from_definition(batch_definition(batch))


def _default_batch_name(batch: BacktestBatch, runs: list[BacktestRun]) -> str:
    label = (
        "Walk-forward"
        if batch.kind == BacktestBatch.Kind.WALKFORWARD
        else "Parameter sweep"
    )
    first = experiment_definition(runs[0])
    name = (
        f"{label}: {first['strategy_name']} v{first['strategy_version']} on "
        f"{first['instrument_symbol']} ({first['timeframe']}, {len(runs)} runs)"
    )
    return name[:NAME_MAX_LENGTH]


def _batch_engine_version(runs: list[BacktestRun]) -> str:
    versions = {
        run.engine_version or engine_version_for(run.engine) for run in runs
    }
    return versions.pop() if len(versions) == 1 else ""


def register_batch_experiment(
    *,
    workspace: Workspace,
    batch: BacktestBatch,
    name: str = "",
    hypothesis: str = "",
    created_by=None,
) -> tuple[Experiment, bool]:
    """Pin a parameter sweep or walk-forward batch as one experiment.

    Returns ``(experiment, created)``. The fingerprint covers the batch
    parameters and every planned run's definition and fingerprint, so the
    experiment exists before any result (registered while the batch is still
    pending) and stays the same record when the batch completes. Its metrics
    snapshot is copied from the batch by ``sync_batch_experiment`` (or at
    registration when the batch is already completed).
    """
    if batch.workspace_id != workspace.id:
        raise ValidationError(
            {"batch_id": "Backtest batch must belong to this workspace."}
        )
    runs = _batch_runs(batch)
    if not runs:
        raise ValidationError({"batch_id": "The batch has no runs to pin."})
    if any(not run.data_hash or not run.engine_version for run in runs):
        raise ValidationError(
            {
                "batch_id": "Every run in the batch needs a data hash and engine "
                "version to be pinned reproducibly."
            }
        )
    definition = batch_definition(batch)
    fingerprint = _batch_fingerprint_from_definition(definition)
    cleaned_name, cleaned_hypothesis = _clean_text(
        name, hypothesis, _default_batch_name(batch, runs)
    )
    completed = batch.status == BacktestBatch.Status.COMPLETED
    try:
        with transaction.atomic():
            experiment, created = Experiment.objects.get_or_create(
                workspace=workspace,
                fingerprint=fingerprint,
                defaults={
                    "kind": Experiment.Kind.BATCH,
                    "name": cleaned_name,
                    "hypothesis": cleaned_hypothesis,
                    "definition": definition,
                    "data_hash": "",
                    "engine_version": _batch_engine_version(runs),
                    "run": None,
                    "batch": batch,
                    "metrics": batch.metrics if completed else {},
                    "created_by": created_by,
                },
            )
            if created:
                record_audit_event(
                    workspace=workspace,
                    action=(
                        "experiment.registered"
                        if completed
                        else "experiment.pre_registered"
                    ),
                    actor=created_by,
                    target_type="experiment",
                    target_id=str(experiment.id),
                    metadata={
                        "fingerprint": fingerprint,
                        "batch_id": str(batch.id),
                        "kind": Experiment.Kind.BATCH,
                        "name": experiment.name,
                    },
                )
    except IntegrityError:
        experiment = Experiment.objects.get(
            workspace=workspace, fingerprint=fingerprint
        )
        created = False
    if completed:
        # A batch that completed without going through execute_backtest_batch
        # (or an experiment pre-registered before it completed) still gets its
        # result snapshot.
        sync_batch_experiment(batch)
        if not created:
            experiment.refresh_from_db()
    return experiment, created


def sync_batch_experiment(batch: BacktestBatch) -> int:
    """Copy a completed batch's summary into its pinned experiment snapshot(s).

    Returns the number of experiments whose metrics snapshot changed.
    """
    if batch.status != BacktestBatch.Status.COMPLETED:
        return 0
    updated = 0
    experiments = Experiment.objects.filter(
        workspace_id=batch.workspace_id,
        kind=Experiment.Kind.BATCH,
        batch=batch,
    )
    for experiment in experiments:
        if _normalize_metrics(experiment.metrics or {}) == _normalize_metrics(
            batch.metrics or {}
        ):
            continue
        experiment.metrics = batch.metrics
        experiment.save(update_fields=["metrics", "updated_at"])
        record_audit_event(
            workspace=experiment.workspace,
            action="experiment.results_recorded",
            actor=None,
            target_type="experiment",
            target_id=str(experiment.id),
            metadata={
                "fingerprint": experiment.fingerprint,
                "batch_id": str(batch.id),
                "completed_runs": batch.completed_runs,
            },
        )
        updated += 1
    return updated

def verify_experiment(experiment: Experiment, *, runner, actor=None) -> dict:
    """Rerun a pinned experiment and report whether it still reproduces.

    Each report is stored as an ``ExperimentVerification`` row (with the
    caller in ``verified_by`` when given) and audited as
    ``experiment.verified``; the response also carries ``verification_id``.
    """
    # Load the pinned record from the database so a caller holding an older
    # in-memory experiment never verifies stale inputs.
    fresh = Experiment.objects.filter(pk=experiment.pk).first()
    if fresh is not None:
        experiment = fresh
    is_batch = (
        experiment.kind == Experiment.Kind.BATCH
        or experiment.batch_id is not None
        or (experiment.definition or {}).get("kind") == Experiment.Kind.BATCH
    )
    if is_batch:
        result = _verify_batch_experiment(experiment, runner=runner)
    else:
        result = _verify_run_experiment(experiment, runner=runner)
    stored_report = json.loads(json.dumps(result, default=str))
    verification = ExperimentVerification.objects.create(
        experiment=experiment,
        kind=result.get("kind", Experiment.Kind.RUN),
        reproducible=bool(result["reproducible"]),
        run_available=bool(result["run_available"]),
        definition_changed=bool(result["definition_changed"]),
        matched=bool(result["matched"]),
        data_changed=bool(result["data_changed"]),
        engine_changed=bool(result["engine_changed"]),
        changed_fields=list(result["changed_fields"]),
        report=stored_report,
        verified_by=actor if getattr(actor, "pk", None) else None,
    )
    record_audit_event(
        workspace=experiment.workspace,
        action="experiment.verified",
        actor=verification.verified_by,
        target_type="experiment",
        target_id=str(experiment.id),
        metadata={
            "verification_id": verification.id,
            "fingerprint": experiment.fingerprint,
            "kind": result.get("kind", Experiment.Kind.RUN),
            "reproducible": result["reproducible"],
            "run_available": result["run_available"],
            "definition_changed": result["definition_changed"],
            "matched": result["matched"],
            "changed_fields": result["changed_fields"],
            "data_changed": result["data_changed"],
            "engine_changed": result["engine_changed"],
        },
    )
    result["verification_id"] = verification.id
    return result


def _verify_run_experiment(experiment: Experiment, *, runner) -> dict:
    """Rerun the pinned backtest and report whether the experiment reproduces.

    The check passes only when the pinned run still exists, its stored
    definition still hashes to the registered fingerprint, the rerun produces
    the same metrics, equity curve, trades and order events, and neither the
    candle data nor the engine version changed since registration.
    """
    # Load the pinned run from the database so a caller holding an older
    # in-memory experiment never verifies stale inputs.
    run = (
        BacktestRun.objects.filter(pk=experiment.run_id)
        .select_related("strategy_version__strategy", "instrument", "workspace")
        .first()
        if experiment.run_id
        else None
    )
    if run is None:
        definition = experiment.definition or {}
        result = {
            "experiment_id": str(experiment.id),
            "fingerprint": experiment.fingerprint,
            "reproducible": False,
            "run_available": False,
            "definition_changed": False,
            "matched": None,
            "changed_fields": [],
            "data_changed": False,
            "engine_changed": False,
            "stored_engine_version": experiment.engine_version,
            "current_engine_version": engine_version_for(
                definition.get("engine", BacktestRun.Engine.BAR)
            ),
            "stored_data_hash": experiment.data_hash,
            "current_data_hash": "",
            "stored_metrics": experiment.metrics,
            "rerun_metrics": None,
            "reason": "The pinned backtest run no longer exists.",
        }
    else:
        report = verify_backtest_run(run, runner=runner)
        definition_changed = experiment_fingerprint(run) != experiment.fingerprint
        reproducible = (
            bool(report["matched"])
            and not report["data_changed"]
            and not report["engine_changed"]
            and not definition_changed
        )
        reasons = []
        if definition_changed:
            reasons.append("the pinned run no longer matches the registered definition")
        if report["changed_fields"]:
            reasons.append(
                "the rerun differs in " + ", ".join(report["changed_fields"])
            )
        if report["data_changed"]:
            reasons.append("the stored candle data changed since registration")
        if report["engine_changed"]:
            reasons.append("the engine version changed since registration")
        result = {
            "experiment_id": str(experiment.id),
            "fingerprint": experiment.fingerprint,
            "reproducible": reproducible,
            "run_available": True,
            "definition_changed": definition_changed,
            "matched": report["matched"],
            "changed_fields": report["changed_fields"],
            "data_changed": report["data_changed"],
            "engine_changed": report["engine_changed"],
            "stored_engine_version": report["stored_engine_version"],
            "current_engine_version": report["current_engine_version"],
            "stored_data_hash": report["stored_data_hash"],
            "current_data_hash": report["current_data_hash"],
            "stored_metrics": report["stored_metrics"],
            "rerun_metrics": report["rerun_metrics"],
            "reason": "" if reproducible else "; ".join(reasons),
        }
    result["kind"] = Experiment.Kind.RUN
    return result


def _verify_batch_experiment(experiment: Experiment, *, runner) -> dict:
    """Verify every completed run in a pinned batch and its summary snapshot."""
    from .batches import _summarize_batch

    batch = (
        BacktestBatch.objects.filter(pk=experiment.batch_id).first()
        if experiment.batch_id
        else None
    )
    if batch is None:
        return {
            "experiment_id": str(experiment.id),
            "fingerprint": experiment.fingerprint,
            "reproducible": False,
            "run_available": False,
            "definition_changed": False,
            "matched": None,
            "changed_fields": [],
            "data_changed": False,
            "engine_changed": False,
            "stored_engine_version": experiment.engine_version,
            "current_engine_version": "",
            "stored_data_hash": experiment.data_hash,
            "current_data_hash": "",
            "stored_metrics": experiment.metrics,
            "rerun_metrics": None,
            "reason": "The pinned backtest batch no longer exists.",
            "kind": Experiment.Kind.BATCH,
            "batch_id": None,
            "runs": [],
        }
    runs = _batch_runs(batch)
    completed_runs = [
        run for run in runs if run.status == BacktestRun.Status.COMPLETED
    ]
    current_engine_version = _batch_engine_version(runs)
    definition_changed = (
        _batch_fingerprint_from_definition(batch_definition(batch))
        != experiment.fingerprint
    )
    if not completed_runs:
        reasons = []
        if definition_changed:
            reasons.append(
                "the pinned batch no longer matches the registered definition"
            )
        reasons.append("The pinned batch has no completed runs to verify yet.")
        return {
            "experiment_id": str(experiment.id),
            "fingerprint": experiment.fingerprint,
            "reproducible": False,
            "run_available": False,
            "definition_changed": definition_changed,
            "matched": None,
            "changed_fields": [],
            "data_changed": False,
            "engine_changed": False,
            "stored_engine_version": experiment.engine_version,
            "current_engine_version": current_engine_version,
            "stored_data_hash": experiment.data_hash,
            "current_data_hash": "",
            "stored_metrics": experiment.metrics,
            "rerun_metrics": None,
            "reason": "; ".join(reasons),
            "kind": Experiment.Kind.BATCH,
            "batch_id": str(batch.id),
            "runs": [],
        }
    changed_fields: list[str] = []
    run_reports = []
    data_changed = False
    engine_changed = False
    all_matched = True
    for run in completed_runs:
        report = verify_backtest_run(run, runner=runner)
        all_matched = all_matched and bool(report["matched"])
        data_changed = data_changed or report["data_changed"]
        engine_changed = engine_changed or report["engine_changed"]
        for field in report["changed_fields"]:
            if field not in changed_fields:
                changed_fields.append(field)
        run_reports.append(
            {
                "run_id": str(run.id),
                "matched": report["matched"],
                "changed_fields": report["changed_fields"],
                "data_changed": report["data_changed"],
                "engine_changed": report["engine_changed"],
            }
        )
    rerun_metrics = _summarize_batch(batch, runs)
    summary_matches = _normalize_metrics(rerun_metrics) == _normalize_metrics(
        experiment.metrics or {}
    )
    if not summary_matches and "metrics" not in changed_fields:
        changed_fields.append("metrics")
    matched = all_matched and summary_matches
    reproducible = (
        matched and not data_changed and not engine_changed and not definition_changed
    )
    reasons = []
    if definition_changed:
        reasons.append("the pinned batch no longer matches the registered definition")
    if changed_fields:
        reasons.append("the rerun differs in " + ", ".join(changed_fields))
    if data_changed:
        reasons.append("the stored candle data changed since registration")
    if engine_changed:
        reasons.append("the engine version changed since registration")
    return {
        "experiment_id": str(experiment.id),
        "fingerprint": experiment.fingerprint,
        "reproducible": reproducible,
        "run_available": True,
        "definition_changed": definition_changed,
        "matched": matched,
        "changed_fields": changed_fields,
        "data_changed": data_changed,
        "engine_changed": engine_changed,
        "stored_engine_version": experiment.engine_version,
        "current_engine_version": current_engine_version,
        "stored_data_hash": experiment.data_hash,
        "current_data_hash": "",
        "stored_metrics": experiment.metrics,
        "rerun_metrics": rerun_metrics,
        "reason": "" if reproducible else "; ".join(reasons),
        "kind": Experiment.Kind.BATCH,
        "batch_id": str(batch.id),
        "runs": run_reports,
    }