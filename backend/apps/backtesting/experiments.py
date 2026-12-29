"""Experiment registry for reproducible research.

A research experiment is a completed backtest run pinned by its definition:
strategy version, instrument, time window, execution settings, parameters,
engine version and a hash of the candle data. The registry keeps a readable
snapshot of the definition and the result metrics, and is keyed by a
deterministic fingerprint so registering the same experiment twice (from the
same run or an equivalent rerun) returns the existing record instead of a
duplicate.

``verify_experiment`` reruns the pinned backtest from its stored inputs and
reports whether the result still reproduces (same metrics, curve and trades),
whether the stored definition still matches the run, and whether the candle
data or engine version changed since registration.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.workspaces.models import Workspace
from apps.workspaces.services import record_audit_event

from .models import BacktestRun, Experiment
from .services import (
    _normalise_parameter,
    _serialise_timestamp,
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
    cleaned_name = (name or "").strip() or _default_name(run)
    if len(cleaned_name) > NAME_MAX_LENGTH:
        raise ValidationError(
            {"name": f"Name must be at most {NAME_MAX_LENGTH} characters."}
        )
    cleaned_hypothesis = (hypothesis or "").strip()
    definition = experiment_definition(run)
    fingerprint = experiment_fingerprint(run)

    try:
        with transaction.atomic():
            experiment, created = Experiment.objects.get_or_create(
                workspace=workspace,
                fingerprint=fingerprint,
                defaults={
                    "name": cleaned_name,
                    "hypothesis": cleaned_hypothesis,
                    "definition": definition,
                    "data_hash": run.data_hash,
                    "engine_version": run.engine_version,
                    "run": run,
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
    return experiment, created


def verify_experiment(experiment: Experiment, *, runner) -> dict:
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
    record_audit_event(
        workspace=experiment.workspace,
        action="experiment.verified",
        actor=None,
        target_type="experiment",
        target_id=str(experiment.id),
        metadata={
            "fingerprint": experiment.fingerprint,
            "reproducible": result["reproducible"],
            "run_available": result["run_available"],
            "definition_changed": result["definition_changed"],
            "matched": result["matched"],
            "changed_fields": result["changed_fields"],
            "data_changed": result["data_changed"],
            "engine_changed": result["engine_changed"],
        },
    )
    return result