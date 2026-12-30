"""Retention policy for research experiments and their pinned backtest runs.

Experiments are archival research evidence and are kept forever by default
(``EXPERIMENT_RETENTION_DAYS`` = 0). Backtest runs can be pruned after
``BACKTEST_RUN_RETENTION_DAYS`` (default 0, off), but a run pinned by an
experiment - and every run in a batch pinned by a batch experiment - is
protected while that experiment exists. Deleting a pinned run or batch by
other means (workspace deletion, manual removal) leaves the experiment
snapshot intact through ``SET_NULL``: it stays listable and exportable, and
verification reports the pinned result as missing.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.workspaces.models import Workspace
from apps.workspaces.services import record_audit_event

from .models import BacktestRun, Experiment

logger = logging.getLogger(__name__)

TERMINAL_RUN_STATUSES = (BacktestRun.Status.COMPLETED, BacktestRun.Status.FAILED)


def _retention_days(value) -> int:
    try:
        days = int(value)
    except (TypeError, ValueError):
        return 0
    return days if days > 0 else 0


def _settings_days(name: str) -> int:
    return _retention_days(getattr(settings, name, 0))


def _resolved_days(retention_days, setting_name: str) -> int:
    if retention_days is None:
        return _settings_days(setting_name)
    return _retention_days(retention_days)


def _group_by_workspace(rows) -> dict:
    grouped: dict = {}
    for row_id, workspace_id in rows:
        grouped.setdefault(workspace_id, []).append(row_id)
    return grouped


def prune_old_backtest_runs(*, retention_days=None, now=None, dry_run=False) -> int:
    """Delete unpinned completed/failed runs older than the retention window.

    Runs pinned by a single-run experiment, and runs whose batch is pinned by
    a batch experiment, are never deleted while that experiment exists.
    Pending and running runs are skipped. Returns the number of runs deleted
    (or that would be deleted with ``dry_run``).
    """
    days = _resolved_days(retention_days, "BACKTEST_RUN_RETENTION_DAYS")
    if days <= 0:
        return 0
    now = now or timezone.now()
    cutoff = now - timedelta(days=days)
    pinned_runs = Experiment.objects.filter(run__isnull=False).values("run_id")
    pinned_batches = Experiment.objects.filter(
        kind=Experiment.Kind.BATCH, batch__isnull=False
    ).values("batch_id")
    rows = list(
        BacktestRun.objects.filter(
            created_at__lt=cutoff, status__in=TERMINAL_RUN_STATUSES
        )
        .exclude(pk__in=pinned_runs)
        .exclude(batch_id__in=pinned_batches)
        .values_list("id", "workspace_id")
    )
    if not rows or dry_run:
        return len(rows)
    grouped = _group_by_workspace(rows)
    workspaces = Workspace.objects.in_bulk(list(grouped))
    deleted = 0
    with transaction.atomic():
        for workspace_id, run_ids in grouped.items():
            count, _ = BacktestRun.objects.filter(pk__in=run_ids).delete()
            deleted += count
            workspace = workspaces.get(workspace_id)
            if workspace is not None:
                record_audit_event(
                    workspace=workspace,
                    action="backtest.runs_pruned",
                    actor=None,
                    target_type="backtest_run",
                    metadata={"count": count, "retention_days": days},
                )
    logger.info("Pruned %d backtest run(s) older than %d days.", deleted, days)
    return deleted


def prune_old_experiments(*, retention_days=None, now=None, dry_run=False) -> int:
    """Delete experiments older than ``EXPERIMENT_RETENTION_DAYS`` (default off).

    Pinned runs are not deleted here; they become eligible for run retention
    once the experiment that referenced them is gone. Returns the number of
    experiments deleted (or that would be deleted with ``dry_run``).
    """
    days = _resolved_days(retention_days, "EXPERIMENT_RETENTION_DAYS")
    if days <= 0:
        return 0
    now = now or timezone.now()
    cutoff = now - timedelta(days=days)
    rows = list(
        Experiment.objects.filter(created_at__lt=cutoff).values_list(
            "id", "workspace_id"
        )
    )
    if not rows or dry_run:
        return len(rows)
    grouped = _group_by_workspace(rows)
    workspaces = Workspace.objects.in_bulk(list(grouped))
    deleted = 0
    with transaction.atomic():
        for workspace_id, experiment_ids in grouped.items():
            count, _ = Experiment.objects.filter(pk__in=experiment_ids).delete()
            deleted += count
            workspace = workspaces.get(workspace_id)
            if workspace is not None:
                record_audit_event(
                    workspace=workspace,
                    action="experiment.pruned",
                    actor=None,
                    target_type="experiment",
                    metadata={"count": count, "retention_days": days},
                )
    logger.info("Pruned %d experiment(s) older than %d days.", deleted, days)
    return deleted