"""Scheduled workspace reports."""

import uuid

from django.conf import settings
from django.db import models

from apps.workspaces.models import Workspace


class ScheduledReport(models.Model):
    """A recurring CSV report emailed to selected recipients."""

    class Frequency(models.TextChoices):
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="scheduled_reports"
    )
    name = models.CharField(max_length=120)
    frequency = models.CharField(
        max_length=10, choices=Frequency.choices, default=Frequency.DAILY
    )
    hour_utc = models.PositiveSmallIntegerField(default=8)
    weekday = models.PositiveSmallIntegerField(
        default=0, help_text="Monday is 0 and Sunday is 6."
    )
    recipients = models.JSONField(default=list, blank=True)
    sections = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    next_run_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_scheduled_reports",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["workspace", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                name="scheduled_report_unique_workspace_name",
            ),
            models.CheckConstraint(
                condition=~models.Q(name=""),
                name="scheduled_report_name_not_empty",
            ),
            models.CheckConstraint(
                condition=models.Q(hour_utc__gte=0) & models.Q(hour_utc__lte=23),
                name="scheduled_report_valid_hour",
            ),
            models.CheckConstraint(
                condition=models.Q(weekday__gte=0) & models.Q(weekday__lte=6),
                name="scheduled_report_valid_weekday",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} for {self.workspace_id}"
