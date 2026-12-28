"""Celery tasks for the transactional email outbox."""

from celery import shared_task

from apps.workspaces.jobs import scheduled_job

from .services import process_due_queued_emails


@shared_task
@scheduled_job
def deliver_queued_emails_task() -> dict:
    return process_due_queued_emails()
