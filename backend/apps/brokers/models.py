"""Broker connections and live order records."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.markets.models import (
    PRICE_DECIMAL_PLACES,
    PRICE_MAX_DIGITS,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    Candle,
    Instrument,
)
from apps.workspaces.models import Workspace


class BrokerConnection(models.Model):
    """A workspace-scoped link to a broker account."""

    PROVIDER_SIMULATED = "simulated"
    PROVIDER_COINBASE = "coinbase"
    PROVIDER_ALPACA = "alpaca"
    PROVIDER_BINANCE = "binance"
    PROVIDER_INTERACTIVE_BROKERS = "interactive_brokers"
    PROVIDER_MT5_BRIDGE = "mt5_bridge"
    PROVIDER_CHOICES = [
        (PROVIDER_SIMULATED, "Simulated"),
        (PROVIDER_COINBASE, "Coinbase (paper)"),
        (PROVIDER_ALPACA, "Alpaca"),
        (PROVIDER_BINANCE, "Binance Spot"),
        (PROVIDER_INTERACTIVE_BROKERS, "Interactive Brokers"),
        (PROVIDER_MT5_BRIDGE, "MT5 bridge"),
    ]

    LIVE_APPROVAL_NOT_REQUIRED = "not_required"
    LIVE_APPROVAL_PENDING = "pending"
    LIVE_APPROVAL_APPROVED = "approved"
    LIVE_APPROVAL_REJECTED = "rejected"
    LIVE_APPROVAL_CHOICES = [
        (LIVE_APPROVAL_NOT_REQUIRED, "Not required"),
        (LIVE_APPROVAL_PENDING, "Pending"),
        (LIVE_APPROVAL_APPROVED, "Approved"),
        (LIVE_APPROVAL_REJECTED, "Rejected"),
    ]

    MODE_PAPER = "paper"
    MODE_LIVE = "live"
    MODE_CHOICES = [(MODE_PAPER, "Paper"), (MODE_LIVE, "Live")]

    STATUS_UNVERIFIED = "unverified"
    STATUS_CONNECTED = "connected"
    STATUS_ERROR = "error"
    STATUS_CHOICES = [
        (STATUS_UNVERIFIED, "Unverified"),
        (STATUS_CONNECTED, "Connected"),
        (STATUS_ERROR, "Error"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="broker_connections"
    )
    name = models.CharField(max_length=120)
    provider = models.CharField(max_length=20, choices=PROVIDER_CHOICES)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default=MODE_PAPER)
    base_url = models.URLField(blank=True)
    encrypted_credentials = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_UNVERIFIED
    )
    last_error = models.TextField(blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    failover_connection = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="failover_dependents",
        help_text="Connection to use if this one is unavailable.",
    )
    symbol_map = models.JSONField(
        default=dict,
        blank=True,
        help_text="Map workspace symbols to broker symbols, for example BTCUSDT to BTC.",
    )
    live_approval_status = models.CharField(
        max_length=20,
        choices=LIVE_APPROVAL_CHOICES,
        default=LIVE_APPROVAL_NOT_REQUIRED,
    )
    live_approval_requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requested_broker_live_approvals",
    )
    live_approval_requested_at = models.DateTimeField(null=True, blank=True)
    live_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_broker_live_approvals",
    )
    live_approved_at = models.DateTimeField(null=True, blank=True)
    live_rejection_reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_broker_connections",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                condition=models.Q(is_active=True),
                name="broker_connection_active_name_unique",
            ),
            models.CheckConstraint(
                condition=~models.Q(name=""), name="broker_connection_name_not_empty"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.provider}, {self.mode})"


class BrokerOrder(models.Model):
    """An order sent to, or filled by, a broker connection."""

    SIDE_BUY = "buy"
    SIDE_SELL = "sell"
    SIDE_CHOICES = [(SIDE_BUY, "Buy"), (SIDE_SELL, "Sell")]

    TYPE_MARKET = "market"
    TYPE_LIMIT = "limit"
    TYPE_CHOICES = [(TYPE_MARKET, "Market"), (TYPE_LIMIT, "Limit")]

    STATUS_PENDING = "pending"
    STATUS_SUBMITTED = "submitted"
    STATUS_FILLED = "filled"
    STATUS_CANCELED = "canceled"
    STATUS_REJECTED = "rejected"
    STATUS_DRY_RUN = "dry_run"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_FILLED, "Filled"),
        (STATUS_CANCELED, "Canceled"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_DRY_RUN, "Dry run"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(
        BrokerConnection, on_delete=models.CASCADE, related_name="orders"
    )
    instrument = models.ForeignKey(
        Instrument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="broker_orders",
    )
    symbol = models.CharField(max_length=40)
    broker_symbol = models.CharField(max_length=60, blank=True)
    side = models.CharField(max_length=8, choices=SIDE_CHOICES)
    order_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS, decimal_places=QUANTITY_DECIMAL_PLACES
    )
    limit_price = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    broker_order_id = models.CharField(max_length=120, blank=True)
    client_order_id = models.CharField(max_length=120, blank=True)
    filled_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        default=0,
    )
    filled_price = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    error = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_broker_orders",
    )
    strategy_link = models.ForeignKey(
        "BrokerStrategyLink",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
        help_text="Strategy link that originated this order, if any.",
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    filled_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "client_order_id"],
                condition=~Q(client_order_id=""),
                name="broker_order_unique_client_order_id",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.side} {self.quantity} {self.symbol} ({self.status})"


class BrokerStrategyLink(models.Model):
    """Runs a strategy version on new candles and sends orders to a broker."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(
        BrokerConnection, on_delete=models.CASCADE, related_name="strategy_links"
    )
    strategy_version = models.ForeignKey(
        "strategies.StrategyVersion",
        on_delete=models.CASCADE,
        related_name="broker_strategy_links",
    )
    instrument = models.ForeignKey(
        Instrument,
        on_delete=models.PROTECT,
        related_name="broker_strategy_links",
    )
    timeframe = models.CharField(max_length=4, choices=Candle.Timeframe.choices)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS, decimal_places=QUANTITY_DECIMAL_PLACES
    )
    parameters = models.JSONField(default=dict, blank=True)
    max_order_value = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Largest notional value allowed for one order from this link. Empty means no limit.",
    )
    max_position_value = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Largest market value allowed for the instrument position from this link. Empty means no limit.",
    )
    is_active = models.BooleanField(default=True)
    last_signal = models.SmallIntegerField(null=True, blank=True)
    last_candle_at = models.DateTimeField(null=True, blank=True)
    processing_candle_at = models.DateTimeField(null=True, blank=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_broker_strategy_links",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["connection", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "strategy_version", "instrument", "timeframe"],
                name="broker_strategy_link_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="broker_strategy_link_positive_quantity",
            ),
            models.CheckConstraint(
                condition=models.Q(last_signal__isnull=True)
                | models.Q(last_signal__in=[-1, 0, 1]),
                name="broker_strategy_link_valid_signal",
            ),
            models.CheckConstraint(
                condition=models.Q(max_order_value__isnull=True) | models.Q(max_order_value__gt=0),
                name="broker_strategy_link_positive_max_order_value",
            ),
            models.CheckConstraint(
                condition=models.Q(max_position_value__isnull=True) | models.Q(max_position_value__gt=0),
                name="broker_strategy_link_positive_max_position_value",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.strategy_version_id} on {self.connection_id} ({self.timeframe})"


