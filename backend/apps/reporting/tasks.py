"""Celery tasks for scheduled reports."""

from celery import shared_task

from .services import send_due_reports


@shared_task
def send_scheduled_reports() -> int:
    return send_due_reports()
