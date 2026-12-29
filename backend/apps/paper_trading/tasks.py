"""Celery tasks for paper trading."""

from datetime import timedelta, timezone as dt_timezone

from celery import shared_task
from django.utils.dateparse import parse_datetime

from apps.markets.models import Instrument
from apps.workspaces.jobs import scheduled_job

from .integrity import evaluate_paper_reconciliation as evaluate_paper_reconciliation_service
from .models import PaperAccount
from .services import (
    catch_up_strategy_links,
    evaluate_paper_drift as evaluate_paper_drift_service,
    evaluate_paper_execution_anomalies as evaluate_paper_execution_anomalies_service,
    evaluate_paper_link_lag as evaluate_paper_link_lag_service,
    evaluate_paper_risk_alerts as evaluate_paper_risk_alerts_service,
    evaluate_paper_safety_pauses as evaluate_paper_safety_pauses_service,
    process_new_candles,
    process_pending_orders,
    record_all_equity_snapshots,
)


@shared_task
@scheduled_job
def process_paper_pending_orders() -> int:
    """Fill or reject pending limit orders for every active paper account."""
    changed = 0
    for account in PaperAccount.objects.filter(is_active=True):
        changed += process_pending_orders(account=account)
    return changed


@shared_task
@scheduled_job
def catch_up_paper_strategy_links() -> int:
    """Catch up missed candles and retry failed bars for active links."""
    return catch_up_strategy_links()


@shared_task
@scheduled_job
def evaluate_paper_safety_pauses() -> int:
    """Scheduled task: auto-pause accounts and links on safety breaches."""
    return evaluate_paper_safety_pauses_service()


@shared_task
@scheduled_job
def evaluate_paper_drift() -> int:
    """Scheduled task: alert when paper results drift from matching backtests."""
    return evaluate_paper_drift_service()


@shared_task
@scheduled_job
def evaluate_paper_link_lag() -> int:
    """Scheduled task: alert when a strategy link falls behind real time."""
    return evaluate_paper_link_lag_service()


@shared_task
@scheduled_job
def evaluate_paper_risk_alerts() -> int:
    """Scheduled task: raise alerts for material paper risk."""
    return evaluate_paper_risk_alerts_service()


@shared_task
@scheduled_job
def evaluate_paper_execution_anomalies() -> int:
    """Scheduled task: scan recent paper fills for execution anomalies."""
    return evaluate_paper_execution_anomalies_service()


@shared_task
@scheduled_job
def reconcile_paper_accounts() -> dict:
    """Scheduled task: reconcile active paper accounts and auto-pause mismatches."""
    return evaluate_paper_reconciliation_service()


@shared_task
@scheduled_job
def record_paper_equity_snapshots() -> int:
    """Record one daily equity row for every active paper account."""
    return record_all_equity_snapshots()


@shared_task
def run_paper_strategy_links(instrument_id, timeframe: str, timestamps) -> int:
    """Run paper strategy links for newly arrived candles."""
    instrument = Instrument.objects.filter(pk=instrument_id).first()
    if instrument is None:
        return 0
    parsed = []
    for raw in timestamps:
        value = parse_datetime(raw) if isinstance(raw, str) else raw
        if value is None:
            continue
        if value.tzinfo is None:
            value = value.replace(tzinfo=dt_timezone.utc)
        parsed.append(value)
    return process_new_candles(
        instrument=instrument,
        timeframe=timeframe,
        timestamps=parsed,
    )


def prune_old_equity_snapshots() -> int:
    """Delete paper equity snapshots older than the retention window."""
    from django.conf import settings
    from django.utils import timezone

    from .models import PaperEquitySnapshot

    raw = getattr(settings, "PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS", 0)
    try:
        days = int(raw)
    except (TypeError, ValueError):
        days = 0
    if days <= 0:
        return 0
    cutoff_date = (timezone.now() - timedelta(days=days)).date()
    deleted, _ = PaperEquitySnapshot.objects.filter(
        recorded_for__lt=cutoff_date
    ).delete()
    return deleted
