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
from django.db import models, transaction
from django.db.models import Q
from django.utils.text import slugify

from .audit_chain import compute_audit_entry_hash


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
    live_trading_paused = models.BooleanField(default=False)
    live_trading_paused_at = models.DateTimeField(null=True, blank=True)
    live_trading_paused_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paused_live_trading_workspaces",
    )
    live_trading_pause_reason = models.CharField(max_length=300, blank=True)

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


class WorkspaceInvitation(models.Model):
    """An email invitation to join a workspace with a role."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    email = models.EmailField(max_length=254, db_index=True)
    role = models.CharField(
        max_length=10, choices=Membership.Role.choices, default=Membership.Role.MEMBER
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_workspace_invitations",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField(db_index=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="accepted_workspace_invitations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=["owner", "admin", "member", "viewer"]),
                name="workspace_invitation_valid_role",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.email} -> {self.workspace_id} ({self.role})"


class AuditChainState(models.Model):
    """Head of the tamper-evident audit hash chain for one workspace.

    Kept outside the ``AuditLog`` table so truncating the newest audit rows is
    detectable, and on its own row so a stale ``Workspace.save()`` cannot roll
    the anchor back. ``sequence`` is the newest entry's sequence,
    ``entry_hash`` is that entry's hash and ``pruned_through`` is the highest
    sequence removed by retention pruning.
    """

    workspace = models.OneToOneField(
        Workspace,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="audit_chain_state",
    )
    sequence = models.BigIntegerField(default=0)
    entry_hash = models.CharField(max_length=64, blank=True, default="")
    pruned_through = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Audit chain for {self.workspace_id} at {self.sequence}"


class AuditLog(models.Model):
    """An append-only record of an important workspace event.

    Do not update or delete rows for normal operation. Rows change only when the
    workspace is deleted. New rows are chained: ``sequence``, ``previous_hash``
    and ``entry_hash`` place the entry in its workspace's hash chain (ADR
    0072) and are assigned by ``save()``.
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
    sequence = models.BigIntegerField(default=0)
    previous_hash = models.CharField(max_length=64, blank=True, default="")
    entry_hash = models.CharField(max_length=64, blank=True, default="")

    def save(self, *args, **kwargs):
        if self.pk is not None and AuditLog.objects.filter(pk=self.pk).exists():
            raise ValueError("Audit log entries are immutable.")
        self._append_with_chain(*args, **kwargs)

    def _append_with_chain(self, *args, **kwargs):
        # The workspace row lock serializes appends (and retention pruning) per
        # workspace so sequence numbers stay unique and links stay linear.
        with transaction.atomic():
            Workspace.objects.select_for_update().filter(pk=self.workspace_id).first()
            state, _ = AuditChainState.objects.get_or_create(
                workspace_id=self.workspace_id
            )
            self.sequence = state.sequence + 1
            self.previous_hash = state.entry_hash or ""
            super().save(*args, **kwargs)
            self.entry_hash = compute_audit_entry_hash(
                workspace_id=self.workspace_id,
                sequence=self.sequence,
                created_at=self.created_at,
                actor_id=self.actor_id,
                action=self.action,
                target_type=self.target_type,
                target_id=self.target_id,
                metadata=self.metadata,
                previous_hash=self.previous_hash,
            )
            # The row is already inserted; a queryset update records the hash
            # without going through the immutable save() path.
            AuditLog.objects.filter(pk=self.pk).update(entry_hash=self.entry_hash)
            AuditChainState.objects.filter(pk=state.pk).update(
                sequence=self.sequence,
                entry_hash=self.entry_hash,
            )

    def delete(self, *args, **kwargs):
        raise ValueError("Audit log entries are immutable.")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(action=""),
                name="audit_log_action_not_empty",
            ),
            models.UniqueConstraint(
                fields=["workspace", "sequence"],
                name="audit_log_workspace_sequence_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.action} in {self.workspace}"


class Alert(models.Model):
    """A workspace operations alert, for example a link failure or risk block."""

    class Kind(models.TextChoices):
        RISK_LIMIT = "risk_limit", "Risk limit"
        LINK_FAILURE = "link_failure", "Strategy link failure"
        WORKER_LAG = "worker_lag", "Worker lag"
        DATA_QUALITY = "data_quality", "Data quality"
        SAFETY_PAUSE = "safety_pause", "Safety pause"
        EXECUTION_ANOMALY = "execution_anomaly", "Execution anomaly"
        SERVICE_HEALTH = "service_health", "Service health"
        BACKTEST_DRIFT = "backtest_drift", "Backtest drift"
        BROKER_HEALTH = "broker_health", "Broker health"
        BROKER_RECONCILIATION = "broker_reconciliation", "Broker reconciliation"
        BROKER_ORDER_REJECTED = "broker_order_rejected", "Broker order rejected"
        BROKER_KILL_SWITCH = "broker_kill_switch", "Broker kill switch"
        TEST = "test", "Test alert"

    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        CRITICAL = "critical", "Critical"

    SEVERITY_BY_KIND = {
        "test": Severity.INFO,
        "link_failure": Severity.WARNING,
        "worker_lag": Severity.WARNING,
        "risk_limit": Severity.WARNING,
        "data_quality": Severity.WARNING,
        "safety_pause": Severity.CRITICAL,
        "execution_anomaly": Severity.CRITICAL,
        "service_health": Severity.CRITICAL,
        "backtest_drift": Severity.WARNING,
        "broker_health": Severity.CRITICAL,
        "broker_reconciliation": Severity.WARNING,
        "broker_order_rejected": Severity.WARNING,
        "broker_kill_switch": Severity.CRITICAL,
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="alerts",
    )
    kind = models.CharField(max_length=24, choices=Kind.choices)
    summary = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    source_type = models.CharField(max_length=60, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    request_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    is_resolved = models.BooleanField(default=False, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acknowledged_alerts",
    )
    snoozed_until = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_alerts",
    )
    escalated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    kind__in=[
                        "risk_limit",
                        "link_failure",
                        "worker_lag",
                        "data_quality",
                        "safety_pause",
                        "execution_anomaly",
                        "service_health",
                        "backtest_drift",
                        "broker_health",
                        "broker_reconciliation",
                        "broker_order_rejected",
                        "broker_kill_switch",
                        "test",
                    ]
                ),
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

    @property
    def severity(self) -> str:
        return self.SEVERITY_BY_KIND.get(self.kind, self.Severity.WARNING)

    def __str__(self) -> str:
        return f"{self.kind}: {self.summary}"


