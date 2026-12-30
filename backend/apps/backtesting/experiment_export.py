"""Self-contained archival bundles for registered research experiments.

A bundle is a JSON document that carries everything needed to audit a
registered experiment offline: the pinned definition and fingerprint, the
hypothesis, the result metrics snapshot, a readable snapshot of every pinned
run (for a batch, each planned run) and the most recent verification report.
A SHA-256 checksum over the bundle body detects edits to the archive. The
same run summary can be rendered as CSV for spreadsheets.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json

from django.utils import timezone

from apps.workspaces.models import AuditLog
from apps.workspaces.services import record_audit_event

from .experiments import experiment_definition, experiment_fingerprint
from .models import BacktestRun, Experiment

BUNDLE_VERSION = 1

CSV_COLUMNS = (
    "run_id",
    "status",
    "fingerprint",
    "instrument_symbol",
    "timeframe",
    "start",
    "end",
    "parameters",
    "engine_version",
    "data_hash",
    "total_return",
    "max_drawdown",
    "sharpe",
    "final_equity",
    "trade_count",
)


def last_verification(experiment: Experiment) -> dict | None:
    """Return the latest recorded verification report for ``experiment``."""
    entry = (
        AuditLog.objects.filter(
            workspace_id=experiment.workspace_id,
            action="experiment.verified",
            target_type="experiment",
            target_id=str(experiment.id),
        )
        .order_by("-id")
        .first()
    )
    if entry is None:
        return None
    report = dict(entry.metadata or {})
    report["recorded_at"] = entry.created_at.isoformat()
    return report


def _run_snapshot(run: BacktestRun) -> dict:
    return {
        "run_id": str(run.id),
        "status": run.status,
        "fingerprint": experiment_fingerprint(run),
        "definition": experiment_definition(run),
        "data_hash": run.data_hash,
        "engine_version": run.engine_version,
        "metrics": run.metrics or {},
    }


def _bundle_runs(experiment: Experiment) -> list[BacktestRun]:
    if experiment.kind == Experiment.Kind.BATCH:
        if not experiment.batch_id:
            return []
        return list(
            BacktestRun.objects.filter(batch_id=experiment.batch_id)
            .select_related("strategy_version__strategy", "instrument")
            .order_by("created_at", "id")
        )
    if not experiment.run_id:
        return []
    run = (
        BacktestRun.objects.filter(pk=experiment.run_id)
        .select_related("strategy_version__strategy", "instrument")
        .first()
    )
    return [run] if run is not None else []


def bundle_checksum(bundle: dict) -> str:
    """Return the SHA-256 checksum of a bundle, excluding the checksum field."""
    payload = {key: value for key, value in bundle.items() if key != "checksum"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def verify_bundle_checksum(bundle: dict) -> bool:
    """Return whether ``bundle`` still matches its recorded checksum."""
    checksum = bundle.get("checksum")
    return bool(checksum) and checksum == bundle_checksum(bundle)


def build_experiment_bundle(
    experiment: Experiment, *, verification: dict | None = None
) -> dict:
    """Build the archival bundle for ``experiment`` with its checksum."""
    fresh = (
        Experiment.objects.select_related("workspace")
        .filter(pk=experiment.pk)
        .first()
        or experiment
    )
    runs = _bundle_runs(fresh)
    bundle = {
        "bundle_version": BUNDLE_VERSION,
        "exported_at": timezone.now().isoformat(),
        "kind": fresh.kind,
        "workspace_id": str(fresh.workspace_id),
        "experiment": {
            "id": str(fresh.id),
            "name": fresh.name,
            "hypothesis": fresh.hypothesis,
            "kind": fresh.kind,
            "fingerprint": fresh.fingerprint,
            "definition": fresh.definition or {},
            "data_hash": fresh.data_hash,
            "engine_version": fresh.engine_version,
            "run_id": str(fresh.run_id) if fresh.run_id else None,
            "batch_id": str(fresh.batch_id) if fresh.batch_id else None,
            "metrics": fresh.metrics or {},
            "created_by_id": str(fresh.created_by_id) if fresh.created_by_id else None,
            "created_at": fresh.created_at.isoformat(),
            "updated_at": fresh.updated_at.isoformat(),
        },
        "runs": [_run_snapshot(run) for run in runs],
        "verification": (
            verification
            if verification is not None
            else last_verification(fresh)
        ),
    }
    bundle["checksum"] = bundle_checksum(bundle)
    return bundle


def export_experiment_bundle(
    experiment: Experiment, *, verification: dict | None = None, actor=None
) -> dict:
    """Build and audit the archival bundle for ``experiment``."""
    bundle = build_experiment_bundle(experiment, verification=verification)
    record_audit_event(
        workspace=experiment.workspace,
        action="experiment.exported",
        actor=actor,
        target_type="experiment",
        target_id=str(experiment.id),
        metadata={
            "fingerprint": experiment.fingerprint,
            "kind": experiment.kind,
            "checksum": bundle["checksum"],
            "runs": len(bundle["runs"]),
        },
    )
    return bundle


def bundle_json(bundle: dict) -> str:
    """Render a bundle as stable, indented JSON."""
    return json.dumps(bundle, indent=2, sort_keys=True, default=str)


def bundle_runs_csv(bundle: dict) -> str:
    """Render the bundle's run snapshots as CSV (one row per pinned run)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for run in bundle.get("runs") or []:
        definition = run.get("definition") or {}
        metrics = run.get("metrics") or {}
        writer.writerow(
            [
                run.get("run_id", ""),
                run.get("status", ""),
                run.get("fingerprint", ""),
                definition.get("instrument_symbol", ""),
                definition.get("timeframe", ""),
                definition.get("start", ""),
                definition.get("end", ""),
                json.dumps(definition.get("parameters") or {}, sort_keys=True),
                run.get("engine_version", ""),
                run.get("data_hash", ""),
                "" if metrics.get("total_return") is None else metrics.get("total_return"),
                "" if metrics.get("max_drawdown") is None else metrics.get("max_drawdown"),
                "" if metrics.get("sharpe") is None else metrics.get("sharpe"),
                "" if metrics.get("final_equity") is None else metrics.get("final_equity"),
                "" if metrics.get("trade_count") is None else metrics.get("trade_count"),
            ]
        )
    return buffer.getvalue()


def bundle_filename(experiment: Experiment, extension: str = "json") -> str:
    """Return the download filename for an experiment bundle."""
    return f"experiment-{experiment.fingerprint[:12]}-{experiment.id}.{extension}"