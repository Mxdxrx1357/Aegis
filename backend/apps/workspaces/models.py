"""Workspace tenancy models.

Design notes
------------
- Every user-owned resource belongs to a workspace. ``workspace_id`` is the
  tenant boundary. Shared market data (instruments, candles) is the exception.
- ``Workspace`` has a UUID primary key and a unique slug for URLs.
- ``Membership`` links a user to a workspace with a role. The role values are
  enforced by a database check constraint.
- ``AuditLog`` is an append-only record of important events in a workspace.
- All timestamps are stored in UTC (``USE_TZ = True``).
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.text import slugify


class TimestampedModel(models.Model):
    """Abstract base for models that record when a row changed."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Workspace(TimestampedModel):
    """A tenant. Users reach user-owned resources through a workspace."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    slug = models.SlugField(
        max_length=63,
        unique=True,
        help_text="URL-safe identifier, for example my-trading-desk.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_workspaces",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["slug"], name="workspace_unique_slug"),
            models.CheckConstraint(
                condition=~Q(name=""),
                name="workspace_name_not_empty",
            ),
            models.CheckConstraint(
                condition=~Q(slug=""),
                name="workspace_slug_not_empty",
            ),
        ]

    def clean(self):
        super().clean()
        self.name = (self.name or "").strip()
        self.slug = (self.slug or "").strip().lower()
        if not self.slug and self.name:
            self.slug = slugify(self.name)
        if not self.name:
            raise ValidationError({"name": "Workspace name cannot be empty."})
        if not self.slug:
            raise ValidationError({"slug": "Workspace slug cannot be empty."})

    def __str__(self) -> str:
        return self.name


class Membership(TimestampedModel):
    """A user's role in a workspace."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", "Admin"
        MEMBER = "member", "Member"
        VIEWER = "viewer", "Viewer"

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)

    class Meta:
        ordering = ["workspace", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="membership_unique_workspace_user",
            ),
            models.CheckConstraint(
                condition=Q(role__in=["owner", "admin", "member", "viewer"]),
                name="membership_valid_role",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "role"], name="membership_user_role_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.user} @ {self.workspace} ({self.role})"


class AuditLog(models.Model):
    """An append-only record of an important workspace event.

    Do not update or delete rows for normal operation. Rows change only when the
    workspace is deleted.
    """

    id = models.BigAutoField(primary_key=True)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="audit_logs",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_entries",
        help_text="User who caused the event. Empty for system events.",
    )
    action = models.CharField(
        max_length=100,
        help_text="Stable event name, for example workspace.created.",
    )
    target_type = models.CharField(max_length=60, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(action=""),
                name="audit_log_action_not_empty",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.action} in {self.workspace}"


class Alert(models.Model):
    """A workspace operations alert, for example a link failure or risk block."""

    class Kind(models.TextChoices):
        RISK_LIMIT = "risk_limit", "Risk limit"
        LINK_FAILURE = "link_failure", "Strategy link failure"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="alerts",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    summary = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    source_type = models.CharField(max_length=60, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    is_resolved = models.BooleanField(default=False, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["risk_limit", "link_failure"]),
                name="alert_valid_kind",
            ),
            models.UniqueConstraint(
                fields=["workspace", "kind", "source_type", "source_id"],
                condition=Q(is_resolved=False),
                name="alert_unique_open_source",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "is_resolved", "-created_at"],
                name="alert_workspace_open_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind}: {self.summary}"