class ShareLink(models.Model):
    """A read-only, time-limited public link to a backtest or report section."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="share_links"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_share_links",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    backtest_run_id = models.UUIDField(null=True, blank=True)
    section = models.CharField(max_length=20, blank=True, default="")
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class Comment(models.Model):
    """A short workspace note attached to a strategy version or backtest run."""

    class TargetType(models.TextChoices):
        STRATEGY_VERSION = "strategy_version", "Strategy version"
        BACKTEST_RUN = "backtest_run", "Backtest run"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="comments"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="comments",
    )
    target_type = models.CharField(max_length=24, choices=TargetType.choices)
    target_id = models.UUIDField(db_index=True)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["workspace", "target_type", "target_id"],
                name="comment_target_idx",
            )
        ]


class AlertRead(models.Model):
    """Per-user read state for a workspace alert."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    alert = models.ForeignKey(
        Alert, on_delete=models.CASCADE, related_name="reads"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="alert_reads",
    )
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-read_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["alert", "user"], name="alert_read_unique_alert_user"
            )
        ]


class AlertDelivery(models.Model):
    """One outbound delivery attempt for an alert event.

    A unique row per alert, channel, event and recipient deduplicates repeated
    alert updates and repeated resolve calls.
    """

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        WEBHOOK = "webhook", "Webhook"
        PUSH = "push", "Push"

    class Event(models.TextChoices):
        OPENED = "opened", "Opened"
        RESOLVED = "resolved", "Resolved"
        ESCALATED = "escalated", "Escalated"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        RETRYING = "retrying", "Retrying"
        DEFERRED = "deferred", "Deferred"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    alert = models.ForeignKey(
        Alert,
        on_delete=models.CASCADE,
        related_name="deliveries",
    )
    channel = models.CharField(max_length=10, choices=Channel.choices)
    event = models.CharField(max_length=10, choices=Event.choices)
    recipient = models.CharField(max_length=500)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    error = models.CharField(max_length=500, blank=True)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["alert", "channel", "event", "recipient"],
                name="alert_delivery_unique_event_recipient",
            ),
            models.CheckConstraint(
                condition=Q(channel__in=["email", "webhook", "push"]),
                name="alert_delivery_valid_channel",
            ),
            models.CheckConstraint(
                condition=Q(event__in=["opened", "resolved", "escalated"]),
                name="alert_delivery_valid_event",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=["pending", "sent", "retrying", "deferred", "failed"]
                ),
                name="alert_delivery_valid_status",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.channel} {self.event} -> {self.recipient}"


