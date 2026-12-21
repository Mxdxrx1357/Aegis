"""Market data models: what we trade and what its price did.

Design notes
------------
- ``Instrument`` is the provider-independent definition of a tradable asset.
  Market-specific rules (session times, tick sizes, settlement) live in
  explicit fields, never in hidden assumptions.
- ``Candle`` is shared, immutable historical market data. It is not scoped to a
  workspace: one stored candle serves every tenant.
- All prices and quantities use ``Decimal``. Never ``float``.
- All timestamps are stored in UTC (``USE_TZ = True``).
"""

import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

# 28 total digits, 10 after the decimal point. Enough for every supported
# market, including satoshi-level crypto prices (0.00000001).
PRICE_MAX_DIGITS = 28
PRICE_DECIMAL_PLACES = 10

# Quantities (volume, contract size) need a wider integer part.
QUANTITY_MAX_DIGITS = 36
QUANTITY_DECIMAL_PLACES = 12


class TimestampedModel(models.Model):
    """Abstract base for models that record when a row changed."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Instrument(TimestampedModel):
    """A tradable asset.

    Identity is ``(market, exchange, symbol)``. The same ticker on two
    exchanges is two instruments.
    """

    class Market(models.TextChoices):
        CRYPTO = "CRYPTO", "Cryptocurrency"
        EQUITY = "EQUITY", "Equities"
        FOREX = "FOREX", "Forex"
        ETF = "ETF", "Exchange Traded Fund"
        INDEX = "INDEX", "Index"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    symbol = models.CharField(
        max_length=40,
        help_text="Exchange ticker, for example BTCUSDT or AAPL.",
    )
    name = models.CharField(max_length=150)
    market = models.CharField(
        max_length=10,
        choices=Market.choices,
    )
    exchange = models.CharField(
        max_length=80,
        help_text="Venue or data source, for example BINANCE or NASDAQ.",
    )
    base_currency = models.CharField(
        max_length=12,
        blank=True,
        help_text="Base asset. Blank for indices.",
    )
    quote_currency = models.CharField(
        max_length=12,
        help_text="Currency the price is quoted in.",
    )

    # Market conventions that differ between venues.
    tick_size = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        default=Decimal("0.00000001"),
        validators=[MinValueValidator(Decimal("0.00000001"))],
        help_text="Smallest allowed price increment.",
    )
    lot_size = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        default=Decimal("0.000000000001"),
        validators=[MinValueValidator(Decimal("0.000000000001"))],
        help_text="Smallest allowed order quantity increment.",
    )
    contract_size = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        default=Decimal("1"),
        validators=[MinValueValidator(Decimal("0.000000000001"))],
        help_text="Units of the base asset in one tradable unit.",
    )
    timezone = models.CharField(
        max_length=64,
        default="UTC",
        help_text="IANA time zone of the exchange session, for example Europe/London.",
    )

    is_active = models.BooleanField(
        default=True,
        help_text="False when the instrument is delisted or no longer tracked.",
    )
    metadata = models.JSONField(
        default=dict,
        blank=True,
        help_text="Venue-specific attributes that do not deserve a column yet.",
    )

    class Meta:
        ordering = ["market", "symbol"]
        constraints = [
            models.UniqueConstraint(
                fields=["market", "exchange", "symbol"],
                name="instrument_unique_identity",
            ),
            models.CheckConstraint(
                condition=Q(tick_size__gt=0),
                name="instrument_positive_tick_size",
            ),
            models.CheckConstraint(
                condition=Q(lot_size__gt=0),
                name="instrument_positive_lot_size",
            ),
            models.CheckConstraint(
                condition=Q(contract_size__gt=0),
                name="instrument_positive_contract_size",
            ),
        ]
        indexes = [
            models.Index(fields=["market", "is_active"], name="instrument_market_active_idx"),
            models.Index(fields=["symbol"], name="instrument_symbol_idx"),
        ]

    def clean(self):
        super().clean()
        self.symbol = (self.symbol or "").strip().upper()
        self.exchange = (self.exchange or "").strip().upper()
        self.base_currency = (self.base_currency or "").strip().upper()
        self.quote_currency = (self.quote_currency or "").strip().upper()

    def __str__(self):
        return f"{self.exchange}:{self.symbol}"


class Candle(TimestampedModel):
    """One OHLCV bar for an instrument and timeframe.

    ``timestamp`` marks the start of the interval in UTC. The row is unique on
    ``(instrument, timeframe, timestamp)``.
    """

    class Timeframe(models.TextChoices):
        M1 = "1m", "1 minute"
        M5 = "5m", "5 minutes"
        M15 = "15m", "15 minutes"
        M30 = "30m", "30 minutes"
        H1 = "1h", "1 hour"
        H4 = "4h", "4 hours"
        D1 = "1d", "1 day"
        W1 = "1w", "1 week"
        MN1 = "1mo", "1 month"

    instrument = models.ForeignKey(
        Instrument,
        on_delete=models.PROTECT,
        related_name="candles",
    )
    timeframe = models.CharField(max_length=4, choices=Timeframe.choices)
    timestamp = models.DateTimeField(help_text="Start of the bar, in UTC.")

    open = models.DecimalField(max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES)
    high = models.DecimalField(max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES)
    low = models.DecimalField(max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES)
    close = models.DecimalField(max_digits=PRICE_MAX_DIGITS, decimal_places=PRICE_DECIMAL_PLACES)
    volume = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        ordering = ["timestamp"]
        constraints = [
            models.UniqueConstraint(
                fields=["instrument", "timeframe", "timestamp"],
                name="candle_unique_instrument_timeframe_timestamp",
            ),
            models.CheckConstraint(
                condition=(
                    Q(open__gt=0)
                    & Q(high__gt=0)
                    & Q(low__gt=0)
                    & Q(close__gt=0)
                    & Q(low__lte=F("open"))
                    & Q(low__lte=F("close"))
                    & Q(low__lte=F("high"))
                    & Q(high__gte=F("open"))
                    & Q(high__gte=F("close"))
                ),
                name="candle_valid_ohlc",
            ),
            models.CheckConstraint(
                condition=Q(volume__gte=0),
                name="candle_non_negative_volume",
            ),
        ]
        indexes = [
            models.Index(fields=["timeframe", "timestamp"], name="candle_timeframe_ts_idx"),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if self.timestamp is not None and timezone.is_naive(self.timestamp):
            errors["timestamp"] = "Timestamp must be timezone-aware (UTC)."

        prices = {
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
        }
        if all(value is not None for value in prices.values()):
            if any(value <= 0 for value in prices.values()):
                errors["open"] = "OHLC prices must be greater than zero."
            elif (
                self.low > self.open
                or self.low > self.close
                or self.high < self.open
                or self.high < self.close
                or self.low > self.high
            ):
                errors["high"] = "OHLC is inconsistent: low must be the minimum and high the maximum of open and close."

        if self.volume is not None and self.volume < 0:
            errors["volume"] = "Volume cannot be negative."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.instrument.symbol} {self.timeframe} {self.timestamp:%Y-%m-%d %H:%M}"


class MarketQualityIncident(models.Model):
    """One quality problem found for an instrument and timeframe."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"

    class Reason(models.TextChoices):
        MISSING_DATA = "missing_data", "Missing data"
        STALE = "stale", "Stale data"
        DUPLICATE = "duplicate", "Duplicate bars"
        OUTLIER = "outlier", "Price outlier"
        CLOCK_DRIFT = "clock_drift", "Clock drift"
        PROVIDER_MISMATCH = "provider_mismatch", "Provider mismatch"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="quality_incidents"
    )
    timeframe = models.CharField(max_length=4, choices=Candle.Timeframe.choices)
    reason = models.CharField(max_length=24, choices=Reason.choices)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    summary = models.CharField(max_length=250)
    details = models.JSONField(default=dict, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True, db_index=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-opened_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["instrument", "timeframe", "reason"],
                condition=Q(status="open"),
                name="market_quality_unique_open_incident",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.instrument_id} {self.timeframe} {self.reason} ({self.status})"


class InstrumentQualityState(models.Model):
    """Stored quality state and quarantine flag for one instrument timeframe."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="quality_states"
    )
    timeframe = models.CharField(max_length=4, choices=Candle.Timeframe.choices)
    status = models.CharField(max_length=10, default="ok")
    is_blocked = models.BooleanField(default=False)
    last_warning = models.CharField(max_length=500, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["instrument", "timeframe"]
        constraints = [
            models.UniqueConstraint(
                fields=["instrument", "timeframe"],
                name="market_quality_unique_state",
            ),
        ]

    def __str__(self) -> str:
        return f"Quality state for {self.instrument_id} {self.timeframe}"
