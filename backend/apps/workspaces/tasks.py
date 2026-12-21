"""Celery tasks for workspace operations."""

from celery import shared_task

from .services import process_due_alert_deliveries


@shared_task
def process_alert_deliveries() -> int:
    """Retry failed alert deliveries and send deferred quiet-hour deliveries."""
    return process_due_alert_deliveries()
