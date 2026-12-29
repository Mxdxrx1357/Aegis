"""Paper trading models: virtual accounts, simulated orders and fills.

Design notes
------------
- Every account belongs to a workspace. Orders belong to one account and one
  instrument (shared market data).
- Money and quantities use ``Decimal``. Account currency is metadata only in
  v0.1; all amounts on an account are in its base currency.
- Long and short positions are supported. A sell can reduce a long, open a
  short or grow a short. A buy can reduce a short, open a long or grow a long.
- Orders fill against the latest stored candle close for the instrument
  (ADR 0014). Market fills include account slippage and fees.
- ``PaperEquitySnapshot`` stores one equity row per account and UTC day for
  history charts.
"""

import uuid
from contextvars import ContextVar
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.markets.models import (
    PRICE_DECIMAL_PLACES,
    Candle,
    PRICE_MAX_DIGITS,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
)
from apps.workspaces.models import Workspace

RATE_MAX_DIGITS = 10
RATE_DECIMAL_PLACES = 8

# The only columns the OMS may change on an existing order through
# transition_order(). Everything else on a PaperOrder is immutable once the
# order row exists.
ORDER_TRANSITION_FIELDS = frozenset(
    {"status", "reject_reason", "filled_at", "updated_at"}
)

# Holds the order instance while transition_order() persists a status change.
# PaperOrder.save() accepts an update of an existing row only while this
# context points at that same instance.
_order_transition_context = ContextVar("paper_order_transition", default=None)


def begin_order_transition(order):
    """Mark ``order`` as the order the OMS is currently transitioning."""
    return _order_transition_context.set(order)


def end_order_transition(token) -> None:
    """Restore the OMS transition context saved in ``token``."""
    _order_transition_context.reset(token)


