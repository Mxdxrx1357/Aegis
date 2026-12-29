"""Unified append-only event journal for Project Aegis.

The journal is the platform's ordered record of what happened: market data
that arrived, strategy signals, risk decisions, order lifecycle events, fills
and cash ledger entries. Each row carries a unique public event id, a type
and schema version, source and receive timestamps, an optional correlation id
that links a strategy decision to the orders, fills and ledger entries it
caused, and a processing status.

Rows are ordered by the auto-incrementing ``id`` (insertion order). The
``event_id`` is the stable public identifier; when a writer supplies an
``event_key`` the id is derived from it deterministically, so retries and
duplicate deliveries resolve to the same row. Rows are append-only: ``save()``
refuses updates and ``delete()`` raises. See ADR 0075.
"""

import uuid

from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import Q


class JournalEvent(models.Model):
    """One append-only system event in the unified journal."""

    class ProcessingStatus(models.TextChoices):
        RECORDED = "recorded", "Recorded"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"

    class SchemaVersion(models.IntegerChoices):
        V1 = 1, "1"

    id = models.BigAutoField(primary_key=True)
    event_id = models.UUIDField(
        unique=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Stable public event id; deterministic when an event key is supplied.",
    )
    event_type = models.CharField(
        max_length=80,
        db_index=True,
        help_text="Dotted event name, for example order.filled or strategy.signal.",
    )
    schema_version = models.PositiveSmallIntegerField(default=1)
    source = models.CharField(
        max_length=60,
        db_index=True,
        help_text="Subsystem that produced the event, for example paper_trading.",
    )
    event_key = models.CharField(
        max_length=200,
        blank=True,
        default="",
        help_text="Writer supplied idempotency key; empty for events that are always unique.",
    )
    occurred_at = models.DateTimeField(
        db_index=True,
        help_text="When the event happened at its source.",
    )
    received_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        help_text="When the journal received the event.",
    )
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="journal_events",
        help_text="Workspace scope for workspace-owned events; empty for global market data.",
    )
    correlation_id = models.UUIDField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Links a decision to the orders, fills and ledger entries it caused.",
    )
    aggregate_type = models.CharField(max_length=40, blank=True, default="")
    aggregate_id = models.CharField(max_length=64, blank=True, default="")
    payload = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    processing_status = models.CharField(
        max_length=12,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.RECORDED,
        db_index=True,
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(event_type=""),
                name="journal_event_type_not_empty",
            ),
            models.CheckConstraint(
                condition=~Q(source=""),
                name="journal_event_source_not_empty",
            ),
            models.CheckConstraint(
                condition=Q(schema_version__gte=1),
                name="journal_event_positive_schema_version",
            ),
            models.UniqueConstraint(
                fields=["source", "event_type", "event_key"],
                condition=~Q(event_key=""),
                name="journal_event_source_type_key_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["aggregate_type", "aggregate_id"],
                name="journal_aggregate_idx",
            ),
            models.Index(
                fields=["workspace", "occurred_at"],
                name="journal_workspace_time_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Journal events are append-only.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Journal events are append-only.")

    def __str__(self) -> str:
        return f"{self.event_id} {self.event_type} @ {self.occurred_at}"
