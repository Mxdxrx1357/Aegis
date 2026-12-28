"""Strategy metadata and immutable version definitions.

Design notes
------------
- Strategies belong to a workspace. A version belongs to one strategy, so it
  is workspace-scoped through its strategy.
- ``StrategyVersion`` rows are immutable. The model refuses updates to a saved
  row and the queryset refuses ``update()``.
- A version stores source code and parameters as data. Code never runs in the
  Django process (ADR 0007).
- All timestamps are stored in UTC (``USE_TZ = True``).
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.workspaces.models import Workspace


class Strategy(models.Model):
    """A workspace's trading idea. Its code lives in version rows."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="strategies",
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_strategies",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["workspace", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                name="strategy_unique_workspace_name",
            ),
            models.CheckConstraint(
                condition=~Q(name=""),
                name="strategy_name_not_empty",
            ),
        ]

    def clean(self):
        super().clean()
        self.name = (self.name or "").strip()
        if not self.name:
            raise ValidationError({"name": "Strategy name cannot be empty."})

    def __str__(self) -> str:
        return self.name


class ImmutableVersionQuerySet(models.QuerySet):
    """Version rows cannot be changed after they are created."""

    def update(self, **kwargs):
        raise ValidationError("Strategy versions are immutable and cannot be changed.")


class StrategyVersion(models.Model):
    """One immutable snapshot of a strategy's code and parameters."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    strategy = models.ForeignKey(
        Strategy,
        on_delete=models.CASCADE,
        related_name="versions",
    )
    version = models.PositiveIntegerField(
        help_text="Version number within the strategy, starting at 1.",
    )
    code = models.TextField(
        help_text="Strategy source code as text. It never runs in the Django process.",
    )
    parameters = models.JSONField(
        default=dict,
        blank=True,
        help_text="Default parameter values as a JSON object.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_strategy_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = ImmutableVersionQuerySet.as_manager()

    class Meta:
        ordering = ["strategy", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["strategy", "version"],
                name="strategy_version_unique_number",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="strategy_version_positive_number",
            ),
            models.CheckConstraint(
                condition=~Q(code=""),
                name="strategy_version_code_not_empty",
            ),
        ]

    def clean(self):
        super().clean()
        if not (self.code or "").strip():
            raise ValidationError({"code": "Strategy code cannot be empty."})
        if self.version is not None and self.version < 1:
            raise ValidationError({"version": "Version number must be at least 1."})
        if not isinstance(self.parameters, dict):
            raise ValidationError({"parameters": "Parameters must be a JSON object."})

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Strategy versions are immutable and cannot be changed.")
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.strategy.name} v{self.version}"


class SandboxSlot(models.Model):
    """One active strategy sandbox run, used for the workspace limit."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="sandbox_slots",
    )
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Sandbox slot for {self.workspace_id} until {self.expires_at}"


class SandboxRunRecord(models.Model):
    """One sandbox runner request, used for quotas, auditing and run history."""

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        DENIED = "denied", "Denied"

    class Trigger(models.TextChoices):
        API = "api", "API"
        PAPER = "paper", "Paper trading"
        BROKER = "broker", "Broker link"
        BACKTEST = "backtest", "Backtest"
        SCHEDULE = "schedule", "Schedule"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="sandbox_runs",
    )
    strategy_version = models.ForeignKey(
        StrategyVersion,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sandbox_runs",
        help_text="The version that ran, when the caller named one.",
    )
    trigger = models.CharField(
        max_length=16,
        choices=Trigger.choices,
        blank=True,
        help_text="What started the run. Empty when the caller did not say.",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.RUNNING, db_index=True
    )
    error = models.CharField(max_length=500, blank=True)
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-started_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["running", "succeeded", "failed", "denied"]),
                name="sandbox_run_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(
                    trigger__in=["", "api", "paper", "broker", "backtest", "schedule"]
                ),
                name="sandbox_run_valid_trigger",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "started_at"],
                name="sandbox_run_ws_started_idx",
            ),
            models.Index(
                fields=["strategy_version", "started_at"],
                name="sandbox_run_ver_started_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"Sandbox run {self.workspace_id} ({self.status})"


class StrategyState(models.Model):
    """The latest state one strategy version saved from its runs.

    One row per version, created on the first accepted write. ``revision``
    increases on every accepted write and acts as an optimistic lock so two
    overlapping runs cannot overwrite each other's newer state. Strategy code
    never touches this table; the run service reads and writes it around a
    run (ADR 0051).
    """

    strategy_version = models.OneToOneField(
        StrategyVersion,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="state",
    )
    data = models.JSONField(
        default=dict,
        blank=True,
        help_text="State object returned by the last accepted run.",
    )
    revision = models.PositiveIntegerField(
        default=0,
        help_text="Increments on every accepted state write.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(revision__gte=0),
                name="strategy_state_revision_non_negative",
            ),
        ]

    def clean(self):
        super().clean()
        if not isinstance(self.data, dict):
            raise ValidationError({"data": "State must be a JSON object."})

    def __str__(self) -> str:
        return f"State for {self.strategy_version_id} (revision {self.revision})"


class StrategyVersionApproval(models.Model):
    """Second-person approval before a strategy version can run live."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    strategy_version = models.OneToOneField(
        StrategyVersion,
        on_delete=models.CASCADE,
        related_name="live_approval",
        primary_key=True,
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    content_hash = models.CharField(max_length=64, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requested_strategy_version_approvals",
    )
    requested_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_strategy_version_approvals",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at", "-approved_at"]

    def __str__(self) -> str:
        return f"{self.strategy_version} {self.status}"