class WorkspaceNotificationSettings(models.Model):
    """Workspace-level alert delivery settings."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        Workspace,
        on_delete=models.CASCADE,
        related_name="notification_settings",
    )
    email_enabled = models.BooleanField(default=True)
    webhook_url = models.CharField(max_length=500, blank=True)
    push_device_tokens = models.JSONField(default=list, blank=True)
    push_min_severity = models.CharField(
        max_length=10, choices=Alert.Severity.choices, default=Alert.Severity.WARNING
    )
    telegram_chat_id = models.CharField(max_length=120, blank=True)
    quiet_hours_start = models.TimeField(null=True, blank=True)
    quiet_hours_end = models.TimeField(null=True, blank=True)
    email_min_severity = models.CharField(
        max_length=10, choices=Alert.Severity.choices, default=Alert.Severity.INFO
    )
    webhook_min_severity = models.CharField(
        max_length=10, choices=Alert.Severity.choices, default=Alert.Severity.INFO
    )
    escalation_minutes = models.PositiveSmallIntegerField(default=15)
    webhook_format = models.CharField(
        max_length=10,
        choices=[
            ("auto", "Auto"),
            ("generic", "Generic"),
            ("slack", "Slack"),
            ("discord", "Discord"),
            ("teams", "Microsoft Teams"),
            ("telegram", "Telegram"),
        ],
        default="auto",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_workspace_notification_settings",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        url = (self.webhook_url or "").strip()
        self.webhook_url = url
        if url and not (url.startswith("http://") or url.startswith("https://")):
            raise ValidationError(
                {"webhook_url": "Webhook URL must start with http:// or https://."}
            )
        if (self.quiet_hours_start is None) != (self.quiet_hours_end is None):
            raise ValidationError(
                {"quiet_hours": "Set both quiet hour times or clear both."}
            )
        if (
            self.quiet_hours_start is not None
            and self.quiet_hours_start == self.quiet_hours_end
        ):
            raise ValidationError(
                {"quiet_hours": "Quiet hours start and end must be different."}
            )

    def __str__(self) -> str:
        return f"Notification settings for {self.workspace_id}"


PORTFOLIO_LIMIT_FIELDS = (
    "max_gross_exposure",
    "max_net_exposure",
    "max_instrument_exposure",
    "max_account_exposure",
    "max_link_exposure",
    "max_daily_loss",
)


class WorkspacePortfolioLimits(models.Model):
    """Workspace-wide portfolio risk and allocation limits."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        Workspace,
        on_delete=models.CASCADE,
        related_name="portfolio_limits",
    )
    max_gross_exposure = models.DecimalField(
        max_digits=28, decimal_places=10, null=True, blank=True
    )
    max_net_exposure = models.DecimalField(
        max_digits=28, decimal_places=10, null=True, blank=True
    )
    max_instrument_exposure = models.DecimalField(
        max_digits=28, decimal_places=10, null=True, blank=True
    )
    max_account_exposure = models.DecimalField(
        max_digits=28, decimal_places=10, null=True, blank=True
    )
    max_link_exposure = models.DecimalField(
        max_digits=28, decimal_places=10, null=True, blank=True
    )
    max_daily_loss = models.DecimalField(
        max_digits=28, decimal_places=10, null=True, blank=True
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_workspace_portfolio_limits",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(**{f"{field}__isnull": True})
                | Q(**{f"{field}__gt": 0}),
                name=f"portfolio_limits_positive_{field}",
            )
            for field in PORTFOLIO_LIMIT_FIELDS
        ]

    def __str__(self) -> str:
        return f"Portfolio limits for {self.workspace_id}"


