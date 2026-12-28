"""Celery tasks for the strategy runtime."""

from celery import shared_task

from apps.workspaces.jobs import scheduled_job

from .lifecycle import reap_stale_sandbox_runs as reap_stale_sandbox_runs_service


@shared_task
@scheduled_job
def reap_stale_sandbox_runs() -> dict:
    """Scheduled maintenance: close stale sandbox runs and clear expired slots."""
    return reap_stale_sandbox_runs_service()
