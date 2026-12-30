"""Celery tasks for workspace operations."""

from celery import shared_task
from django.utils import timezone

from .jobs import scheduled_job
from .models import ServiceHeartbeat
from .services import (
    check_service_health as check_service_health_service,
    cleanup_old_audit_logs as cleanup_old_audit_logs_service,
    escalate_stale_alerts,
    process_due_alert_deliveries,
    record_service_heartbeat,
    send_api_token_expiry_reminders as send_api_token_expiry_reminders_service,
)


@shared_task
@scheduled_job
def process_alert_deliveries() -> int:
    """Retry failed alert deliveries and send deferred quiet-hour deliveries."""
    return process_due_alert_deliveries()


@shared_task
@scheduled_job
def escalate_unacknowledged_alerts() -> int:
    """Send one escalation notice for alerts left open too long."""
    return escalate_stale_alerts()


@shared_task
@scheduled_job
def record_celery_heartbeat() -> str:
    """Record that Beat scheduled a task and a Celery worker ran it."""
    record_service_heartbeat(
        ServiceHeartbeat.Service.CELERY_WORKER_BEAT,
        {"recorded_at": timezone.now().isoformat()},
    )
    return "ok"


@shared_task
@scheduled_job
def cleanup_old_audit_logs() -> int:
    """Delete audit logs older than the configured retention window."""
    return cleanup_old_audit_logs_service()


@shared_task
@scheduled_job
def check_service_heartbeats() -> int:
    """Raise or resolve service health alerts for stale heartbeats and queues."""
    return check_service_health_service()


@shared_task
def maintain_scheduled_jobs() -> dict:
    """Reap expired job leases and refresh dead-letter alerts."""
    from .jobs import maintain_scheduled_jobs as maintain

    return maintain()


@shared_task
@scheduled_job
def send_api_token_expiry_reminders() -> int:
    """Email workspace owners before their API tokens expire."""
    return send_api_token_expiry_reminders_service()



@shared_task
@scheduled_job
def evaluate_secret_rotation_task() -> int:
    """Raise alerts for stale or old-key workspace secrets."""
    from .services import evaluate_secret_rotation

    return evaluate_secret_rotation()


@shared_task
@scheduled_job
def backup_restore_drill_task() -> dict:
    """Run a backup restore drill and return its summary."""
    from .services import run_backup_restore_drill

    return run_backup_restore_drill()


@shared_task(ignore_result=True)
@scheduled_job
def run_data_retention() -> int:
    """Delete old candles, equity snapshots, experiments, runs and audit logs."""
    from apps.backtesting.tasks import prune_old_backtest_runs, prune_old_experiments
    from apps.markets.tasks import prune_old_candles
    from apps.paper_trading.tasks import prune_old_equity_snapshots
    from .services import cleanup_old_audit_logs

    deleted = 0
    deleted += prune_old_candles() or 0
    deleted += prune_old_equity_snapshots() or 0
    # Experiments first so runs they pin become eligible in the same pass.
    deleted += prune_old_experiments() or 0
    deleted += prune_old_backtest_runs() or 0
    deleted += cleanup_old_audit_logs() or 0
    return deleted
