"""Backtest run results.

Design notes
------------
- A backtest belongs to a workspace and pins one immutable strategy version,
  one instrument and one timeframe.
- Results are stored as JSON: metrics, the equity curve and the list of
  simulated fills. Money values inside the JSON are decimal strings so no
  precision is lost.
- Money and quantities in Python code use ``Decimal``. Only research metrics
  are computed in ``float64`` inside the analytics package.
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.markets.models import Candle, PRICE_DECIMAL_PLACES, PRICE_MAX_DIGITS
from apps.strategies.models import StrategyVersion
from apps.workspaces.models import Workspace

RATE_MAX_DIGITS = 10
RATE_DECIMAL_PLACES = 8
SLIPPAGE_MAX_DIGITS = 10
SLIPPAGE_DECIMAL_PLACES = 4


class BacktestRun(models.Model):
    """One historical simulation of a strategy version."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    class Engine(models.TextChoices):
        BAR = "bar", "Bar-by-bar"
        EVENT = "event", "Event-driven"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="backtest_runs",
    )
    strategy_version = models.ForeignKey(
        StrategyVersion,
        on_delete=models.CASCADE,
        related_name="backtest_runs",
    )
    instrument = models.ForeignKey(
        "markets.Instrument",
        on_delete=models.PROTECT,
        related_name="backtest_runs",
    )
    timeframe = models.CharField(max_length=4, choices=Candle.Timeframe.choices)
    signal_timeframe = models.CharField(
        max_length=4, choices=Candle.Timeframe.choices, blank=True, default=""
    )
    start = models.DateTimeField(help_text="First bar start time, UTC.")
    end = models.DateTimeField(help_text="Last bar start time, UTC.")
    initial_capital = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        default="10000",
    )
    fee_rate = models.DecimalField(
        max_digits=RATE_MAX_DIGITS,
        decimal_places=RATE_DECIMAL_PLACES,
        default="0.001",
        help_text="Fraction of traded notional charged as a fee, for example 0.001 = 0.1%.",
    )
    slippage_bps = models.DecimalField(
        max_digits=SLIPPAGE_MAX_DIGITS,
        decimal_places=SLIPPAGE_DECIMAL_PLACES,
        default="0",
        help_text="Slippage in basis points applied against the trade direction.",
    )
    max_participation_rate = models.DecimalField(
        max_digits=RATE_MAX_DIGITS,
        decimal_places=RATE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Maximum fraction of a bar's volume that one fill may use.",
    )
    market_impact_bps = models.DecimalField(
        max_digits=SLIPPAGE_MAX_DIGITS,
        decimal_places=SLIPPAGE_DECIMAL_PLACES,
        default="0",
        help_text="Market impact in basis points per unit of volume traded.",
    )
    limit_offset_bps = models.DecimalField(
        max_digits=SLIPPAGE_MAX_DIGITS,
        decimal_places=SLIPPAGE_DECIMAL_PLACES,
        null=True,
        blank=True,
        help_text="Limit order offset in basis points from the execution bar open. Null means market orders.",
    )
    engine = models.CharField(
        max_length=8,
        choices=Engine.choices,
        default=Engine.BAR,
        help_text="Simulation engine: bar-by-bar Decimal model or event-driven order lifecycle.",
    )
    order_time_to_live_bars = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Expire working orders after this many bars (event engine only).",
    )
    parameters = models.JSONField(
        default=dict,
        blank=True,
        help_text="Caller parameter overrides for this run.",
    )
    batch_id = models.UUIDField(null=True, blank=True, db_index=True)
    cache_key = models.CharField(max_length=64, blank=True, default="", db_index=True)
    engine_version = models.CharField(max_length=64, blank=True, default="")
    data_hash = models.CharField(max_length=64, blank=True, default="")
    candle_snapshot = models.JSONField(
        default=list,
        blank=True,
        help_text="Primary keys of the candles used, for reproducible replays.",
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    error_message = models.TextField(blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    equity_curve = models.JSONField(default=list, blank=True)
    trades = models.JSONField(default=list, blank=True)
    order_events = models.JSONField(
        default=list,
        blank=True,
        help_text="Sequence-numbered order lifecycle events (event engine).",
    )
    portfolio = models.JSONField(
        default=list,
        blank=True,
        help_text="Per-bar portfolio snapshots (event engine).",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_backtest_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(initial_capital__gt=0),
                name="backtest_positive_initial_capital",
            ),
            models.CheckConstraint(
                condition=Q(fee_rate__gte=0) & Q(fee_rate__lt=1),
                name="backtest_valid_fee_rate",
            ),
            models.CheckConstraint(
                condition=Q(slippage_bps__gte=0),
                name="backtest_non_negative_slippage",
            ),
            models.CheckConstraint(
                condition=Q(limit_offset_bps__isnull=True) | Q(limit_offset_bps__gte=0),
                name="backtest_non_negative_limit_offset",
            ),
            models.CheckConstraint(
                condition=Q(end__gt=models.F("start")),
                name="backtest_end_after_start",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["pending", "running", "completed", "failed"]),
                name="backtest_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(engine__in=["bar", "event"]),
                name="backtest_valid_engine",
            ),
            models.CheckConstraint(
                condition=Q(order_time_to_live_bars__isnull=True)
                | Q(order_time_to_live_bars__gte=1),
                name="backtest_positive_order_ttl",
            ),
            models.CheckConstraint(
                condition=Q(engine="event") | Q(order_time_to_live_bars__isnull=True),
                name="backtest_order_ttl_requires_event_engine",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "-created_at"],
                name="backtest_workspace_created_idx",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.start is not None and self.end is not None and self.end <= self.start:
            errors["end"] = "End must be after start."
        if self.initial_capital is not None and self.initial_capital <= 0:
            errors["initial_capital"] = "Initial capital must be greater than zero."
        if self.fee_rate is not None and not (0 <= self.fee_rate < 1):
            errors["fee_rate"] = "Fee rate must be at least 0 and less than 1."
        if self.slippage_bps is not None and self.slippage_bps < 0:
            errors["slippage_bps"] = "Slippage cannot be negative."
        if self.engine and self.engine not in self.Engine.values:
            errors["engine"] = "Unknown engine."
        if self.order_time_to_live_bars is not None:
            if self.engine != self.Engine.EVENT:
                errors["order_time_to_live_bars"] = (
                    "Order time-to-live is only supported by the event engine."
                )
            elif self.order_time_to_live_bars < 1:
                errors["order_time_to_live_bars"] = (
                    "Order time-to-live must be at least 1 bar."
                )
        if self.strategy_version_id and self.workspace_id:
            if self.strategy_version.strategy.workspace_id != self.workspace_id:
                errors["strategy_version"] = "Strategy version must belong to this workspace."
        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return f"Backtest {self.strategy_version} on {self.instrument} ({self.status})"


class BacktestBatch(models.Model):
    """A parameter sweep or walk-forward study that owns several runs."""

    class Kind(models.TextChoices):
        SWEEP = "sweep", "Parameter sweep"
        WALKFORWARD = "walkforward", "Walk-forward"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="backtest_batches"
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    parameters = models.JSONField(default=dict, blank=True)
    total_runs = models.PositiveIntegerField(default=0)
    completed_runs = models.PositiveIntegerField(default=0)
    metrics = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_backtest_batches",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.kind} batch {self.id}"


class PortfolioBacktest(models.Model):
    """A combined backtest of several strategy legs on one capital base."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="portfolio_backtests"
    )
    name = models.CharField(max_length=120, blank=True)
    timeframe = models.CharField(max_length=4, choices=Candle.Timeframe.choices)
    start = models.DateTimeField()
    end = models.DateTimeField()
    initial_capital = models.DecimalField(
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        default="10000",
    )
    fee_rate = models.DecimalField(
        max_digits=RATE_MAX_DIGITS, decimal_places=RATE_DECIMAL_PLACES, default="0.001"
    )
    slippage_bps = models.DecimalField(
        max_digits=SLIPPAGE_MAX_DIGITS, decimal_places=SLIPPAGE_DECIMAL_PLACES, default="0"
    )
    legs = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    error_message = models.TextField(blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    equity_curve = models.JSONField(default=list, blank=True)
    leg_results = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_portfolio_backtests",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(initial_capital__gt=0),
                name="portfolio_backtest_positive_capital",
            ),
            models.CheckConstraint(
                condition=Q(fee_rate__gte=0) & Q(fee_rate__lt=1),
                name="portfolio_backtest_valid_fee",
            ),
            models.CheckConstraint(
                condition=Q(slippage_bps__gte=0),
                name="portfolio_backtest_valid_slippage",
            ),
            models.CheckConstraint(
                condition=Q(end__gt=models.F("start")),
                name="portfolio_backtest_end_after_start",
            ),
        ]

    def __str__(self) -> str:
        return self.name or f"Portfolio backtest {self.id}"

class Experiment(models.Model):
    """A research experiment pinned to its definition, data and result.

    The registry is keyed by ``(workspace, fingerprint)``, where the
    fingerprint is a SHA-256 hash of the backtest run's definition (strategy
    version, instrument, window, execution settings, parameters, engine
    version and candle data hash), or of a whole sweep/walk-forward batch and
    each of its planned runs. A single-run experiment can be pre-registered
    before it has a run; the completed run attaches to it later only when its
    definition reproduces the registered fingerprint. See
    ``apps.backtesting.experiments``.
    """

    class Kind(models.TextChoices):
        RUN = "run", "Single backtest run"
        BATCH = "batch", "Sweep or walk-forward batch"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(
        max_length=8, choices=Kind.choices, default=Kind.RUN, db_index=True
    )
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="experiments"
    )
    name = models.CharField(max_length=160)
    hypothesis = models.TextField(blank=True)
    fingerprint = models.CharField(max_length=64, editable=False, db_index=True)
    definition = models.JSONField(
        default=dict,
        blank=True,
        help_text="Readable snapshot of the run definition used for the fingerprint.",
    )
    data_hash = models.CharField(max_length=64, blank=True, default="")
    engine_version = models.CharField(max_length=64, blank=True, default="")
    run = models.ForeignKey(
        BacktestRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="experiments",
        help_text="Completed backtest run pinned as the experiment's result.",
    )
    batch = models.ForeignKey(
        BacktestBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="experiments",
        help_text="Sweep or walk-forward batch pinned as the experiment's result.",
    )
    metrics = models.JSONField(
        default=dict,
        blank=True,
        help_text="Result metrics at registration time.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_experiments",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "fingerprint"],
                name="experiment_unique_fingerprint_per_workspace",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "-created_at"],
                name="experiment_ws_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return self.name or f"Experiment {self.fingerprint[:12]}"


class ExperimentVerification(models.Model):
    """One stored verification report for an experiment (ADR 0089).

    Every call to ``verify_experiment`` appends a row, so the reproducibility
    badge stays meaningful even after the underlying run or candles change and
    the full history remains browsable without reading audit metadata.
    """

    id = models.BigAutoField(primary_key=True)
    experiment = models.ForeignKey(
        Experiment, on_delete=models.CASCADE, related_name="verifications"
    )
    kind = models.CharField(
        max_length=8, choices=Experiment.Kind.choices, default=Experiment.Kind.RUN
    )
    reproducible = models.BooleanField(default=False)
    run_available = models.BooleanField(default=False)
    definition_changed = models.BooleanField(default=False)
    matched = models.BooleanField(default=False)
    data_changed = models.BooleanField(default=False)
    engine_changed = models.BooleanField(default=False)
    changed_fields = models.JSONField(default=list, blank=True)
    report = models.JSONField(default=dict, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="experiment_verifications",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["experiment", "-created_at"],
                name="expver_exp_created_idx",
            ),
        ]

    def __str__(self) -> str:
        state = "reproducible" if self.reproducible else "drift"
        return f"Verification {self.id} of {self.experiment_id}: {state}"