class BrokerReconciliationReport(models.Model):
    """Compares local broker orders and positions with the broker account."""

    STATUS_OK = "ok"
    STATUS_MISMATCH = "mismatch"
    STATUS_ERROR = "error"
    STATUS_CHOICES = [
        (STATUS_OK, "OK"),
        (STATUS_MISMATCH, "Mismatch"),
        (STATUS_ERROR, "Error"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(
        BrokerConnection, on_delete=models.CASCADE, related_name="reconciliations"
    )
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_OK)
    mismatch_count = models.PositiveIntegerField(default=0)
    summary = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_broker_reconciliations",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Reconciliation {self.connection_id} ({self.status})"


class BrokerIncident(models.Model):
    """An operational problem on a broker connection that needs follow-up."""

    KIND_CONNECTION_ERROR = "connection_error"
    KIND_ORDER_REJECTED = "order_rejected"
    KIND_RECONCILIATION_MISMATCH = "reconciliation_mismatch"
    KIND_CHOICES = [
        (KIND_CONNECTION_ERROR, "Connection error"),
        (KIND_ORDER_REJECTED, "Order rejected"),
        (KIND_RECONCILIATION_MISMATCH, "Reconciliation mismatch"),
    ]

    SEVERITY_WARNING = "warning"
    SEVERITY_CRITICAL = "critical"
    SEVERITY_CHOICES = [
        (SEVERITY_WARNING, "Warning"),
        (SEVERITY_CRITICAL, "Critical"),
    ]

    STATUS_OPEN = "open"
    STATUS_ACKNOWLEDGED = "acknowledged"
    STATUS_RESOLVED = "resolved"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_ACKNOWLEDGED, "Acknowledged"),
        (STATUS_RESOLVED, "Resolved"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(
        BrokerConnection, on_delete=models.CASCADE, related_name="incidents"
    )
    kind = models.CharField(max_length=30, choices=KIND_CHOICES)
    severity = models.CharField(
        max_length=10, choices=SEVERITY_CHOICES, default=SEVERITY_WARNING
    )
    status = models.CharField(
        max_length=14, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True
    )
    summary = models.CharField(max_length=250)
    detail = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True, db_index=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acknowledged_broker_incidents",
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_broker_incidents",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-opened_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "kind"],
                condition=models.Q(status__in=["open", "acknowledged"]),
                name="broker_incident_unique_active_kind",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.connection_id} {self.kind} ({self.status})"
