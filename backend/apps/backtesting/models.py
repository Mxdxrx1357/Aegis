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
    parameters = models.JSONField(
        default=dict,
        blank=True,
        help_text="Caller parameter overrides for this run.",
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
                condition=Q(end__gt=models.F("start")),
                name="backtest_end_after_start",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["pending", "running", "completed", "failed"]),
                name="backtest_valid_status",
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
        if self.strategy_version_id and self.workspace_id:
            if self.strategy_version.strategy.workspace_id != self.workspace_id:
                errors["strategy_version"] = "Strategy version must belong to this workspace."
        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return f"Backtest {self.strategy_version} on {self.instrument} ({self.status})"