class WorkspaceUsage(models.Model):
    """Usage counters and optional quotas for one workspace."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        Workspace,
        on_delete=models.CASCADE,
        related_name="usage",
    )
    backtests_used = models.PositiveIntegerField(default=0)
    paper_orders_used = models.PositiveIntegerField(default=0)
    api_requests_used = models.PositiveIntegerField(default=0)
    backtests_limit = models.PositiveIntegerField(null=True, blank=True)
    paper_orders_limit = models.PositiveIntegerField(null=True, blank=True)
    api_requests_limit = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Usage for {self.workspace_id}"


class WorkspaceSSOSettings(models.Model):
    """Workspace-level single sign-on configuration."""

    class Provider(models.TextChoices):
        NONE = "none", "None"
        GOOGLE = "google", "Google"
        MICROSOFT = "microsoft", "Microsoft"
        OKTA = "okta", "Okta"
        OIDC = "oidc", "Generic OpenID Connect"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        Workspace,
        on_delete=models.CASCADE,
        related_name="sso_settings",
    )
    provider = models.CharField(
        max_length=20, choices=Provider.choices, default=Provider.NONE
    )
    domain = models.CharField(max_length=255, blank=True)
    client_id = models.CharField(max_length=255, blank=True)
    tenant_id = models.CharField(max_length=120, blank=True)
    issuer = models.CharField(max_length=500, blank=True)
    client_secret = models.CharField(max_length=512, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_workspace_sso_settings",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"SSO settings for {self.workspace_id}"


class ServiceHeartbeat(models.Model):
    """Last time a background service reported that it is alive."""

    class Service(models.TextChoices):
        CELERY_WORKER_BEAT = "celery_worker_beat", "Celery worker and Beat"
        REALTIME_STREAM = "realtime_stream", "Real-time stream"

    service = models.CharField(max_length=40, unique=True, choices=Service.choices)
    last_seen = models.DateTimeField(db_index=True)
    detail = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.service} at {self.last_seen}"


class ScheduledJobRun(models.Model):
    """One attempt of a periodic background job (lease ledger).

    Only one row per job name may be ``running`` at a time, enforced by a
    partial unique constraint. The lease expires after a timeout so a crashed
    worker cannot block the job forever: the maintenance sweep marks the
    attempt ``abandoned`` and the next tick retries with backoff. After
    ``SCHEDULED_JOB_MAX_ATTEMPTS`` consecutive failures the attempt is
    ``dead_letter`` and further ticks skip the job until an operator
    acknowledges it.
    """

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        ABANDONED = "abandoned", "Abandoned (lease expired)"
        DEAD_LETTER = "dead_letter", "Dead letter"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    attempt = models.PositiveSmallIntegerField(default=1)
    worker = models.CharField(max_length=200, blank=True, default="")
    started_at = models.DateTimeField()
    heartbeat_at = models.DateTimeField()
    lease_expires_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    next_retry_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acknowledged_scheduled_job_runs",
    )
    error = models.TextField(blank=True, default="")
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-started_at", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "running",
                        "succeeded",
                        "failed",
                        "abandoned",
                        "dead_letter",
                        "acknowledged",
                    ]
                ),
                name="scheduled_job_run_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(attempt__gte=1),
                name="scheduled_job_run_positive_attempt",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(status="running"),
                name="scheduled_job_run_one_running",
            ),
        ]
        indexes = [
            models.Index(
                fields=["name", "-started_at"],
                name="sched_job_name_started_idx",
            ),
            models.Index(
                fields=["status", "lease_expires_at"],
                name="sched_job_lease_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.status}, attempt {self.attempt})"


def default_api_token_scopes():
    return ["read"]


class ApiToken(models.Model):
    """A workspace-scoped bearer token for automation."""

    READ = "read"
    WRITE = "write"
    SCOPE_CHOICES = [(READ, "Read"), (WRITE, "Write")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="api_tokens"
    )
    name = models.CharField(max_length=120)
    prefix = models.CharField(max_length=12, db_index=True)
    token_hash = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_api_tokens",
    )
    scopes = models.JSONField(default=default_api_token_scopes)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    request_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    rate_limit_per_minute = models.PositiveIntegerField(null=True, blank=True)
    expiry_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(name=""), name="api_token_name_not_empty"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix})"


class WorkspaceBilling(models.Model):
    """Stripe customer and subscription state for one workspace."""

    class Plan(models.TextChoices):
        FREE = "free", "Free"
        PRO = "pro", "Pro"
        ENTERPRISE = "enterprise", "Enterprise"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        Workspace, on_delete=models.CASCADE, related_name="billing"
    )
    stripe_customer_id = models.CharField(max_length=120, blank=True, default="")
    stripe_subscription_id = models.CharField(max_length=120, blank=True, default="")
    plan = models.CharField(max_length=20, choices=Plan.choices, default=Plan.FREE)
    status = models.CharField(max_length=40, blank=True, default="")
    current_period_end = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Billing for {self.workspace_id}"


class FeatureFlag(models.Model):
    """A simple on/off (or percentage) feature flag."""

    name = models.CharField(max_length=120, unique=True)
    enabled = models.BooleanField(default=False)
    rollout_percentage = models.PositiveIntegerField(default=0)
    description = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return self.name