class PaperAccount(models.Model):
    """A virtual trading account with a cash balance."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="paper_accounts",
    )
    name = models.CharField(max_length=120)
    base_currency = models.CharField(max_length=12, default="USD")
    initial_cash = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES
    )
    cash = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES
    )
    peak_equity = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Flow-adjusted equity high-water mark used for drawdown monitoring.",
    )
    fee_rate = models.DecimalField(
        max_digits=RATE_MAX_DIGITS,
        decimal_places=RATE_DECIMAL_PLACES,
        default="0.001",
        help_text="Fraction of traded notional charged as a fee, for example 0.001 = 0.1%.",
    )
    slippage_bps = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default="0",
        help_text="Slippage in basis points on market fills, against the trade direction.",
    )
    spread_bps = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default="0",
        help_text="Extra spread cost in basis points on market fills.",
    )
    fill_delay_seconds = models.PositiveIntegerField(
        default=0,
        help_text="Delay before a market order fills. Zero fills at once.",
    )
    volume_limit_pct = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default="0",
        help_text="Maximum percentage of the latest candle volume per fill. Zero means no limit.",
    )
    max_order_value = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Largest notional value allowed for one order. Empty means no limit.",
    )
    max_position_value = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Largest market value allowed for one instrument position. Empty means no limit.",
    )
    daily_loss_limit = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Largest equity loss from UTC day start before new risk is blocked. Empty means no limit.",
    )
    max_drawdown_pct = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Largest peak-to-trough equity drawdown in percent before new risk is blocked. Empty means no limit.",
    )
    is_active = models.BooleanField(default=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    trading_paused = models.BooleanField(default=False)
    paused_at = models.DateTimeField(null=True, blank=True)
    paused_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paused_paper_accounts",
    )
    auto_paused = models.BooleanField(default=False)
    auto_pause_reason = models.CharField(max_length=200, blank=True)
    auto_paused_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_paper_accounts",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["workspace", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                name="paper_account_unique_workspace_name",
            ),
            models.CheckConstraint(
                condition=~Q(name=""),
                name="paper_account_name_not_empty",
            ),
            models.CheckConstraint(
                condition=Q(initial_cash__gt=0),
                name="paper_account_positive_initial_cash",
            ),
            models.CheckConstraint(
                condition=Q(cash__gte=0),
                name="paper_account_non_negative_cash",
            ),
            models.CheckConstraint(
                condition=Q(fee_rate__gte=0) & Q(fee_rate__lt=1),
                name="paper_account_valid_fee_rate",
            ),
            models.CheckConstraint(
                condition=Q(slippage_bps__gte=0) & Q(slippage_bps__lt=10000),
                name="paper_account_valid_slippage_bps",
            ),
            models.CheckConstraint(
                condition=Q(spread_bps__gte=0) & Q(spread_bps__lt=10000),
                name="paper_account_valid_spread_bps",
            ),
            models.CheckConstraint(
                condition=Q(volume_limit_pct__gte=0) & Q(volume_limit_pct__lte=100),
                name="paper_account_valid_volume_limit_pct",
            ),
            models.CheckConstraint(
                condition=Q(max_order_value__isnull=True) | Q(max_order_value__gt=0),
                name="paper_account_positive_max_order_value",
            ),
            models.CheckConstraint(
                condition=Q(max_position_value__isnull=True) | Q(max_position_value__gt=0),
                name="paper_account_positive_max_position_value",
            ),
            models.CheckConstraint(
                condition=Q(daily_loss_limit__isnull=True) | Q(daily_loss_limit__gt=0),
                name="paper_account_positive_daily_loss_limit",
            ),
            models.CheckConstraint(
                condition=Q(max_drawdown_pct__isnull=True)
                | (Q(max_drawdown_pct__gt=0) & Q(max_drawdown_pct__lte=100)),
                name="paper_account_valid_max_drawdown_pct",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        self.name = (self.name or "").strip()
        self.base_currency = (self.base_currency or "").strip().upper()
        if not self.name:
            errors["name"] = "Account name cannot be empty."
        if self.initial_cash is not None and self.initial_cash <= 0:
            errors["initial_cash"] = "Initial cash must be greater than zero."
        if self.cash is not None and self.cash < 0:
            errors["cash"] = "Cash cannot be negative."
        if self.fee_rate is not None and not (0 <= self.fee_rate < 1):
            errors["fee_rate"] = "Fee rate must be at least 0 and less than 1."
        if self.slippage_bps is not None and not (0 <= self.slippage_bps < 10000):
            errors["slippage_bps"] = "Slippage must be at least 0 and less than 10000 basis points."
        if self.spread_bps is not None and not (0 <= self.spread_bps < 10000):
            errors["spread_bps"] = "Spread must be at least 0 and less than 10000 basis points."
        if self.volume_limit_pct is not None and not (0 <= self.volume_limit_pct <= 100):
            errors["volume_limit_pct"] = "Volume limit must be between 0 and 100 percent."
        for field in ("max_order_value", "max_position_value", "daily_loss_limit"):
            value = getattr(self, field, None)
            if value is not None and value <= 0:
                errors[field] = "Limit must be greater than zero or empty."
        if self.max_drawdown_pct is not None and not (
            Decimal("0") < self.max_drawdown_pct <= Decimal("100")
        ):
            errors["max_drawdown_pct"] = (
                "Drawdown limit must be greater than zero and at most 100 percent, or empty."
            )
        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return self.name


class PaperOrder(models.Model):
    """A simulated buy or sell order for a paper account."""

    class Side(models.TextChoices):
        BUY = "buy", "Buy"
        SELL = "sell", "Sell"

    class OrderType(models.TextChoices):
        MARKET = "market", "Market"
        LIMIT = "limit", "Limit"
        STOP = "stop", "Stop"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PARTIALLY_FILLED = "partially_filled", "Partially filled"
        FILLED = "filled", "Filled"
        CANCELLED = "cancelled", "Cancelled"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PaperAccount,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    instrument = models.ForeignKey(
        "markets.Instrument",
        on_delete=models.PROTECT,
        related_name="paper_orders",
    )
    side = models.CharField(max_length=4, choices=Side.choices)
    order_type = models.CharField(max_length=6, choices=OrderType.choices, default=OrderType.MARKET)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS, decimal_places=QUANTITY_DECIMAL_PLACES
    )
    limit_price = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    stop_price = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    not_before = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Earliest time this pending order can fill.",
    )
    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Time after which any unfilled quantity is expired.",
    )
    client_order_id = models.CharField(
        max_length=120,
        blank=True,
        help_text="Caller supplied id for idempotent order placement.",
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    reject_reason = models.CharField(max_length=200, blank=True)
    source_link = models.ForeignKey(
        "PaperStrategyLink",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
        help_text="Strategy link that placed this automatic order, if any.",
    )
    source_candle_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Candle timestamp that triggered this automatic order.",
    )
    correlation_id = models.UUIDField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Links this order to the strategy decision, fills and ledger entries it came from.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_paper_orders",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    filled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="paper_order_positive_quantity",
            ),
            models.CheckConstraint(
                condition=Q(side__in=["buy", "sell"]),
                name="paper_order_valid_side",
            ),
            models.CheckConstraint(
                condition=Q(order_type__in=["market", "limit", "stop"]),
                name="paper_order_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "pending",
                        "partially_filled",
                        "filled",
                        "cancelled",
                        "rejected",
                        "expired",
                    ]
                ),
                name="paper_order_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    (Q(order_type__in=["market", "stop"]) & Q(limit_price__isnull=True))
                    | Q(order_type="limit", limit_price__isnull=False, limit_price__gt=0)
                ),
                name="paper_order_valid_limit_price",
            ),
            models.CheckConstraint(
                condition=(
                    Q(order_type="stop", stop_price__isnull=False, stop_price__gt=0)
                    | (~Q(order_type="stop") & Q(stop_price__isnull=True))
                ),
                name="paper_order_valid_stop_price",
            ),
            models.CheckConstraint(
                condition=~Q(status="filled") | Q(filled_at__isnull=False),
                name="paper_order_filled_at_required",
            ),
            models.UniqueConstraint(
                fields=["source_link", "source_candle_at"],
                condition=Q(source_link__isnull=False),
                name="paper_order_unique_link_candle",
            ),
            models.UniqueConstraint(
                fields=["account", "client_order_id"],
                condition=~Q(client_order_id=""),
                name="paper_order_unique_client_order_id",
            ),
        ]
        indexes = [
            models.Index(fields=["account", "-created_at"], name="paper_order_acct_created_idx"),
            models.Index(fields=["account", "status"], name="paper_order_acct_status_idx"),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.quantity is not None and self.quantity <= 0:
            errors["quantity"] = "Quantity must be greater than zero."
        if self.order_type == self.OrderType.LIMIT:
            if self.limit_price is None or self.limit_price <= 0:
                errors["limit_price"] = "Limit orders need a positive limit price."
        elif self.limit_price is not None:
            errors["limit_price"] = "Market and stop orders must not have a limit price."
        if self.order_type == self.OrderType.STOP:
            if self.stop_price is None or self.stop_price <= 0:
                errors["stop_price"] = "Stop orders need a positive stop price."
        elif self.stop_price is not None:
            errors["stop_price"] = "Only stop orders can have a stop price."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            if _order_transition_context.get() is not self:
                raise ValueError(
                    "Paper orders are owned by the OMS; change order state "
                    "through transition_order()."
                )
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                unexpected = set(update_fields) - ORDER_TRANSITION_FIELDS
                if unexpected:
                    raise ValueError(
                        "transition_order may only update "
                        f"{sorted(ORDER_TRANSITION_FIELDS)}, not "
                        f"{sorted(unexpected)}."
                    )
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.side} {self.quantity} {self.instrument_id} ({self.status})"


class PaperOrderEvent(models.Model):
    """An append-only lifecycle event for a simulated order."""

    class EventType(models.TextChoices):
        CREATED = "created", "Created"
        VALIDATED = "validated", "Validated"
        SUBMITTED = "submitted", "Submitted"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        PARTIALLY_FILLED = "partially_filled", "Partially filled"
        FILLED = "filled", "Filled"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        PaperOrder,
        on_delete=models.CASCADE,
        related_name="events",
    )
    sequence = models.PositiveIntegerField(help_text="1-based position in this order's lifecycle.")
    event_type = models.CharField(max_length=20, choices=EventType.choices)
    from_status = models.CharField(max_length=16, blank=True)
    to_status = models.CharField(max_length=16, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    fill_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    price = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    fee = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["order", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "sequence"],
                name="paper_order_event_unique_sequence",
            ),
            models.CheckConstraint(
                condition=Q(sequence__gt=0),
                name="paper_order_event_positive_sequence",
            ),
            models.CheckConstraint(
                condition=Q(
                    event_type__in=[
                        "created",
                        "validated",
                        "submitted",
                        "acknowledged",
                        "partially_filled",
                        "filled",
                        "rejected",
                        "cancelled",
                        "expired",
                    ]
                ),
                name="paper_order_event_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(fill_quantity__isnull=True) | Q(fill_quantity__gt=0),
                name="paper_order_event_positive_fill_quantity",
            ),
        ]
        indexes = [
            models.Index(
                fields=["order", "sequence"],
                name="paper_event_order_seq_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding is False:
            raise ValueError("Paper order events are append-only.")
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.order_id} #{self.sequence} {self.event_type}"


class PaperStrategyLink(models.Model):
    """Links one strategy version to a paper account for automatic trading.

    The link is workspace-scoped through its account. ``last_candle_at`` marks
    the newest candle that the link has already processed, so each candle is
    handled once.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PaperAccount,
        on_delete=models.CASCADE,
        related_name="strategy_links",
    )
    strategy_version = models.ForeignKey(
        "strategies.StrategyVersion",
        on_delete=models.CASCADE,
        related_name="paper_strategy_links",
    )
    instrument = models.ForeignKey(
        "markets.Instrument",
        on_delete=models.PROTECT,
        related_name="paper_strategy_links",
    )
    timeframe = models.CharField(max_length=4, choices=Candle.Timeframe.choices)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS, decimal_places=QUANTITY_DECIMAL_PLACES
    )
    parameters = models.JSONField(
        default=dict,
        blank=True,
        help_text="Caller parameter overrides for this link.",
    )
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
    ROUTE_PAPER = "paper"
    ROUTE_BROKER = "broker"
    ROUTE_CHOICES = [(ROUTE_PAPER, "Paper account"), (ROUTE_BROKER, "Broker connection")]
    route = models.CharField(max_length=10, choices=ROUTE_CHOICES, default=ROUTE_PAPER)
    broker_connection = models.ForeignKey(
        "brokers.BrokerConnection",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="routed_paper_links",
        help_text="Broker connection used when route is broker.",
    )
    is_active = models.BooleanField(default=True)
    auto_paused = models.BooleanField(default=False)
    auto_pause_reason = models.CharField(max_length=200, blank=True)
    auto_paused_at = models.DateTimeField(null=True, blank=True)
    last_drift_checked_at = models.DateTimeField(null=True, blank=True)
    last_drift_status = models.CharField(max_length=20, blank=True)
    last_drift_return_gap = models.DecimalField(
        max_digits=12, decimal_places=8, null=True, blank=True
    )
    last_drift_drawdown_gap = models.DecimalField(
        max_digits=12, decimal_places=8, null=True, blank=True
    )
    last_signal = models.SmallIntegerField(null=True, blank=True)
    last_candle_at = models.DateTimeField(null=True, blank=True)
    processing_candle_at = models.DateTimeField(null=True, blank=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    retry_count = models.PositiveSmallIntegerField(default=0)
    lag_count = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_paper_strategy_links",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["account", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "strategy_version", "instrument", "timeframe"],
                name="paper_strategy_link_unique",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="paper_strategy_link_positive_quantity",
            ),
            models.CheckConstraint(
                condition=Q(last_signal__isnull=True) | Q(last_signal__in=[-1, 0, 1]),
                name="paper_strategy_link_valid_signal",
            ),
            models.CheckConstraint(
                condition=Q(retry_count__gte=0),
                name="paper_strategy_link_non_negative_retry_count",
            ),
            models.CheckConstraint(
                condition=Q(max_order_value__isnull=True) | Q(max_order_value__gt=0),
                name="paper_strategy_link_positive_max_order_value",
            ),
            models.CheckConstraint(
                condition=Q(max_position_value__isnull=True) | Q(max_position_value__gt=0),
                name="paper_strategy_link_positive_max_position_value",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if (
            self.account_id
            and self.strategy_version_id
            and self.account.workspace_id != self.strategy_version.strategy.workspace_id
        ):
            errors["strategy_version"] = "Strategy version must belong to this workspace."
        if self.timeframe and self.timeframe not in Candle.Timeframe.values:
            errors["timeframe"] = "Unknown timeframe."
        if self.quantity is not None and self.quantity <= 0:
            errors["quantity"] = "Quantity must be greater than zero."
        if self.parameters is not None and not isinstance(self.parameters, dict):
            errors["parameters"] = "Parameters must be a JSON object."
        for field in ("max_order_value", "max_position_value"):
            value = getattr(self, field, None)
            if value is not None and value <= 0:
                errors[field] = "Limit must be greater than zero or empty."
        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return f"{self.strategy_version} -> {self.account} ({self.instrument_id})"


class PaperTradingControl(models.Model):
    """Workspace-level kill switch for automatic paper trading links."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        Workspace,
        on_delete=models.CASCADE,
        related_name="paper_trading_control",
    )
    auto_trading_paused = models.BooleanField(default=False)
    paused_at = models.DateTimeField(null=True, blank=True)
    paused_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paused_paper_trading_controls",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Paper control for {self.workspace_id}"


class PaperEquitySnapshot(models.Model):
    """One daily equity record for a paper account, used for history charts."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PaperAccount,
        on_delete=models.CASCADE,
        related_name="equity_snapshots",
    )
    recorded_for = models.DateField(help_text="UTC calendar day of the snapshot.")
    cash = models.DecimalField(max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES)
    positions_value = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES
    )
    equity = models.DecimalField(max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["account", "recorded_for"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "recorded_for"],
                name="paper_equity_snapshot_unique_account_date",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.account_id} {self.recorded_for}"


