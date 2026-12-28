"""Celery tasks for scheduled reports."""

from celery import shared_task

from apps.workspaces.jobs import scheduled_job

from .services import send_due_reports


@shared_task
@scheduled_job
def send_scheduled_reports() -> int:
    return send_due_reports()
