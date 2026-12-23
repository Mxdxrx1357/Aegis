"""Broker connections and live order records."""

import uuid

from django.conf import settings
from django.db import models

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
    PROVIDER_ALPACA = "alpaca"
    PROVIDER_CHOICES = [
        (PROVIDER_SIMULATED, "Simulated"),
        (PROVIDER_ALPACA, "Alpaca"),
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
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_FILLED, "Filled"),
        (STATUS_CANCELED, "Canceled"),
        (STATUS_REJECTED, "Rejected"),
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
    submitted_at = models.DateTimeField(null=True, blank=True)
    filled_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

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
        ]

    def __str__(self) -> str:
        return f"{self.strategy_version_id} on {self.connection_id} ({self.timeframe})"