class PaperFill(models.Model):
    """One simulated execution of a paper order."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        PaperOrder,
        on_delete=models.CASCADE,
        related_name="fills",
    )
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS, decimal_places=QUANTITY_DECIMAL_PLACES
    )
    price = models.DecimalField(max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES)
    fee = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        default="0",
    )
    filled_at = models.DateTimeField()

    class Meta:
        ordering = ["filled_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="paper_fill_positive_quantity",
            ),
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name="paper_fill_positive_price",
            ),
            models.CheckConstraint(
                condition=Q(fee__gte=0),
                name="paper_fill_non_negative_fee",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Paper fills are append-only.")
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.quantity} @ {self.price}"


class PaperLedgerEntry(models.Model):
    """An append-only cash ledger entry for a paper account."""

    class EntryType(models.TextChoices):
        INITIAL_DEPOSIT = "initial_deposit", "Initial deposit"
        TRADE = "trade", "Trade settlement"
        ADJUSTMENT = "adjustment", "Manual adjustment"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PaperAccount,
        on_delete=models.CASCADE,
        related_name="ledger_entries",
    )
    sequence = models.PositiveIntegerField(
        help_text="1-based position in this account's cash ledger."
    )
    entry_type = models.CharField(max_length=20, choices=EntryType.choices)
    amount = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        help_text="Signed cash change: positive credits cash, negative debits it.",
    )
    balance_after = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        help_text="Account cash after applying this entry.",
    )
    fee = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        default="0",
    )
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    price = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    order = models.ForeignKey(
        PaperOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )
    fill = models.OneToOneField(
        PaperFill,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entry",
    )
    reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paper_ledger_entries",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["account", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "sequence"],
                name="paper_ledger_unique_sequence",
            ),
            models.CheckConstraint(
                condition=Q(sequence__gt=0),
                name="paper_ledger_positive_sequence",
            ),
            models.CheckConstraint(
                condition=Q(entry_type__in=["initial_deposit", "trade", "adjustment"]),
                name="paper_ledger_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(fee__gte=0),
                name="paper_ledger_non_negative_fee",
            ),
            models.CheckConstraint(
                condition=Q(balance_after__gte=0),
                name="paper_ledger_non_negative_balance",
            ),
        ]
        indexes = [
            models.Index(
                fields=["account", "sequence"],
                name="paper_ledger_acct_seq_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding is False:
            raise ValueError("Paper ledger entries are append-only.")
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.account_id} #{self.sequence} {self.entry_type} {self.amount}"


class PaperRiskDecision(models.Model):
    """An append-only record of one paper-order risk-limit decision."""

    class Stage(models.TextChoices):
        PLACEMENT = "placement", "Order placement"
        FILL = "fill", "Order fill"

    class Outcome(models.TextChoices):
        ALLOWED = "allowed", "Allowed"
        BLOCKED = "blocked", "Blocked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PaperAccount,
        on_delete=models.CASCADE,
        related_name="risk_decisions",
    )
    source_link = models.ForeignKey(
        PaperStrategyLink,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="risk_decisions",
    )
    order = models.ForeignKey(
        PaperOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="risk_decisions",
    )
    instrument = models.ForeignKey(
        "markets.Instrument",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paper_risk_decisions",
    )
    stage = models.CharField(max_length=12, choices=Stage.choices)
    outcome = models.CharField(max_length=12, choices=Outcome.choices)
    side = models.CharField(max_length=8, blank=True)
    order_type = models.CharField(max_length=16, blank=True)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    price = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    reasons = models.JSONField(
        default=list,
        blank=True,
        help_text="Blocking reasons as scope, code and message objects.",
    )
    context = models.JSONField(
        default=dict,
        blank=True,
        encoder=DjangoJSONEncoder,
        help_text="Limits and measured values evaluated for this decision.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paper_risk_decisions",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(stage__in=["placement", "fill"]),
                name="paper_risk_decision_valid_stage",
            ),
            models.CheckConstraint(
                condition=Q(outcome__in=["allowed", "blocked"]),
                name="paper_risk_decision_valid_outcome",
            ),
        ]
        indexes = [
            models.Index(
                fields=["account", "-created_at"],
                name="paper_risk_acct_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding is False:
            raise ValueError("Paper risk decisions are append-only.")
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.account_id} {self.stage} {self.outcome}"


class PaperExecutionAnomaly(models.Model):
    """An append-only record of one detected paper execution anomaly."""

    class Code(models.TextChoices):
        FILL_IN_FUTURE = "fill_in_future", "Fill is in the future"
        FILL_BEFORE_ORDER = "fill_before_order", "Fill predates its order"
        FILL_AFTER_CLOSE = "fill_after_close", "Fill recorded after order close"
        OVERFILL = "overfill", "Filled quantity exceeds order quantity"
        LIMIT_PRICE_MISMATCH = "limit_price_mismatch", "Limit fill price mismatch"
        FEE_MISMATCH = "fee_mismatch", "Fill fee mismatch"
        INCOMPLETE_FILL = "incomplete_fill", "Filled order is not fully filled"
        NON_POSITIVE_AMOUNT = "non_positive_amount", "Non-positive fill amount"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PaperAccount,
        on_delete=models.CASCADE,
        related_name="execution_anomalies",
    )
    source_link = models.ForeignKey(
        PaperStrategyLink,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="execution_anomalies",
    )
    order = models.ForeignKey(
        PaperOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="execution_anomalies",
    )
    fill = models.ForeignKey(
        PaperFill,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="execution_anomalies",
    )
    instrument = models.ForeignKey(
        "markets.Instrument",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paper_execution_anomalies",
    )
    code = models.CharField(max_length=40, choices=Code.choices)
    detail = models.TextField(blank=True)
    context = models.JSONField(
        default=dict,
        blank=True,
        encoder=DjangoJSONEncoder,
        help_text="Measured values that triggered this anomaly.",
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    code__in=[
                        "fill_in_future",
                        "fill_before_order",
                        "fill_after_close",
                        "overfill",
                        "limit_price_mismatch",
                        "fee_mismatch",
                        "incomplete_fill",
                        "non_positive_amount",
                    ]
                ),
                name="paper_execution_anomaly_valid_code",
            ),
            models.UniqueConstraint(
                fields=["fill", "code"],
                condition=Q(fill__isnull=False),
                name="paper_exec_anomaly_unique_fill_code",
            ),
            models.UniqueConstraint(
                fields=["order", "code"],
                condition=Q(order__isnull=False, fill__isnull=True),
                name="paper_exec_anomaly_unique_order_code",
            ),
        ]
        indexes = [
            models.Index(
                fields=["account", "-created_at"],
                name="paper_exec_acct_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding is False:
            raise ValueError("Paper execution anomalies are append-only.")
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.account_id} {self.code}"
