"""Paper trading business rules.

All order placement goes through ``place_order``. It finds the market price
from the latest stored candle close (ADR 0014), fills marketable orders and
stores pending limit orders. Pending limit orders fill later through
``process_pending_orders``.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.analytics.risk import rebalance_deltas
from apps.backtesting.engine import MAX_BACKTEST_CANDLES
from apps.markets.models import Candle, Instrument
from apps.markets.quality import paper_data_quality_error
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import (
    StrategyConcurrencyError,
    StrategyInputError,
    StrategyOutputError,
    StrategyRunner,
    StrategySandboxError,
    run_strategy_version,
    validate_parameters,
)
from apps.workspaces.models import (
    PORTFOLIO_LIMIT_FIELDS,
    Alert,
    Workspace,
    WorkspacePortfolioLimits,
)
from apps.workspaces.services import (
    check_workspace_quota,
    increment_workspace_usage,
    raise_alert,
    record_audit_event,
    resolve_alerts,
)

from .ledger import apply_cash_movement, record_initial_deposit
from .models import (
    PaperAccount,
    PaperEquitySnapshot,
    PaperExecutionAnomaly,
    PaperFill,
    PaperLedgerEntry,
    PaperOrder,
    PaperOrderEvent,
    PaperRiskDecision,
    PaperStrategyLink,
    PaperTradingControl,
)
from .oms import open_order_lifecycle, transition_order
from .risk_log import record_risk_decision

logger = logging.getLogger(__name__)
MONEY_QUANT = Decimal("0.0000000001")
QUANTITY_QUANT = Decimal("0.000000000001")
SANDBOX_FAILURE_MESSAGE = "The strategy sandbox failed."
MAX_HISTORY_CANDLES = MAX_BACKTEST_CANDLES
MAX_CANDLE_ATTEMPTS = 3
PROCESSING_STALE_AFTER = timedelta(minutes=5)
MAX_CATCH_UP_CANDLES = 100
RISK_LIMIT_FIELDS = (
    "max_order_value",
    "max_position_value",
    "daily_loss_limit",
    "max_drawdown_pct",
)
# Auto-pause reasons. Only daily-loss and drawdown pauses (accounts) and
# data-quality or repeated-failure pauses (links) can auto-resume; backtest
# drift stays manual.
ACCOUNT_DAILY_LOSS_REASON = "Account daily loss limit reached."
WORKSPACE_DAILY_LOSS_REASON = "Workspace daily loss limit reached."
ACCOUNT_DRAWDOWN_REASON = "Account drawdown limit reached."
DAILY_LOSS_PAUSE_REASONS = (ACCOUNT_DAILY_LOSS_REASON, WORKSPACE_DAILY_LOSS_REASON)
ACCOUNT_AUTO_RESUME_REASONS = (*DAILY_LOSS_PAUSE_REASONS, ACCOUNT_DRAWDOWN_REASON)
DATA_QUALITY_PAUSE_PREFIX = "Paused by data quality: "
SANDBOX_FAILURE_PAUSE_REASON = "Paused after repeated sandbox failures."
DRIFT_PAUSE_PREFIX = "Paused by backtest-to-paper drift: "
EXECUTION_ANOMALY_PAUSE_PREFIX = "Paused by execution anomaly: "
EXECUTION_ANOMALY_LOOKBACK = timedelta(hours=24)
EXECUTION_ANOMALY_CLOCK_TOLERANCE = timedelta(seconds=5)
CLOSED_ORDER_EVENT_TYPES = (
    PaperOrderEvent.EventType.FILLED,
    PaperOrderEvent.EventType.REJECTED,
    PaperOrderEvent.EventType.CANCELLED,
    PaperOrderEvent.EventType.EXPIRED,
)


def get_runner() -> StrategyRunner:
    """Return the runner for automatic paper trading. Tests patch this function."""
    from apps.strategies.runner_service import configured_runner

    return configured_runner()


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANT)


def _quantity(value: Decimal) -> Decimal:
    return Decimal(value).quantize(QUANTITY_QUANT)


def latest_price(instrument: Instrument) -> Decimal | None:
    """Return the close of the newest stored candle for ``instrument``."""
    candle = (
        Candle.objects.filter(instrument=instrument)
        .order_by("-timestamp", "-id")
        .only("close")
        .first()
    )
    return candle.close if candle is not None else None


def _clean_risk_limits(limits: dict) -> dict:
    cleaned = {}
    errors = {}
    for field in RISK_LIMIT_FIELDS:
        if field not in limits:
            continue
        value = limits[field]
        if value is None or value == "":
            cleaned[field] = None
            continue
        try:
            value = Decimal(value)
        except Exception:  # noqa: BLE001 - Decimal raises InvalidOperation or TypeError.
            errors[field] = "Limit must be a number or empty."
            continue
        if value <= 0:
            errors[field] = "Limit must be greater than zero or empty."
            continue
        if field == "max_drawdown_pct":
            if value > Decimal("100"):
                errors[field] = "Drawdown limit must be at most 100 percent."
                continue
            cleaned[field] = value.quantize(Decimal("0.0001"))
            continue
        cleaned[field] = _money(value)
    if errors:
        raise ValidationError(errors)
    return cleaned


def _clean_execution_settings(values: dict) -> dict:
    cleaned = {}
    errors = {}
    for field in ("spread_bps", "volume_limit_pct"):
        if field not in values or values[field] is None:
            continue
        try:
            value = Decimal(values[field])
        except Exception:  # noqa: BLE001
            errors[field] = "Value must be a number."
            continue
        if field == "spread_bps":
            if not (Decimal("0") <= value < Decimal("10000")):
                errors[field] = "Spread must be at least 0 and less than 10000 basis points."
                continue
            cleaned[field] = value
        else:
            if not (Decimal("0") <= value <= Decimal("100")):
                errors[field] = "Volume limit must be between 0 and 100 percent."
                continue
            cleaned[field] = value
    if "fill_delay_seconds" in values and values["fill_delay_seconds"] is not None:
        try:
            delay = int(values["fill_delay_seconds"])
        except (TypeError, ValueError):
            errors["fill_delay_seconds"] = "Fill delay must be a whole number of seconds."
        else:
            if not 0 <= delay <= 86400:
                errors["fill_delay_seconds"] = "Fill delay must be between 0 and 86400 seconds."
            else:
                cleaned["fill_delay_seconds"] = delay
    if errors:
        raise ValidationError(errors)
    return cleaned


def create_account(
    *,
    workspace: Workspace,
    name: str,
    initial_cash: Decimal = Decimal("10000"),
    base_currency: str = "USD",
    fee_rate: Decimal = Decimal("0.001"),
    slippage_bps: Decimal = Decimal("0"),
    spread_bps: Decimal = Decimal("0"),
    fill_delay_seconds: int = 0,
    volume_limit_pct: Decimal = Decimal("0"),
    max_order_value=None,
    max_position_value=None,
    daily_loss_limit=None,
    max_drawdown_pct=None,
    created_by=None,
) -> PaperAccount:
    """Create a paper account with cash equal to ``initial_cash``."""
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Account name cannot be empty."})
    if PaperAccount.objects.filter(workspace=workspace, name=name).exists():
        raise ValidationError({"name": "A paper account with this name already exists in this workspace."})
    initial_cash = Decimal(initial_cash)
    fee_rate = Decimal(fee_rate)
    slippage_bps = Decimal(slippage_bps)
    if initial_cash <= 0:
        raise ValidationError({"initial_cash": "Initial cash must be greater than zero."})
    if not (Decimal("0") <= fee_rate < Decimal("1")):
        raise ValidationError({"fee_rate": "Fee rate must be at least 0 and less than 1."})
    if not (Decimal("0") <= slippage_bps < Decimal("10000")):
        raise ValidationError(
            {"slippage_bps": "Slippage must be at least 0 and less than 10000 basis points."}
        )
    execution = _clean_execution_settings(
        {
            "spread_bps": spread_bps,
            "fill_delay_seconds": fill_delay_seconds,
            "volume_limit_pct": volume_limit_pct,
        }
    )
    base_currency = (base_currency or "USD").strip().upper()
    if not base_currency:
        raise ValidationError({"base_currency": "Base currency cannot be empty."})
    limits = _clean_risk_limits(
        {
            "max_order_value": max_order_value,
            "max_position_value": max_position_value,
            "daily_loss_limit": daily_loss_limit,
            "max_drawdown_pct": max_drawdown_pct,
        }
    )
    with transaction.atomic():
        account = PaperAccount.objects.create(
            workspace=workspace,
            name=name,
            base_currency=base_currency,
            initial_cash=_money(initial_cash),
            cash=_money(initial_cash),
            peak_equity=_money(initial_cash),
            fee_rate=fee_rate,
            slippage_bps=slippage_bps,
            created_by=created_by,
            **execution,
            **limits,
        )
        record_initial_deposit(account, actor=created_by)
        record_audit_event(
            workspace=workspace,
            action="paper_account.created",
            actor=created_by,
            target_type="paper_account",
            target_id=str(account.id),
            metadata={"name": account.name},
        )
    return account


def update_account_risk_limits(
    *, account: PaperAccount, limits: dict, actor=None, execution: dict | None = None
) -> PaperAccount:
    """Set or clear the risk limits and execution settings of a paper account."""
    cleaned = _clean_risk_limits(limits)
    cleaned_execution = _clean_execution_settings(execution or {})
    combined = {**cleaned, **cleaned_execution}
    if not combined:
        raise ValidationError({"detail": "Provide at least one account setting to update."})
    with transaction.atomic():
        locked = PaperAccount.objects.select_for_update().get(pk=account.pk)
        for field, value in combined.items():
            setattr(locked, field, value)
        locked.save(update_fields=[*combined, "updated_at"])
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.risk_limits_updated",
            actor=actor,
            target_type="paper_account",
            target_id=str(locked.id),
            metadata={
                field: (None if value is None else format(value, "f"))
                for field, value in combined.items()
            },
        )
    return locked


def set_auto_trading_paused(*, workspace: Workspace, paused: bool, actor=None):
    """Pause or resume all automatic strategy links in a workspace."""
    paused = bool(paused)
    with transaction.atomic():
        control, _ = PaperTradingControl.objects.select_for_update().get_or_create(
            workspace=workspace
        )
        was_paused = control.auto_trading_paused
        control.auto_trading_paused = paused
        if paused:
            control.paused_at = timezone.now()
            control.paused_by = actor
        else:
            control.paused_at = None
            control.paused_by = None
        control.save(
            update_fields=["auto_trading_paused", "paused_at", "paused_by", "updated_at"]
        )
        if was_paused and not paused:
            # Do not trade candles that arrived during the pause.
            links = PaperStrategyLink.objects.select_for_update().filter(
                account__workspace=workspace,
                account__is_active=True,
                is_active=True,
            )
            for link in links:
                link.last_candle_at = _latest_candle_time(link.instrument, link.timeframe)
                link.processing_candle_at = None
                link.processing_started_at = None
                link.retry_count = 0
                link.last_error = ""
                link.save(
                    update_fields=[
                        "last_candle_at",
                        "processing_candle_at",
                        "processing_started_at",
                        "retry_count",
                        "last_error",
                        "updated_at",
                    ]
                )
        record_audit_event(
            workspace=workspace,
            action="paper_trading.paused" if paused else "paper_trading.resumed",
            actor=actor,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata={"auto_trading_paused": paused},
        )
    return control


def set_account_trading_paused(*, account: PaperAccount, paused: bool, actor=None) -> PaperAccount:
    """Set the manual kill switch for one paper account.

    Resuming clears both the manual pause and an automatic safety pause, and
    moves active links to the newest candle so the pause window is not traded.
    """
    paused = bool(paused)
    now = timezone.now()
    with transaction.atomic():
        locked = PaperAccount.objects.select_for_update().get(pk=account.pk)
        if paused:
            locked.trading_paused = True
            locked.paused_at = now
            locked.paused_by = actor
            update_fields = ["trading_paused", "paused_at", "paused_by", "updated_at"]
        else:
            locked.trading_paused = False
            locked.paused_at = None
            locked.paused_by = None
            locked.auto_paused = False
            locked.auto_pause_reason = ""
            locked.auto_paused_at = None
            update_fields = [
                "trading_paused",
                "paused_at",
                "paused_by",
                "auto_paused",
                "auto_pause_reason",
                "auto_paused_at",
                "updated_at",
            ]
            links = PaperStrategyLink.objects.select_for_update().filter(
                account=locked, is_active=True
            )
            for link in links:
                link.last_candle_at = _latest_candle_time(link.instrument, link.timeframe)
                link.processing_candle_at = None
                link.processing_started_at = None
                link.retry_count = 0
                link.last_error = ""
                link.save(
                    update_fields=[
                        "last_candle_at",
                        "processing_candle_at",
                        "processing_started_at",
                        "retry_count",
                        "last_error",
                        "updated_at",
                    ]
                )
        locked.save(update_fields=update_fields)
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.paused" if paused else "paper_account.resumed",
            actor=actor,
            target_type="paper_account",
            target_id=str(locked.id),
            metadata={"trading_paused": paused},
        )
        if not paused:
            resolve_alerts(
                workspace=locked.workspace,
                source_type="paper_account",
                source_id=str(locked.pk),
            )
    return locked


def _account_pause_reason(account: PaperAccount) -> str:
    if account.trading_paused:
        return "This paper account is paused by the account kill switch."
    if account.auto_paused:
        return account.auto_pause_reason or "This paper account is paused by a safety rule."
    return ""


def _auto_trading_paused(workspace_id) -> bool:
    return PaperTradingControl.objects.filter(
        workspace_id=workspace_id, auto_trading_paused=True
    ).exists()


def _paused_workspace_ids() -> set:
    return set(
        PaperTradingControl.objects.filter(auto_trading_paused=True).values_list(
            "workspace_id", flat=True
        )
    )


def _price_at_or_before(instrument: Instrument, when) -> Decimal | None:
    candle = (
        Candle.objects.filter(instrument=instrument, timestamp__lte=when)
        .order_by("-timestamp")
        .only("close")
        .first()
    )
    return candle.close if candle is not None else None


def _day_start_equity(account: PaperAccount, day_start) -> Decimal:
    """Return the account equity at UTC midnight before ``day_start``."""
    fills = (
        PaperFill.objects.filter(order__account=account, filled_at__lt=day_start)
        .select_related("order", "order__instrument")
        .order_by("filled_at", "id")
    )
    cash = account.initial_cash
    quantities: dict = {}
    instruments: dict = {}
    last_prices: dict = {}
    for fill in fills:
        order = fill.order
        instrument = order.instrument
        instruments[instrument.id] = instrument
        if order.side == PaperOrder.Side.BUY:
            cash -= fill.quantity * fill.price + fill.fee
            quantities[instrument.id] = quantities.get(instrument.id, Decimal("0")) + fill.quantity
        else:
            cash += fill.quantity * fill.price - fill.fee
            quantities[instrument.id] = quantities.get(instrument.id, Decimal("0")) - fill.quantity
        last_prices[instrument.id] = fill.price
    # Manual cash adjustments before the day boundary also move starting cash.
    cash += sum(
        (
            entry.amount
            for entry in PaperLedgerEntry.objects.filter(
                account=account,
                entry_type=PaperLedgerEntry.EntryType.ADJUSTMENT,
                created_at__lt=day_start,
            )
        ),
        Decimal("0"),
    )
    cash = _money(cash)
    start_equity = cash
    for instrument_id, quantity in quantities.items():
        if quantity == 0:
            continue
        price = _price_at_or_before(instruments[instrument_id], day_start)
        if price is None:
            price = last_prices[instrument_id]
        start_equity += quantity * price
    return start_equity


def _daily_loss(account: PaperAccount, now=None) -> Decimal:
    """Return today's equity loss from UTC midnight, floored at zero."""
    now = now or timezone.now()
    day_start = now.astimezone(dt_timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start_equity = _day_start_equity(account, day_start)
    current_equity = account_snapshot(account)["equity"]
    loss = start_equity - current_equity
    return loss if loss > 0 else Decimal("0")


def account_intraday_pnl(account: PaperAccount, now=None) -> dict:
    """Return the live mark-to-market equity and UTC day P&L for an account."""
    now = now or timezone.now()
    day_start = now.astimezone(dt_timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    snapshot = account_snapshot(account)
    equity = snapshot["equity"]
    start_equity = _day_start_equity(account, day_start)
    daily_pnl = equity - start_equity
    daily_return = (
        daily_pnl / start_equity if start_equity != 0 else Decimal("0")
    )
    return {
        "as_of": now.isoformat(),
        "equity": _money(equity),
        "day_start_equity": _money(start_equity),
        "daily_pnl": _money(daily_pnl),
        "daily_return": float(daily_return),
    }


def account_drawdown(account: PaperAccount, *, now=None) -> dict:
    """Return the account's equity high-water mark and current drawdown.

    The peak is tracked on flow-adjusted equity: manual cash adjustments are
    subtracted from equity from the moment they happened, so deposits and
    withdrawals neither raise the peak nor look like a loss. The peak takes
    the initial cash, every daily equity snapshot and the live equity into
    account. The drawdown is the drop from that peak as a fraction of the
    peak, and the limit is reached when the drawdown in percent is at least
    ``max_drawdown_pct``.
    """
    now = now or timezone.now()
    adjustments = list(
        PaperLedgerEntry.objects.filter(
            account=account,
            entry_type=PaperLedgerEntry.EntryType.ADJUSTMENT,
        )
        .order_by("created_at", "id")
        .values_list("created_at", "amount")
    )

    def flows_as_of(moment) -> Decimal:
        return sum(
            (amount for created, amount in adjustments if created <= moment),
            Decimal("0"),
        )

    fresh = PaperAccount.objects.filter(pk=account.pk).first() or account
    stored_peak = (
        _money(fresh.peak_equity)
        if fresh.peak_equity is not None
        else _money(fresh.initial_cash)
    )
    peak = stored_peak
    for snapshot in PaperEquitySnapshot.objects.filter(account=account):
        adjusted = _money(snapshot.equity - flows_as_of(snapshot.updated_at))
        if adjusted > peak:
            peak = adjusted
    equity = _money(account_snapshot(fresh)["equity"])
    adjusted_now = _money(equity - flows_as_of(now))
    if adjusted_now > peak:
        peak = adjusted_now
    if fresh.pk and peak > stored_peak:
        PaperAccount.objects.filter(
            Q(peak_equity__isnull=True) | Q(peak_equity__lt=peak), pk=fresh.pk
        ).update(peak_equity=peak)
        fresh.peak_equity = peak
        account.peak_equity = peak
    drawdown = Decimal("0")
    if peak > 0 and adjusted_now < peak:
        drawdown = (peak - adjusted_now) / peak
    drawdown_pct = (drawdown * Decimal("100")).quantize(Decimal("0.0001"))
    limit = account.max_drawdown_pct
    reached = limit is not None and drawdown_pct >= Decimal(limit)
    return {
        "equity": equity,
        "peak_equity": peak,
        "adjusted_equity": adjusted_now,
        "drawdown": drawdown,
        "drawdown_pct": drawdown_pct,
        "max_drawdown_pct": limit,
        "limit_reached": reached,
    }


def _mark_account_auto_paused(account: PaperAccount, reason: str, now) -> PaperAccount:
    with transaction.atomic():
        locked = PaperAccount.objects.select_for_update().select_related("workspace").get(
            pk=account.pk
        )
        if locked.auto_paused or locked.trading_paused:
            return locked
        locked.auto_paused = True
        locked.auto_pause_reason = reason[:200]
        locked.auto_paused_at = now
        locked.save(update_fields=["auto_paused", "auto_pause_reason", "auto_paused_at", "updated_at"])
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.auto_paused",
            actor=None,
            target_type="paper_account",
            target_id=str(locked.id),
            metadata={"reason": reason[:200]},
        )
        raise_alert(
            workspace=locked.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            summary=f"Paper account paused: {reason}"[:200],
            detail=reason,
            source_type="paper_account",
            source_id=str(locked.pk),
        )
    return locked


def _change_account_auto_pause_reason(
    account: PaperAccount, current_reason: str, reason: str, now
) -> bool:
    """Replace one auto-resumable account pause reason with another."""
    with transaction.atomic():
        locked = PaperAccount.objects.select_for_update().select_related("workspace").get(
            pk=account.pk
        )
        if (
            not locked.auto_paused
            or locked.trading_paused
            or locked.auto_pause_reason != current_reason
        ):
            return False
        locked.auto_pause_reason = reason[:200]
        locked.auto_paused_at = now
        locked.save(
            update_fields=["auto_pause_reason", "auto_paused_at", "updated_at"]
        )
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.auto_paused",
            actor=None,
            target_type="paper_account",
            target_id=str(locked.id),
            metadata={"reason": reason[:200]},
        )
        raise_alert(
            workspace=locked.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            summary=f"Paper account paused: {reason}"[:200],
            detail=reason,
            source_type="paper_account",
            source_id=str(locked.pk),
        )
    return True


def _mark_link_auto_paused(
    link: PaperStrategyLink, reason: str, now, *, replace: bool = False
) -> PaperStrategyLink:
    reason = reason[:200]
    with transaction.atomic():
        locked = PaperStrategyLink.objects.select_for_update().select_related(
            "account", "account__workspace"
        ).get(pk=link.pk)
        if locked.auto_paused and (not replace or locked.auto_pause_reason == reason):
            return locked
        locked.auto_paused = True
        locked.auto_pause_reason = reason
        locked.auto_paused_at = now
        locked.processing_candle_at = None
        locked.processing_started_at = None
        locked.retry_count = 0
        locked.last_error = reason
        locked.save(
            update_fields=[
                "auto_paused",
                "auto_pause_reason",
                "auto_paused_at",
                "processing_candle_at",
                "processing_started_at",
                "retry_count",
                "last_error",
                "updated_at",
            ]
        )
        record_audit_event(
            workspace=locked.account.workspace,
            action="paper_strategy_link.auto_paused",
            actor=None,
            target_type="paper_strategy_link",
            target_id=str(locked.id),
            metadata={"reason": reason},
        )
        raise_alert(
            workspace=locked.account.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            summary=f"Paper link paused: {reason}"[:200],
            detail=reason,
            source_type="paper_strategy_link",
            source_id=str(locked.pk),
        )
    return locked


def _daily_loss_pause_reason(account, now, workspace_accounts, workspace_losses) -> str:
    """Return why ``account`` breaches a daily loss limit right now, or ``""``."""
    limits = WorkspacePortfolioLimits.objects.filter(
        workspace_id=account.workspace_id
    ).first()
    if limits is not None and limits.max_daily_loss is not None:
        loss = workspace_losses.get(account.workspace_id)
        if loss is None:
            loss = sum(
                (
                    _daily_loss(item, now)
                    for item in workspace_accounts
                    if item.workspace_id == account.workspace_id
                ),
                Decimal("0"),
            )
            workspace_losses[account.workspace_id] = loss
        if loss >= limits.max_daily_loss:
            return WORKSPACE_DAILY_LOSS_REASON
    elif account.daily_loss_limit is not None:
        if _daily_loss(account, now) >= account.daily_loss_limit:
            return ACCOUNT_DAILY_LOSS_REASON
    return ""


def _drawdown_pause_reason(account, now=None) -> str:
    """Return why the account breaches its drawdown limit right now, or ``""``."""
    if account.max_drawdown_pct is None:
        return ""
    if account_drawdown(account, now=now)["limit_reached"]:
        return ACCOUNT_DRAWDOWN_REASON
    return ""


def _resume_account_auto_pause(account: PaperAccount, reason: str) -> bool:
    """Clear a daily-loss or drawdown pause once it no longer breaches.

    Mirrors manual resume: active links move to the newest stored candle so
    the pause window is not traded, the alert resolves and an audit event is
    written.
    """
    with transaction.atomic():
        locked = (
            PaperAccount.objects.select_for_update()
            .select_related("workspace")
            .get(pk=account.pk)
        )
        if (
            not locked.auto_paused
            or locked.trading_paused
            or locked.auto_pause_reason != reason
        ):
            return False
        locked.auto_paused = False
        locked.auto_pause_reason = ""
        locked.auto_paused_at = None
        locked.save(
            update_fields=[
                "auto_paused",
                "auto_pause_reason",
                "auto_paused_at",
                "updated_at",
            ]
        )
        links = PaperStrategyLink.objects.select_for_update().filter(
            account=locked, is_active=True
        )
        for link in links:
            link.last_candle_at = _latest_candle_time(link.instrument, link.timeframe)
            link.processing_candle_at = None
            link.processing_started_at = None
            link.retry_count = 0
            link.last_error = ""
            link.save(
                update_fields=[
                    "last_candle_at",
                    "processing_candle_at",
                    "processing_started_at",
                    "retry_count",
                    "last_error",
                    "updated_at",
                ]
            )
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.auto_resumed",
            actor=None,
            target_type="paper_account",
            target_id=str(locked.id),
            metadata={"reason": reason[:200]},
        )
        resolve_alerts(
            workspace=locked.workspace,
            source_type="paper_account",
            source_id=str(locked.pk),
        )
    return True


def _resume_link_auto_pause(link: PaperStrategyLink, reason: str) -> bool:
    """Clear a data-quality or failure safety pause on one link.

    Mirrors manual link resume: the link restarts from the newest stored
    candle, its alert resolves and an audit event is written.
    """
    with transaction.atomic():
        locked = (
            PaperStrategyLink.objects.select_for_update()
            .select_related("account", "account__workspace", "instrument")
            .get(pk=link.pk)
        )
        if (
            not locked.auto_paused
            or not locked.is_active
            or locked.auto_pause_reason != reason
        ):
            return False
        locked.last_candle_at = _latest_candle_time(locked.instrument, locked.timeframe)
        locked.processing_candle_at = None
        locked.processing_started_at = None
        locked.retry_count = 0
        locked.last_error = ""
        locked.auto_paused = False
        locked.auto_pause_reason = ""
        locked.auto_paused_at = None
        locked.save(
            update_fields=[
                "last_candle_at",
                "processing_candle_at",
                "processing_started_at",
                "retry_count",
                "last_error",
                "auto_paused",
                "auto_pause_reason",
                "auto_paused_at",
                "updated_at",
            ]
        )
        record_audit_event(
            workspace=locked.account.workspace,
            action="paper_strategy_link.auto_resumed",
            actor=None,
            target_type="paper_strategy_link",
            target_id=str(locked.id),
            metadata={"reason": reason[:200]},
        )
        resolve_alerts(
            workspace=locked.account.workspace,
            source_type="paper_strategy_link",
            source_id=str(locked.pk),
        )
    return True


def evaluate_paper_safety_pauses(*, workspace=None, now=None) -> int:
    """Auto-pause and auto-resume paper safety pauses.

    Daily-loss and drawdown pauses on accounts clear once the loss or
    drawdown no longer breaches (a new UTC day, recovered equity or a
    raised/removed limit). Data-quality pauses on links clear when recent
    candles are healthy again. Links paused after repeated sandbox failures
    retry after ``PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES`` (0 keeps them
    paused for manual resume). Backtest-drift pauses and manual kill switches
    never auto-resume. Returns the number of new pauses.
    """
    now = now or timezone.now()
    accounts = PaperAccount.objects.filter(is_active=True).select_related("workspace")
    if workspace is not None:
        accounts = accounts.filter(workspace=workspace)
    paused_count = 0
    checked_accounts = list(accounts)
    workspace_losses: dict = {}
    for account in checked_accounts:
        reason = _daily_loss_pause_reason(
            account, now, checked_accounts, workspace_losses
        ) or _drawdown_pause_reason(account, now)
        if account.trading_paused:
            continue
        if account.auto_paused:
            current_reason = account.auto_pause_reason
            if current_reason not in ACCOUNT_AUTO_RESUME_REASONS:
                continue
            if not reason:
                _resume_account_auto_pause(account, current_reason)
            elif current_reason != reason:
                _change_account_auto_pause_reason(
                    account, current_reason, reason, now
                )
            continue
        if reason:
            _mark_account_auto_paused(account, reason, now)
            paused_count += 1

    cooldown_minutes = int(
        getattr(settings, "PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES", 60)
    )
    cooldown = timedelta(minutes=cooldown_minutes) if cooldown_minutes > 0 else None
    links = PaperStrategyLink.objects.filter(
        is_active=True,
        account__is_active=True,
    ).select_related("account", "instrument")
    if workspace is not None:
        links = links.filter(account__workspace=workspace)
    paused_workspaces = _paused_workspace_ids()
    for link in links:
        account = link.account
        if account.trading_paused or account.workspace_id in paused_workspaces:
            continue
        if link.auto_paused:
            if account.auto_paused:
                continue
            reason = link.auto_pause_reason
            if not (
                reason.startswith(DATA_QUALITY_PAUSE_PREFIX)
                or reason == SANDBOX_FAILURE_PAUSE_REASON
            ):
                # Backtest-drift and other pauses stay manual.
                continue
            if reason == SANDBOX_FAILURE_PAUSE_REASON:
                if (
                    cooldown is None
                    or link.auto_paused_at is None
                    or now - link.auto_paused_at < cooldown
                ):
                    continue
            quality_error = paper_data_quality_error(
                link.instrument, link.timeframe, now=now
            )
            if quality_error:
                continue
            _resume_link_auto_pause(link, reason)
            continue
        if account.auto_paused:
            continue
        quality_error = paper_data_quality_error(
            link.instrument, link.timeframe, now=now
        )
        if quality_error:
            _mark_link_auto_paused(
                link, f"{DATA_QUALITY_PAUSE_PREFIX}{quality_error}"[:200], now
            )
            paused_count += 1
    return paused_count


def _record_execution_anomaly(
    *, order: PaperOrder, fill: PaperFill | None, code: str, detail: str, context: dict
) -> PaperExecutionAnomaly | None:
    """Record one execution anomaly once; return the row only when new."""
    if fill is not None:
        lookup = {"fill": fill, "code": code}
    else:
        lookup = {"order": order, "fill": None, "code": code}
    anomaly, created = PaperExecutionAnomaly.objects.get_or_create(
        defaults={
            "account_id": order.account_id,
            "source_link_id": order.source_link_id,
            "order": order,
            "instrument_id": order.instrument_id,
            "detail": detail,
            "context": context,
        },
        **lookup,
    )
    return anomaly if created else None


def evaluate_paper_execution_anomalies(*, workspace=None, account=None, now=None) -> int:
    """Scan recent paper fills and orders for execution anomalies.

    Fills from the last ``EXECUTION_ANOMALY_LOOKBACK`` (and fills of orders
    created in that window) are checked for future timestamps, fills before
    the order existed, fills after the order closed, wrong limit prices,
    fees that do not match the account fee rate and non-positive amounts.
    Orders are checked for overfills and for filled orders whose fills do not
    cover the order quantity. Each defect is stored once in the append-only
    ``PaperExecutionAnomaly`` log; new defects raise one
    ``execution_anomaly`` alert and an audit event per account and pause the
    offending strategy links for manual resume. Returns the number of new
    anomalies recorded.
    """
    now = now or timezone.now()
    since = now - EXECUTION_ANOMALY_LOOKBACK
    orders = PaperOrder.objects.select_related(
        "account", "account__workspace", "source_link", "instrument"
    )
    if workspace is not None:
        orders = orders.filter(account__workspace=workspace)
    if account is not None:
        orders = orders.filter(account=account)
    recent_orders = orders.filter(created_at__gte=since)
    fills = list(
        PaperFill.objects.filter(Q(filled_at__gte=since) | Q(order__in=recent_orders))
        .select_related(
            "order",
            "order__account",
            "order__account__workspace",
            "order__source_link",
            "order__instrument",
        )
        .order_by("filled_at", "id")
    )
    fill_order_ids = [fill.order_id for fill in fills]
    scanned_orders = list(
        orders.filter(Q(created_at__gte=since) | Q(pk__in=fill_order_ids)).distinct()
    )
    scanned_ids = [order.pk for order in scanned_orders]
    closed_at: dict = {}
    for order_id, created_at in (
        PaperOrderEvent.objects.filter(
            order_id__in=scanned_ids, event_type__in=CLOSED_ORDER_EVENT_TYPES
        )
        .order_by("order_id", "created_at", "sequence")
        .values_list("order_id", "created_at")
    ):
        closed_at.setdefault(order_id, created_at)
    created: list = []

    def record(order, fill, code, detail, context):
        anomaly = _record_execution_anomaly(
            order=order, fill=fill, code=code, detail=detail, context=context
        )
        if anomaly is not None:
            created.append((anomaly, order))

    Code = PaperExecutionAnomaly.Code
    for fill in fills:
        order = fill.order
        acct = order.account
        if fill.filled_at > now + EXECUTION_ANOMALY_CLOCK_TOLERANCE:
            record(
                order,
                fill,
                Code.FILL_IN_FUTURE,
                f"Fill timestamp {fill.filled_at.isoformat()} is after the scan time {now.isoformat()}.",
                {"filled_at": fill.filled_at, "scanned_at": now},
            )
        if fill.filled_at + EXECUTION_ANOMALY_CLOCK_TOLERANCE < order.created_at:
            record(
                order,
                fill,
                Code.FILL_BEFORE_ORDER,
                f"Fill timestamp {fill.filled_at.isoformat()} is before the order was created at {order.created_at.isoformat()}.",
                {"filled_at": fill.filled_at, "order_created_at": order.created_at},
            )
        closed = closed_at.get(order.pk)
        if closed is not None and fill.filled_at > closed + EXECUTION_ANOMALY_CLOCK_TOLERANCE:
            record(
                order,
                fill,
                Code.FILL_AFTER_CLOSE,
                f"Fill timestamp {fill.filled_at.isoformat()} is after the order closed at {closed.isoformat()}.",
                {"filled_at": fill.filled_at, "closed_at": closed},
            )
        if (
            order.order_type == PaperOrder.OrderType.LIMIT
            and order.limit_price is not None
            and fill.price != order.limit_price
        ):
            record(
                order,
                fill,
                Code.LIMIT_PRICE_MISMATCH,
                f"Limit fill price {fill.price} differs from the order limit price {order.limit_price}.",
                {"fill_price": fill.price, "limit_price": order.limit_price},
            )
        expected_fee = _money(fill.quantity * fill.price * acct.fee_rate)
        if fill.fee != expected_fee:
            record(
                order,
                fill,
                Code.FEE_MISMATCH,
                f"Fill fee {fill.fee} differs from the expected fee {expected_fee} at fee rate {acct.fee_rate}.",
                {
                    "fee": fill.fee,
                    "expected_fee": expected_fee,
                    "fee_rate": acct.fee_rate,
                },
            )
        if fill.quantity <= 0 or fill.price <= 0 or fill.fee < 0:
            record(
                order,
                fill,
                Code.NON_POSITIVE_AMOUNT,
                f"Fill has quantity {fill.quantity}, price {fill.price} and fee {fill.fee}.",
                {"quantity": fill.quantity, "price": fill.price, "fee": fill.fee},
            )

    totals: dict = {}
    for row in (
        PaperFill.objects.filter(order_id__in=scanned_ids)
        .values("order_id")
        .annotate(total=Sum("quantity"))
    ):
        totals[row["order_id"]] = row["total"] or Decimal("0")
    for order in scanned_orders:
        total = totals.get(order.pk, Decimal("0"))
        if total > order.quantity:
            record(
                order,
                None,
                Code.OVERFILL,
                f"Fills total {total}, above the order quantity {order.quantity}.",
                {"filled_quantity": total, "order_quantity": order.quantity},
            )
        elif order.status == PaperOrder.Status.FILLED and total < order.quantity:
            record(
                order,
                None,
                Code.INCOMPLETE_FILL,
                f"Order is filled but its fills total {total} of {order.quantity}.",
                {"filled_quantity": total, "order_quantity": order.quantity},
            )

    if not created:
        return 0

    by_account: dict = {}
    by_link: dict = {}
    for anomaly, order in created:
        entry = by_account.setdefault(
            order.account_id, {"account": order.account, "anomalies": []}
        )
        entry["anomalies"].append(anomaly)
        if anomaly.source_link_id:
            link_entry = by_link.setdefault(
                anomaly.source_link_id, {"link": order.source_link, "codes": set()}
            )
            link_entry["codes"].add(anomaly.code)
    for entry in by_account.values():
        acct = entry["account"]
        rows = entry["anomalies"]
        codes = sorted({row.code for row in rows})
        raise_alert(
            workspace=acct.workspace,
            kind=Alert.Kind.EXECUTION_ANOMALY,
            summary=f"Paper execution anomalies detected: {', '.join(codes)}"[:200],
            detail="\n".join(f"{row.code}: {row.detail}" for row in rows),
            source_type="paper_account",
            source_id=str(acct.pk),
        )
        record_audit_event(
            workspace=acct.workspace,
            action="paper_account.execution_anomaly",
            actor=None,
            target_type="paper_account",
            target_id=str(acct.pk),
            metadata={"codes": codes, "count": len(rows)},
        )
    for entry in by_link.values():
        link = entry["link"]
        if link is None:
            continue
        _mark_link_auto_paused(
            link,
            f"{EXECUTION_ANOMALY_PAUSE_PREFIX}{', '.join(sorted(entry['codes']))}",
            now,
            replace=True,
        )
    return len(created)


def _fill_order_timeframe(order: PaperOrder) -> str:
    if order.source_link_id:
        return order.source_link.timeframe
    queryset = Candle.objects.filter(instrument=order.instrument)
    if order.source_candle_at is not None:
        queryset = queryset.filter(timestamp=order.source_candle_at)
    timeframe = (
        queryset.order_by("-timestamp")
        .values_list("timeframe", flat=True)
        .first()
    )
    return timeframe or Candle.Timeframe.H1


class RiskBlocked(ValidationError):
    """Validation error carrying the risk decision that blocked an order."""

    def __init__(
        self, errors: dict, *, reasons: list[dict], context: dict, quantity=None, price=None
    ):
        super().__init__(errors)
        self.risk_reasons = reasons
        self.risk_context = context
        self.risk_quantity = quantity
        self.risk_price = price


def _account_risk_evaluation(
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
) -> tuple[dict, dict]:
    """Return account risk-limit errors and the values they were checked against."""
    from apps.risk import account_risk_limit_errors

    current = held_quantity(account, instrument)
    daily_loss = (
        _daily_loss(account) if account.daily_loss_limit is not None else Decimal("0")
    )
    daily_loss_reached = (
        account.daily_loss_limit is not None and daily_loss >= account.daily_loss_limit
    )
    drawdown = account_drawdown(account)
    drawdown_reached = drawdown["limit_reached"]
    errors = account_risk_limit_errors(
        account=account,
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=current,
        daily_loss_reached=daily_loss_reached,
        drawdown_reached=drawdown_reached,
    )
    context = {
        "current_quantity": current,
        "daily_loss": daily_loss,
        "daily_loss_reached": daily_loss_reached,
        "peak_equity": drawdown["peak_equity"],
        "drawdown_pct": drawdown["drawdown_pct"],
        "drawdown_limit_reached": drawdown_reached,
        "limits": {
            "max_order_value": account.max_order_value,
            "max_position_value": account.max_position_value,
            "daily_loss_limit": account.daily_loss_limit,
            "max_drawdown_pct": account.max_drawdown_pct,
        },
    }
    return errors, context


def _link_risk_evaluation(
    source_link: PaperStrategyLink,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
) -> tuple[dict, dict]:
    """Return strategy-link risk-limit errors and the limits checked."""
    from apps.risk import strategy_link_risk_limit_errors

    errors = strategy_link_risk_limit_errors(
        max_order_value=source_link.max_order_value,
        max_position_value=source_link.max_position_value,
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=held_quantity(account, instrument),
    )
    context = {
        "limits": {
            "max_order_value": source_link.max_order_value,
            "max_position_value": source_link.max_position_value,
        },
    }
    return errors, context


def _workspace_exposure_inputs(workspace_id):
    """Return signed quantities by account/instrument and link/instrument."""
    quantities_ai: dict = {}
    quantities_li: dict = {}
    instrument_ids: set = set()
    fills = (
        PaperFill.objects.filter(order__account__workspace_id=workspace_id)
        .select_related("order")
        .order_by("filled_at", "id")
    )
    for fill in fills:
        order = fill.order
        instrument_ids.add(order.instrument_id)
        signed = fill.quantity if order.side == PaperOrder.Side.BUY else -fill.quantity
        key = (order.account_id, order.instrument_id)
        quantities_ai[key] = quantities_ai.get(key, Decimal("0")) + signed
        if order.source_link_id:
            link_key = (order.source_link_id, order.instrument_id)
            quantities_li[link_key] = quantities_li.get(link_key, Decimal("0")) + signed
    prices = {}
    if instrument_ids:
        candles = (
            Candle.objects.filter(instrument_id__in=instrument_ids)
            .order_by("instrument_id", "-timestamp", "-id")
            .only("instrument_id", "close")
        )
        seen: set = set()
        for candle in candles:
            if candle.instrument_id in seen:
                continue
            seen.add(candle.instrument_id)
            prices[candle.instrument_id] = candle.close
    return quantities_ai, quantities_li, prices


def _exposure_totals(
    quantities_ai: dict,
    quantities_li: dict,
    prices: dict,
    *,
    target_key=None,
    target_price: Decimal | None = None,
    target_link_key=None,
    delta: Decimal = Decimal("0"),
):
    """Value positions and apply one hypothetical order delta."""
    values_ai = {
        key: quantity * prices.get(key[1], Decimal("0"))
        for key, quantity in quantities_ai.items()
    }
    if target_key is not None:
        values_ai[target_key] = values_ai.get(target_key, Decimal("0")) + delta * target_price
    values_li = {
        key: quantity * prices.get(key[1], Decimal("0"))
        for key, quantity in quantities_li.items()
    }
    if target_link_key is not None:
        values_li[target_link_key] = (
            values_li.get(target_link_key, Decimal("0")) + delta * target_price
        )

    gross = sum((abs(value) for value in values_ai.values()), Decimal("0"))
    net = sum(values_ai.values(), Decimal("0"))
    by_instrument: dict = {}
    by_account: dict = {}
    for (account_id, instrument_id), value in values_ai.items():
        by_instrument[instrument_id] = by_instrument.get(
            instrument_id, Decimal("0")
        ) + abs(value)
        by_account[account_id] = by_account.get(account_id, Decimal("0")) + abs(value)
    by_link: dict = {}
    for (link_id, _instrument_id), value in values_li.items():
        by_link[link_id] = by_link.get(link_id, Decimal("0")) + abs(value)
    return {
        "gross": _money(gross),
        "net": _money(net),
        "by_instrument": {key: _money(value) for key, value in by_instrument.items()},
        "by_account": {key: _money(value) for key, value in by_account.items()},
        "by_link": {key: _money(value) for key, value in by_link.items()},
    }


def _portfolio_limit_evaluation(
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    *,
    source_link: PaperStrategyLink | None = None,
) -> tuple[dict, dict | None]:
    """Return workspace limit errors and a snapshot; no snapshot means no limits."""
    limits = WorkspacePortfolioLimits.objects.filter(workspace_id=account.workspace_id).first()
    if limits is None or not any(
        getattr(limits, field) is not None for field in PORTFOLIO_LIMIT_FIELDS
    ):
        return {}, None
    limit_snapshot = {
        field: getattr(limits, field) for field in PORTFOLIO_LIMIT_FIELDS
    }
    quantities_ai, quantities_li, prices = _workspace_exposure_inputs(account.workspace_id)
    prices = dict(prices)
    prices[instrument.id] = price
    target_key = (account.id, instrument.id)
    old_quantity = quantities_ai.get(target_key, Decimal("0"))
    delta = quantity if side == PaperOrder.Side.BUY else -quantity
    new_quantity = old_quantity + delta
    # Position, allocation and exposure limits only block orders that increase
    # risk. Orders that reduce or close a position always pass.
    if abs(new_quantity) <= abs(old_quantity):
        return {}, {"risk_reducing": True, "limits": limit_snapshot}

    target_link_key = None
    if source_link is not None:
        target_link_key = (source_link.id, instrument.id)
    after = _exposure_totals(
        quantities_ai,
        quantities_li,
        prices,
        target_key=target_key,
        target_price=price,
        target_link_key=target_link_key,
        delta=delta,
    )
    errors = {}
    if limits.max_gross_exposure is not None and after["gross"] > limits.max_gross_exposure:
        errors["portfolio_gross"] = (
            "Order would exceed the workspace gross exposure limit."
        )
    if limits.max_net_exposure is not None and abs(after["net"]) > limits.max_net_exposure:
        errors["portfolio_net"] = "Order would exceed the workspace net exposure limit."
    if (
        limits.max_instrument_exposure is not None
        and after["by_instrument"].get(instrument.id, Decimal("0"))
        > limits.max_instrument_exposure
    ):
        errors["portfolio_instrument"] = (
            "Order would exceed the workspace instrument exposure limit."
        )
    if (
        limits.max_account_exposure is not None
        and after["by_account"].get(account.id, Decimal("0")) > limits.max_account_exposure
    ):
        errors["portfolio_account"] = (
            "Order would exceed the workspace account allocation limit."
        )
    if (
        source_link is not None
        and limits.max_link_exposure is not None
        and after["by_link"].get(source_link.id, Decimal("0")) > limits.max_link_exposure
    ):
        errors["portfolio_link"] = "Order would exceed the workspace link allocation limit."
    workspace_loss = None
    if limits.max_daily_loss is not None:
        workspace_loss = sum(
            (_daily_loss(item) for item in PaperAccount.objects.filter(workspace_id=account.workspace_id)),
            Decimal("0"),
        )
        if workspace_loss >= limits.max_daily_loss:
            errors["portfolio_daily_loss"] = (
                "Workspace daily loss limit reached. New risk is blocked until the next UTC day."
            )
    context = {
        "limits": limit_snapshot,
        "gross": after["gross"],
        "net": after["net"],
        "instrument_exposure": after["by_instrument"].get(instrument.id, Decimal("0")),
        "account_exposure": after["by_account"].get(account.id, Decimal("0")),
        "workspace_daily_loss": workspace_loss,
    }
    if source_link is not None:
        context["link_exposure"] = after["by_link"].get(source_link.id, Decimal("0"))
    return errors, context


def _evaluate_order_risk(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    source_link: PaperStrategyLink | None = None,
) -> tuple[dict, list[dict], dict]:
    """Evaluate account, strategy-link and workspace limits for one order."""
    errors: dict[str, str] = {}
    reasons: list[dict] = []
    context: dict = {}

    def collect(scope: str, scope_errors: dict, snapshot: dict | None) -> None:
        for code, message in (scope_errors or {}).items():
            reasons.append({"scope": scope, "code": code, "message": message})
            errors.setdefault(code, message)
        if snapshot is not None:
            context[scope] = snapshot

    account_errors, account_snapshot = _account_risk_evaluation(
        account, instrument, side, quantity, price
    )
    collect("account", account_errors, account_snapshot)
    if source_link is not None:
        link_errors, link_snapshot = _link_risk_evaluation(
            source_link, account, instrument, side, quantity, price
        )
        collect("strategy_link", link_errors, link_snapshot)
    portfolio_errors, portfolio_snapshot = _portfolio_limit_evaluation(
        account,
        instrument,
        side,
        quantity,
        price,
        source_link=source_link,
    )
    collect("portfolio", portfolio_errors, portfolio_snapshot)
    return errors, reasons, context


def _enforce_order_risk(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    order_type: str,
    source_link: PaperStrategyLink | None = None,
    actor=None,
    correlation_id=None,
) -> PaperRiskDecision:
    """Evaluate limits at placement, append the decision and block on errors."""
    errors, reasons, context = _evaluate_order_risk(
        account=account,
        instrument=instrument,
        side=side,
        quantity=quantity,
        price=price,
        source_link=source_link,
    )
    decision = record_risk_decision(
        account=account,
        instrument=instrument,
        source_link=source_link,
        order=None,
        stage=PaperRiskDecision.Stage.PLACEMENT,
        outcome=(
            PaperRiskDecision.Outcome.BLOCKED
            if errors
            else PaperRiskDecision.Outcome.ALLOWED
        ),
        reasons=reasons,
        context=context,
        side=side,
        order_type=order_type,
        quantity=quantity,
        price=price,
        actor=actor,
        correlation_id=correlation_id,
    )
    if errors:
        raise RiskBlocked(errors, reasons=reasons, context=context)
    return decision


def _enforce_fill_risk(order: PaperOrder, quantity: Decimal, price: Decimal) -> None:
    """Evaluate limits before a fill and append the decision when allowed.

    A blocked fill raises ``RiskBlocked`` without writing a row, so the caller
    can record it once it knows whether the order rejection commits.
    """
    errors, reasons, context = _evaluate_order_risk(
        account=order.account,
        instrument=order.instrument,
        side=order.side,
        quantity=quantity,
        price=price,
        source_link=order.source_link,
    )
    if errors:
        raise RiskBlocked(
            errors,
            reasons=reasons,
            context=context,
            quantity=quantity,
            price=price,
        )
    record_risk_decision(
        account=order.account,
        instrument=order.instrument,
        source_link=order.source_link,
        order=order,
        stage=PaperRiskDecision.Stage.FILL,
        outcome=PaperRiskDecision.Outcome.ALLOWED,
        reasons=[],
        context=context,
        side=order.side,
        order_type=order.order_type,
        quantity=quantity,
        price=price,
        actor=order.created_by,
    )


def _record_blocked_fill(exc: RiskBlocked, order: PaperOrder) -> PaperRiskDecision:
    """Append the blocked fill-stage decision carried by ``exc``."""
    return record_risk_decision(
        account=order.account,
        instrument=order.instrument,
        source_link=order.source_link,
        order=order,
        stage=PaperRiskDecision.Stage.FILL,
        outcome=PaperRiskDecision.Outcome.BLOCKED,
        reasons=exc.risk_reasons,
        context=exc.risk_context,
        side=order.side,
        order_type=order.order_type,
        quantity=(
            exc.risk_quantity if exc.risk_quantity is not None else order.quantity
        ),
        price=exc.risk_price,
        actor=order.created_by,
    )


def portfolio_snapshot(workspace: Workspace) -> dict:
    """Return workspace limits and current exposures for the API."""
    limits = WorkspacePortfolioLimits.objects.filter(workspace=workspace).first()
    quantities_ai, quantities_li, prices = _workspace_exposure_inputs(workspace.id)
    totals = _exposure_totals(quantities_ai, quantities_li, prices)
    instruments = {
        item.id: item for item in Instrument.objects.filter(pk__in=totals["by_instrument"])
    }
    accounts = {
        item.id: item
        for item in PaperAccount.objects.filter(pk__in=totals["by_account"])
    }
    links = {
        item.id: item
        for item in PaperStrategyLink.objects.filter(pk__in=totals["by_link"]).select_related(
            "strategy_version__strategy", "instrument"
        )
    }
    return {
        "limits": {
            field: (
                format(getattr(limits, field), "f")
                if limits is not None and getattr(limits, field) is not None
                else None
            )
            for field in PORTFOLIO_LIMIT_FIELDS
        },
        "exposure": {
            "gross": format(totals["gross"], "f"),
            "net": format(totals["net"], "f"),
            "instruments": [
                {
                    "instrument_id": str(instrument_id),
                    "symbol": instruments[instrument_id].symbol
                    if instrument_id in instruments
                    else "",
                    "exposure": format(value, "f"),
                }
                for instrument_id, value in sorted(
                    totals["by_instrument"].items(), key=lambda item: str(item[0])
                )
            ],
            "accounts": [
                {
                    "account_id": str(account_id),
                    "name": accounts[account_id].name if account_id in accounts else "",
                    "exposure": format(value, "f"),
                }
                for account_id, value in sorted(
                    totals["by_account"].items(), key=lambda item: str(item[0])
                )
            ],
            "links": [
                {
                    "link_id": str(link_id),
                    "strategy_name": links[link_id].strategy_version.strategy.name
                    if link_id in links
                    else "",
                    "instrument_symbol": links[link_id].instrument.symbol
                    if link_id in links
                    else "",
                    "exposure": format(value, "f"),
                }
                for link_id, value in sorted(
                    totals["by_link"].items(), key=lambda item: str(item[0])
                )
            ],
        },
    }


def _exposure_view(totals: dict) -> dict:
    instruments = {
        item.id: item
        for item in Instrument.objects.filter(pk__in=totals["by_instrument"])
    }
    accounts = {
        item.id: item
        for item in PaperAccount.objects.filter(pk__in=totals["by_account"])
    }
    links = {
        item.id: item
        for item in PaperStrategyLink.objects.filter(pk__in=totals["by_link"]).select_related(
            "strategy_version__strategy", "instrument"
        )
    }
    return {
        "gross": _format_money(Decimal(totals["gross"])),
        "net": _format_money(Decimal(totals["net"])),
        "instruments": [
            {
                "instrument_id": str(instrument_id),
                "symbol": instruments[instrument_id].symbol
                if instrument_id in instruments
                else "",
                "exposure": _format_money(Decimal(totals["by_instrument"][instrument_id])),
            }
            for instrument_id in sorted(totals["by_instrument"], key=str)
        ],
        "accounts": [
            {
                "account_id": str(account_id),
                "name": accounts[account_id].name if account_id in accounts else "",
                "exposure": _format_money(Decimal(totals["by_account"][account_id])),
            }
            for account_id in sorted(totals["by_account"], key=str)
        ],
        "links": [
            {
                "link_id": str(link_id),
                "strategy_name": links[link_id].strategy_version.strategy.name
                if link_id in links
                else "",
                "instrument_symbol": links[link_id].instrument.symbol
                if link_id in links
                else "",
                "exposure": _format_money(Decimal(totals["by_link"][link_id])),
            }
            for link_id in sorted(totals["by_link"], key=str)
        ],
    }


def _rebalance_breaches(workspace: Workspace, limits, totals: dict, accounts) -> list[dict]:
    if limits is None:
        return []
    breaches = []
    gross = Decimal(totals["gross"])
    net = abs(Decimal(totals["net"]))
    if limits.max_gross_exposure is not None and gross > limits.max_gross_exposure:
        breaches.append(
            {
                "limit": "max_gross_exposure",
                "code": "portfolio_gross",
                "value": _format_money(gross),
                "limit_value": _format_money(limits.max_gross_exposure),
            }
        )
    if limits.max_net_exposure is not None and net > limits.max_net_exposure:
        breaches.append(
            {
                "limit": "max_net_exposure",
                "code": "portfolio_net",
                "value": _format_money(net),
                "limit_value": _format_money(limits.max_net_exposure),
            }
        )
    if limits.max_instrument_exposure is not None:
        worst_id, worst_value = None, Decimal("0")
        for instrument_id, value in totals["by_instrument"].items():
            amount = Decimal(value)
            if amount > worst_value:
                worst_id, worst_value = instrument_id, amount
        if worst_value > limits.max_instrument_exposure:
            instrument = Instrument.objects.filter(pk=worst_id).first()
            breaches.append(
                {
                    "limit": "max_instrument_exposure",
                    "code": "portfolio_instrument",
                    "instrument_id": str(worst_id) if worst_id else None,
                    "symbol": instrument.symbol if instrument else "",
                    "value": _format_money(worst_value),
                    "limit_value": _format_money(limits.max_instrument_exposure),
                }
            )
    if limits.max_account_exposure is not None:
        worst_id, worst_value = None, Decimal("0")
        for account_id, value in totals["by_account"].items():
            amount = Decimal(value)
            if amount > worst_value:
                worst_id, worst_value = account_id, amount
        if worst_value > limits.max_account_exposure:
            bonuses = {account.id: account.name for account in accounts}
            breaches.append(
                {
                    "limit": "max_account_exposure",
                    "code": "portfolio_account",
                    "account_id": str(worst_id) if worst_id else None,
                    "name": bonuses.get(worst_id, ""),
                    "value": _format_money(worst_value),
                    "limit_value": _format_money(limits.max_account_exposure),
                }
            )
    if limits.max_link_exposure is not None:
        worst_id, worst_value = None, Decimal("0")
        for link_id, value in totals["by_link"].items():
            amount = Decimal(value)
            if amount > worst_value:
                worst_id, worst_value = link_id, amount
        if worst_value > limits.max_link_exposure:
            breaches.append(
                {
                    "limit": "max_link_exposure",
                    "code": "portfolio_link",
                    "link_id": str(worst_id) if worst_id else None,
                    "value": _format_money(worst_value),
                    "limit_value": _format_money(limits.max_link_exposure),
                }
            )
    if limits.max_daily_loss is not None:
        workspace_loss = sum(
            (_daily_loss(item) for item in accounts), Decimal("0")
        )
        if workspace_loss >= limits.max_daily_loss:
            breaches.append(
                {
                    "limit": "max_daily_loss",
                    "code": "portfolio_daily_loss",
                    "value": _format_money(workspace_loss),
                    "limit_value": _format_money(limits.max_daily_loss),
                }
            )
    return breaches


def _format_money(value: Decimal) -> str:
    return format(Decimal(value).quantize(MONEY_QUANT), "f")


def simulate_rebalance(*, workspace: Workspace, targets: list[dict]) -> dict:
    """Simulate target weights and report exposures and risk-limit breaches.

    No orders are placed. The current exposure helpers value the hypothetical
    portfolio after the rebalance deltas.
    """
    if not targets:
        raise ValidationError({"targets": "Provide at least one target weight."})
    instrument_ids = [target["instrument_id"] for target in targets]
    instruments = {item.id: item for item in Instrument.objects.filter(pk__in=instrument_ids)}
    missing = [str(item) for item in instrument_ids if item not in instruments]
    if missing:
        raise ValidationError({"targets": f"Unknown instrument: {missing[0]}."})
    accounts = list(
        PaperAccount.objects.filter(workspace=workspace).order_by("created_at", "id")
    )
    if not accounts:
        raise ValidationError(
            {"accounts": "Create a paper account before you simulate a rebalance."}
        )
    account_by_id = {account.id: account for account in accounts}
    quantities_ai, quantities_li, prices = _workspace_exposure_inputs(workspace.id)
    prices = dict(prices)
    for target in targets:
        instrument = instruments[target["instrument_id"]]
        account_id = target.get("account_id")
        if account_id is not None and account_id not in account_by_id:
            raise ValidationError(
                {"account_id": "The paper account does not belong to this workspace."}
            )
        price = prices.get(instrument.id)
        if price is None:
            price = latest_price(instrument)
        if price is None or price <= 0:
            raise ValidationError(
                {"targets": f"No market price is available for {instrument.symbol}."}
            )
        prices[instrument.id] = price
    current_by_instrument: dict = {}
    for (_account_id, instrument_id), quantity in quantities_ai.items():
        current_by_instrument[instrument_id] = (
            current_by_instrument.get(instrument_id, Decimal("0")) + quantity
        )
    cash = sum((account.cash for account in accounts), Decimal("0"))
    positions_value = sum(
        (
            quantity * prices.get(instrument_id, Decimal("0"))
            for instrument_id, quantity in current_by_instrument.items()
        ),
        Decimal("0"),
    )
    equity = cash + positions_value
    if equity <= 0:
        raise ValidationError(
            {"accounts": "Workspace equity must be greater than zero to simulate a rebalance."}
        )
    current_totals = _exposure_totals(quantities_ai, quantities_li, prices)
    simulated_ai = dict(quantities_ai)
    trades = []
    for target in targets:
        instrument = instruments[target["instrument_id"]]
        price = prices[instrument.id]
        current_quantity = current_by_instrument.get(instrument.id, Decimal("0"))
        target_quantity = (
            (target["target_weight"] * equity / price).quantize(QUANTITY_QUANT)
            if price > 0
            else Decimal("0")
        )
        delta = Decimal(
            str(rebalance_deltas([current_quantity], [target_quantity])[0])
        ).quantize(QUANTITY_QUANT)
        account = None
        if delta != 0:
            requested_account = target.get("account_id")
            if requested_account is not None:
                account = account_by_id[requested_account]
            else:
                best_quantity = Decimal("-1")
                for candidate in accounts:
                    held = quantities_ai.get((candidate.id, instrument.id), Decimal("0"))
                    if abs(held) > best_quantity:
                        best_quantity = abs(held)
                        account = candidate
                account = account or accounts[0]
            key = (account.id, instrument.id)
            simulated_ai[key] = simulated_ai.get(key, Decimal("0")) + delta
        trades.append(
            {
                "instrument_id": str(instrument.id),
                "symbol": instrument.symbol,
                "account_id": str(account.id) if account else None,
                "target_weight": format(target["target_weight"], "f"),
                "current_quantity": format(current_quantity, "f"),
                "target_quantity": format(target_quantity, "f"),
                "delta_quantity": format(delta, "f"),
                "side": "buy" if delta > 0 else "sell" if delta < 0 else "none",
                "price": _format_money(price),
                "notional": _format_money(abs(delta) * price),
            }
        )
    simulated_totals = _exposure_totals(simulated_ai, quantities_li, prices)
    limits = WorkspacePortfolioLimits.objects.filter(workspace=workspace).first()
    breaches = _rebalance_breaches(workspace, limits, simulated_totals, accounts)
    return {
        "equity": _format_money(equity),
        "cash": _format_money(cash),
        "cash_weight": format(Decimal("1") - sum(
            (target["target_weight"] for target in targets), Decimal("0")
        ), "f"),
        "current": _exposure_view(current_totals),
        "simulated": _exposure_view(simulated_totals),
        "trades": trades,
        "breaches": breaches,
        "within_limits": len(breaches) == 0,
        "limits": {
            field: (
                _format_money(getattr(limits, field))
                if limits is not None and getattr(limits, field) is not None
                else None
            )
            for field in PORTFOLIO_LIMIT_FIELDS
        },
    }


def held_quantity(account: PaperAccount, instrument: Instrument) -> Decimal:
    """Return the signed net quantity for ``instrument``.

    Positive means long and negative means short.
    """
    bought = PaperFill.objects.filter(
        order__account=account,
        order__instrument=instrument,
        order__side=PaperOrder.Side.BUY,
    ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    sold = PaperFill.objects.filter(
        order__account=account,
        order__instrument=instrument,
        order__side=PaperOrder.Side.SELL,
    ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    return bought - sold


def _validate_order_inputs(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity,
    order_type: str,
    limit_price,
    stop_price=None,
) -> tuple[Decimal, Decimal | None, Decimal | None]:
    errors = {}
    if not account.is_active:
        errors["account"] = "This paper account is not active."
    if side not in PaperOrder.Side.values:
        errors["side"] = "Side must be 'buy' or 'sell'."
    if order_type not in PaperOrder.OrderType.values:
        errors["order_type"] = "Order type must be 'market', 'limit' or 'stop'."
    try:
        quantity = Decimal(quantity)
    except Exception:  # noqa: BLE001
        errors["quantity"] = "Quantity must be a number."
        quantity = Decimal("0")
    if quantity <= 0:
        errors["quantity"] = "Quantity must be greater than zero."
    if order_type == PaperOrder.OrderType.LIMIT:
        if limit_price is None or limit_price == "":
            errors["limit_price"] = "Limit orders need a limit price."
            limit_price = None
        else:
            try:
                limit_price = Decimal(limit_price)
            except Exception:  # noqa: BLE001
                errors["limit_price"] = "Limit price must be a number."
                limit_price = None
            else:
                if limit_price <= 0:
                    errors["limit_price"] = "Limit price must be greater than zero."
    elif limit_price not in (None, ""):
        errors["limit_price"] = "Market and stop orders must not have a limit price."
        limit_price = None
    if order_type == PaperOrder.OrderType.STOP:
        if stop_price is None or stop_price == "":
            errors["stop_price"] = "Stop orders need a stop price."
            stop_price = None
        else:
            try:
                stop_price = Decimal(stop_price)
            except Exception:  # noqa: BLE001
                errors["stop_price"] = "Stop price must be a number."
                stop_price = None
            else:
                if stop_price <= 0:
                    errors["stop_price"] = "Stop price must be greater than zero."
    elif stop_price not in (None, ""):
        errors["stop_price"] = "Only stop orders can have a stop price."
        stop_price = None
    if errors:
        raise ValidationError(errors)
    return (
        _quantity(quantity),
        (_money(limit_price) if limit_price is not None else None),
        (_money(stop_price) if stop_price is not None else None),
    )


def _slippage_price(account: PaperAccount, side: str, reference: Decimal) -> Decimal:
    """Apply slippage and spread against the trade direction to a market price."""
    cost_bps = account.slippage_bps + account.spread_bps
    slip = cost_bps / Decimal("10000")
    multiplier = Decimal("1") + slip if side == PaperOrder.Side.BUY else Decimal("1") - slip
    return _money(reference * multiplier)


def _latest_candle(instrument: Instrument):
    return (
        Candle.objects.filter(instrument=instrument)
        .order_by("-timestamp", "-id")
        .first()
    )


def _order_remaining(order: PaperOrder) -> Decimal:
    filled = order.fills.aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    remaining = order.quantity - filled
    return remaining if remaining > 0 else Decimal("0")


def _capped_fill_quantity(account: PaperAccount, instrument: Instrument, remaining: Decimal) -> Decimal:
    pct = account.volume_limit_pct
    if pct is None or pct <= 0:
        return remaining
    candle = _latest_candle(instrument)
    if candle is None or candle.volume <= 0:
        return Decimal("0")
    cap = _quantity(candle.volume * pct / Decimal("100"))
    if cap <= 0:
        return Decimal("0")
    return min(remaining, cap)


def record_equity_snapshot(account: PaperAccount, *, at=None) -> PaperEquitySnapshot:
    """Store or replace the equity snapshot for the UTC day of ``at``."""
    now = at or timezone.now()
    day = now.astimezone(dt_timezone.utc).date()
    account = PaperAccount.objects.get(pk=account.pk)
    snapshot = account_snapshot(account)
    row, _created = PaperEquitySnapshot.objects.update_or_create(
        account=account,
        recorded_for=day,
        defaults={
            "cash": snapshot["cash"],
            "positions_value": snapshot["positions_value"],
            "equity": snapshot["equity"],
        },
    )
    return row


def record_all_equity_snapshots(*, at=None) -> int:
    """Record today's equity snapshot for every active paper account."""
    count = 0
    for account in PaperAccount.objects.filter(is_active=True):
        record_equity_snapshot(account, at=at)
        count += 1
    return count


def _fill_order(
    order: PaperOrder,
    price: Decimal,
    *,
    fill_quantity: Decimal | None = None,
) -> PaperFill:
    """Fill all or part of ``order`` at ``price`` and update cash."""
    account = order.account
    now = timezone.now()
    remaining = _order_remaining(order)
    if remaining <= 0:
        raise ValidationError({"quantity": "This order has no remaining quantity."})
    quantity = remaining if fill_quantity is None else min(remaining, fill_quantity)
    if quantity <= 0:
        raise ValidationError({"volume": "No candle volume is available for this fill."})
    pause_reason = _account_pause_reason(account)
    if pause_reason:
        current = held_quantity(account, order.instrument)
        delta = quantity if order.side == PaperOrder.Side.BUY else -quantity
        if abs(current + delta) > abs(current):
            raise ValidationError({"account": pause_reason})
    quality_error = paper_data_quality_error(
        order.instrument, _fill_order_timeframe(order)
    )
    if quality_error:
        raise ValidationError({"data_quality": quality_error})
    _enforce_fill_risk(order, quantity, price)
    notional = quantity * price
    fee = _money(notional * account.fee_rate)
    if order.side == PaperOrder.Side.BUY:
        total = _money(notional + fee)
        if account.cash < total:
            raise ValidationError({"quantity": "Insufficient cash for this order."})
        cash_delta = -total
    else:
        # Selling can reduce a long, open a short or grow a short.
        cash_delta = _money(notional - fee)
    order.filled_at = now
    fill = PaperFill.objects.create(
        order=order,
        quantity=quantity,
        price=price,
        fee=fee,
        filled_at=now,
    )
    apply_cash_movement(
        account,
        PaperLedgerEntry.EntryType.TRADE,
        cash_delta,
        fee=fee,
        quantity=quantity,
        price=price,
        order=order,
        fill=fill,
        at=now,
    )
    from apps.journal.services import record_event

    record_event(
        event_type="fill.recorded",
        source="paper_trading",
        event_key=f"fill:{fill.id}",
        occurred_at=now,
        correlation_id=order.correlation_id,
        aggregate_type="paper_order",
        aggregate_id=str(order.id),
        workspace_id=account.workspace_id,
        payload={
            "fill_id": str(fill.id),
            "order_id": str(order.id),
            "account_id": str(account.id),
            "instrument_id": str(order.instrument_id),
            "side": order.side,
            "quantity": quantity,
            "price": price,
            "fee": fee,
            "cash_delta": cash_delta,
        },
    )
    new_status = (
        PaperOrder.Status.PARTIALLY_FILLED
        if quantity < remaining
        else PaperOrder.Status.FILLED
    )
    transition_order(
        order,
        new_status,
        fill_quantity=quantity,
        price=price,
        fee=fee,
        at=now,
        extra_update_fields=("filled_at",),
    )
    return fill


def _order_term_decimal(value):
    """Canonical numeric form of one order term for idempotency comparison."""
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (ArithmeticError, TypeError, ValueError):
        return value


def _idempotent_replay_or_conflict(
    existing: PaperOrder,
    *,
    instrument: Instrument,
    side: str,
    order_type: str,
    quantity,
    limit_price,
    stop_price,
    expires_at=None,
) -> PaperOrder:
    """Return the original order for an identical retry, else raise a conflict.

    A client_order_id is an idempotency key: replaying the same order request
    returns the stored order marked ``idempotent_replay``, while reusing the
    key with different order terms is a client error rather than a silent
    replay of an unrelated order.
    """
    instrument_id = getattr(instrument, "pk", instrument)
    same = (
        existing.instrument_id == instrument_id
        and existing.side == side
        and existing.order_type == order_type
        and _order_term_decimal(existing.quantity) == _order_term_decimal(quantity)
        and _order_term_decimal(existing.limit_price)
        == _order_term_decimal(limit_price)
        and _order_term_decimal(existing.stop_price)
        == _order_term_decimal(stop_price)
    )
    if same:
        if expires_at is None:
            same = existing.expires_at is None
        elif isinstance(expires_at, datetime) and not timezone.is_naive(expires_at):
            same = existing.expires_at == expires_at.astimezone(dt_timezone.utc)
        else:
            same = False
    if not same:
        raise ValidationError(
            {
                "client_order_id": (
                    "This client_order_id was already used for a different order."
                )
            }
        )
    existing.idempotent_replay = True
    return existing


def place_order(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity,
    order_type: str = PaperOrder.OrderType.MARKET,
    limit_price=None,
    stop_price=None,
    created_by=None,
    source_link: PaperStrategyLink | None = None,
    source_candle_at=None,
    client_order_id=None,
    correlation_id=None,
    expires_at=None,
) -> PaperOrder:
    """Validate and place a paper order.

    Market orders fill at the latest candle close plus slippage and spread,
    unless the account sets a fill delay. Limit orders fill at their limit
    when the market crosses it. Stop orders trigger when the market crosses
    the stop price. Account volume limits can produce partial fills.

    The order is the OMS-owned record of a proposal; callers cannot set its
    status or fills. A supplied correlation_id links the order (and the fill
    and ledger events it causes) to the decision that proposed it.
    """
    if correlation_id is None:
        correlation_id = uuid.uuid4()
    else:
        try:
            correlation_id = uuid.UUID(str(correlation_id))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValidationError(
                {"correlation_id": "Correlation id must be a UUID."}
            ) from exc
    client_order_id = str(client_order_id or "").strip()
    if len(client_order_id) > 120:
        raise ValidationError({"client_order_id": "Client order id must be 120 characters or less."})
    if client_order_id:
        existing = PaperOrder.objects.filter(
            account=account, client_order_id=client_order_id
        ).first()
        if existing is not None:
            return _idempotent_replay_or_conflict(
                existing,
                instrument=instrument,
                side=side,
                order_type=order_type,
                quantity=quantity,
                limit_price=limit_price,
                stop_price=stop_price,
                expires_at=expires_at,
            )
    if expires_at is not None:
        if not isinstance(expires_at, datetime):
            raise ValidationError({"expires_at": "Order expiry must be a date-time."})
        if timezone.is_naive(expires_at):
            raise ValidationError(
                {"expires_at": "Order expiry must include a timezone."}
            )
        if expires_at <= timezone.now():
            raise ValidationError({"expires_at": "Order expiry must be in the future."})
        expires_at = expires_at.astimezone(dt_timezone.utc)
    quantity, limit_price, stop_price = _validate_order_inputs(
        account=account,
        instrument=instrument,
        side=side,
        quantity=quantity,
        order_type=order_type,
        limit_price=limit_price,
        stop_price=stop_price,
    )
    # Reload so risk limits changed after the caller loaded the account apply.
    account = PaperAccount.objects.get(pk=account.pk)
    pause_reason = _account_pause_reason(account)
    if pause_reason:
        current = held_quantity(account, instrument)
        delta = quantity if side == PaperOrder.Side.BUY else -quantity
        if abs(current + delta) > abs(current):
            raise ValidationError({"account": pause_reason})
    market_price = latest_price(instrument)
    if market_price is None:
        raise ValidationError(
            {"instrument": "No market price is available for this instrument yet."}
        )
    if order_type == PaperOrder.OrderType.LIMIT:
        check_price = limit_price
    elif order_type == PaperOrder.OrderType.STOP:
        check_price = _slippage_price(account, side, stop_price)
    else:
        check_price = _slippage_price(account, side, market_price)
    _enforce_order_risk(
        account=account,
        instrument=instrument,
        side=side,
        quantity=quantity,
        price=check_price,
        order_type=order_type,
        source_link=source_link,
        actor=created_by,
        correlation_id=correlation_id,
    )
    check_workspace_quota(workspace=account.workspace, metric="paper_orders", amount=1)

    failure: ValidationError | None = None
    now = timezone.now()
    not_before = None
    if order_type == PaperOrder.OrderType.MARKET and account.fill_delay_seconds > 0:
        not_before = now + timedelta(seconds=account.fill_delay_seconds)
    try:
        with transaction.atomic():
            Workspace.objects.select_for_update().get(pk=account.workspace_id)
            account = PaperAccount.objects.select_for_update().get(pk=account.pk)
            if client_order_id:
                existing = PaperOrder.objects.filter(
                    account=account, client_order_id=client_order_id
                ).first()
                if existing is not None:
                    return _idempotent_replay_or_conflict(
                        existing,
                        instrument=instrument,
                        side=side,
                        order_type=order_type,
                        quantity=quantity,
                        limit_price=limit_price,
                        stop_price=stop_price,
                        expires_at=expires_at,
                    )
            order = PaperOrder.objects.create(
                account=account,
                client_order_id=client_order_id,
                instrument=instrument,
                side=side,
                order_type=order_type,
                quantity=quantity,
                limit_price=limit_price,
                stop_price=stop_price,
                not_before=not_before,
                expires_at=expires_at,
                status=PaperOrder.Status.PENDING,
                source_link=source_link,
                source_candle_at=source_candle_at,
                correlation_id=correlation_id,
                created_by=created_by,
            )
            open_order_lifecycle(order, at=now)
            action = "paper_order.placed"
            if order_type == PaperOrder.OrderType.MARKET and not_before is None:
                cap = _capped_fill_quantity(account, instrument, quantity)
                _fill_order(order, _slippage_price(account, side, market_price), fill_quantity=cap)
                action = (
                    "paper_order.partially_filled"
                    if order.status == PaperOrder.Status.PARTIALLY_FILLED
                    else "paper_order.filled"
                )
            elif order_type == PaperOrder.OrderType.LIMIT:
                crosses = (
                    side == PaperOrder.Side.BUY and market_price <= limit_price
                ) or (side == PaperOrder.Side.SELL and market_price >= limit_price)
                if crosses:
                    try:
                        # A savepoint keeps the rejected order when the fill fails.
                        with transaction.atomic():
                            cap = _capped_fill_quantity(account, instrument, quantity)
                            _fill_order(order, limit_price, fill_quantity=cap)
                        action = (
                            "paper_order.partially_filled"
                            if order.status == PaperOrder.Status.PARTIALLY_FILLED
                            else "paper_order.filled"
                        )
                    except ValidationError as exc:
                        if isinstance(exc, RiskBlocked):
                            _record_blocked_fill(exc, order)
                        transition_order(
                            order,
                            PaperOrder.Status.REJECTED,
                            reason="Insufficient cash or position at fill time.",
                            at=now,
                        )
                        action = "paper_order.rejected"
                        failure = exc
                        _raise_order_alert(
                            account,
                            order,
                            _first_error_message(exc),
                            "Paper order rejected.",
                        )
            elif order_type == PaperOrder.OrderType.STOP:
                triggered = (
                    side == PaperOrder.Side.BUY and market_price >= stop_price
                ) or (side == PaperOrder.Side.SELL and market_price <= stop_price)
                if triggered:
                    try:
                        with transaction.atomic():
                            cap = _capped_fill_quantity(account, instrument, quantity)
                            _fill_order(
                                order,
                                _slippage_price(account, side, market_price),
                                fill_quantity=cap,
                            )
                        action = (
                            "paper_order.partially_filled"
                            if order.status == PaperOrder.Status.PARTIALLY_FILLED
                            else "paper_order.filled"
                        )
                    except ValidationError as exc:
                        if isinstance(exc, RiskBlocked):
                            _record_blocked_fill(exc, order)
                        transition_order(
                            order,
                            PaperOrder.Status.REJECTED,
                            reason=_first_error_message(exc),
                            at=now,
                        )
                        action = "paper_order.rejected"
                        failure = exc
                        _raise_order_alert(
                            account,
                            order,
                            _first_error_message(exc),
                            "Paper stop order rejected.",
                        )
            record_audit_event(
                workspace=account.workspace,
                action=action,
                actor=created_by,
                target_type="paper_order",
                target_id=str(order.id),
                metadata={"status": order.status},
            )
    except RiskBlocked as exc:
        # The placement rolled back, so record the fill-stage block afterwards.
        _record_blocked_fill(exc, order)
        raise
    if failure is not None:
        raise failure
    increment_workspace_usage(workspace=account.workspace, metric="paper_orders", amount=1)
    order.refresh_from_db()
    return order


def cancel_order(*, account: PaperAccount, order: PaperOrder, actor=None) -> PaperOrder:
    """Cancel an open order, including the unfilled remainder of a partial fill."""
    if order.account_id != account.id:
        raise ValidationError({"order": "Order does not belong to this account."})
    with transaction.atomic():
        locked = PaperOrder.objects.select_for_update().filter(pk=order.pk).first()
        if locked is None:
            raise ValidationError({"order": "Order does not exist."})
        if locked.status not in (
            PaperOrder.Status.PENDING,
            PaperOrder.Status.PARTIALLY_FILLED,
        ):
            raise ValidationError(
                {"status": "Only pending or partially filled orders can be cancelled."}
            )
        transition_order(locked, PaperOrder.Status.CANCELLED)
        record_audit_event(
            workspace=account.workspace,
            action="paper_order.cancelled",
            actor=actor,
            target_type="paper_order",
            target_id=str(locked.id),
            metadata={"status": locked.status},
        )
    return locked


def process_pending_orders(*, account: PaperAccount | None = None) -> int:
    """Try to fill pending, partially filled, delayed and stop orders."""
    queryset = PaperOrder.objects.filter(
        status__in=[PaperOrder.Status.PENDING, PaperOrder.Status.PARTIALLY_FILLED]
    ).select_related("account", "instrument")
    if account is not None:
        queryset = queryset.filter(account=account)
    changed = 0
    now = timezone.now()
    for order in queryset:
        with transaction.atomic():
            Workspace.objects.select_for_update().get(pk=order.account.workspace_id)
            locked_order = (
                PaperOrder.objects.select_for_update()
                .select_related("account", "instrument")
                .filter(
                    pk=order.pk,
                    status__in=[PaperOrder.Status.PENDING, PaperOrder.Status.PARTIALLY_FILLED],
                )
                .first()
            )
            if locked_order is None:
                continue
            locked_account = PaperAccount.objects.select_for_update().get(
                pk=locked_order.account_id
            )
            locked_order.account = locked_account
            if locked_account.archived_at is not None or not locked_account.is_active:
                continue
            if locked_order.expires_at is not None and locked_order.expires_at <= now:
                transition_order(
                    locked_order,
                    PaperOrder.Status.EXPIRED,
                    reason="expires_at",
                    at=now,
                )
                record_audit_event(
                    workspace=locked_account.workspace,
                    action="paper_order.expired",
                    actor=None,
                    target_type="paper_order",
                    target_id=str(locked_order.id),
                    metadata={"status": locked_order.status},
                )
                changed += 1
                continue
            if locked_order.not_before is not None and locked_order.not_before > now:
                continue
            price = latest_price(locked_order.instrument)
            if price is None:
                continue
            fill_price = None
            order_label = "Paper limit order rejected."
            remaining = _order_remaining(locked_order)
            if remaining <= 0:
                transition_order(
                    locked_order,
                    PaperOrder.Status.FILLED,
                    reason="remaining_zero",
                    at=now,
                )
                changed += 1
                continue
            if locked_order.order_type == PaperOrder.OrderType.MARKET:
                fill_price = _slippage_price(locked_account, locked_order.side, price)
                order_label = "Paper market order rejected."
            elif locked_order.order_type == PaperOrder.OrderType.LIMIT:
                crosses = (
                    locked_order.side == PaperOrder.Side.BUY
                    and price <= locked_order.limit_price
                ) or (
                    locked_order.side == PaperOrder.Side.SELL
                    and price >= locked_order.limit_price
                )
                if not crosses:
                    continue
                fill_price = locked_order.limit_price
            elif locked_order.order_type == PaperOrder.OrderType.STOP:
                triggered = (
                    locked_order.side == PaperOrder.Side.BUY
                    and price >= locked_order.stop_price
                ) or (
                    locked_order.side == PaperOrder.Side.SELL
                    and price <= locked_order.stop_price
                )
                if not triggered:
                    continue
                fill_price = _slippage_price(locked_account, locked_order.side, price)
                order_label = "Paper stop order rejected."
            if fill_price is None:
                continue
            action = "paper_order.filled"
            try:
                cap = _capped_fill_quantity(locked_account, locked_order.instrument, remaining)
                _fill_order(locked_order, fill_price, fill_quantity=cap)
                if locked_order.status == PaperOrder.Status.PARTIALLY_FILLED:
                    action = "paper_order.partially_filled"
            except ValidationError as exc:
                if isinstance(exc, RiskBlocked):
                    _record_blocked_fill(exc, locked_order)
                rejection_message = _first_error_message(exc)
                transition_order(
                    locked_order,
                    PaperOrder.Status.REJECTED,
                    reason=rejection_message,
                    at=now,
                )
                action = "paper_order.rejected"
                _raise_order_alert(
                    locked_account,
                    locked_order,
                    rejection_message,
                    order_label,
                )
            record_audit_event(
                workspace=locked_account.workspace,
                action=action,
                actor=None,
                target_type="paper_order",
                target_id=str(locked_order.id),
                metadata={"status": locked_order.status},
            )
            changed += 1
    return changed


def _latest_candle_time(instrument: Instrument, timeframe: str):
    return (
        Candle.objects.filter(instrument=instrument, timeframe=timeframe)
        .order_by("-timestamp")
        .values_list("timestamp", flat=True)
        .first()
    )


def _clean_parameters(parameters) -> dict:
    parameters = {} if parameters is None else parameters
    try:
        return dict(validate_parameters(parameters))
    except StrategyInputError as exc:
        raise ValidationError({"parameters": str(exc)}) from exc


def _validate_link_route(route, broker_connection, workspace_id, strategy_version=None):
    errors = {}
    if route not in dict(PaperStrategyLink.ROUTE_CHOICES):
        errors["route"] = "Route must be paper or broker."
    if route == PaperStrategyLink.ROUTE_BROKER:
        if broker_connection is None:
            errors["broker_connection_id"] = "Choose a broker connection for this route."
        elif broker_connection.workspace_id != workspace_id:
            errors["broker_connection_id"] = "Broker connection must belong to this workspace."
        elif not broker_connection.is_active:
            errors["broker_connection_id"] = "This broker connection is disabled."
        elif broker_connection.mode == "live":
            from django.conf import settings

            from apps.brokers.services import _require_live_approval
            from apps.strategies.services import require_live_version_approval

            if not settings.ALLOW_LIVE_TRADING:
                errors["broker_connection_id"] = "Live trading is disabled on this server."
            else:
                try:
                    _require_live_approval(broker_connection)
                except ValidationError:
                    errors["broker_connection_id"] = (
                        "This live broker connection needs approval by a second workspace member."
                    )
                if strategy_version is not None:
                    try:
                        require_live_version_approval(strategy_version)
                    except ValidationError:
                        errors["strategy_version"] = (
                            "This strategy version needs live approval by a second workspace member."
                        )
    return errors


_UNSET = object()


def create_strategy_link(
    *,
    account: PaperAccount,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    quantity,
    parameters=None,
    route=None,
    broker_connection=None,
    max_order_value=None,
    max_position_value=None,
    created_by=None,
) -> PaperStrategyLink:
    """Link a strategy version to a paper account for automatic trading.

    Set ``route`` to ``broker`` and pass ``broker_connection`` to send the
    target-position orders to a broker account instead of the paper account.
    """
    errors = {}
    route = route or PaperStrategyLink.ROUTE_PAPER
    if strategy_version.strategy.workspace_id != account.workspace_id:
        errors["strategy_version"] = "Strategy version must belong to this workspace."
    if timeframe not in Candle.Timeframe.values:
        errors["timeframe"] = "Unknown timeframe."
    try:
        quantity = Decimal(quantity)
    except Exception:  # noqa: BLE001 - Decimal raises InvalidOperation or TypeError.
        errors["quantity"] = "Quantity must be a number."
        quantity = Decimal("0")
    if quantity <= 0:
        errors["quantity"] = "Quantity must be greater than zero."
    if not account.is_active:
        errors["account"] = "This paper account is not active."
    errors.update(_validate_link_route(route, broker_connection, account.workspace_id, strategy_version))
    if errors:
        raise ValidationError(errors)
    parameters = _clean_parameters(parameters)
    if PaperStrategyLink.objects.filter(
        account=account,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
    ).exists():
        raise ValidationError(
            {"strategy_version": "This strategy version is already linked to the account for this instrument and timeframe."}
        )
    with transaction.atomic():
        link = PaperStrategyLink.objects.create(
            account=account,
            strategy_version=strategy_version,
            instrument=instrument,
            timeframe=timeframe,
            quantity=_quantity(quantity),
            parameters=parameters,
            route=route,
            broker_connection=broker_connection if route == PaperStrategyLink.ROUTE_BROKER else None,
            max_order_value=max_order_value,
            max_position_value=max_position_value,
            last_candle_at=_latest_candle_time(instrument, timeframe),
            created_by=created_by,
        )
        record_audit_event(
            workspace=account.workspace,
            action="paper_strategy_link.created",
            actor=created_by,
            target_type="paper_strategy_link",
            target_id=str(link.id),
            metadata={
                "timeframe": timeframe,
                "instrument": instrument.symbol,
                "route": link.route,
            },
        )
    return link


def update_strategy_link(
    *,
    link: PaperStrategyLink,
    is_active: bool | None = None,
    quantity=None,
    parameters=None,
    route=None,
    broker_connection=None,
    max_order_value=_UNSET,
    max_position_value=_UNSET,
    actor=None,
) -> PaperStrategyLink:
    """Change the active flag, order size, parameters or route of a link."""
    changes = {}
    if route is not None or broker_connection is not None:
        next_route = route or link.route
        next_connection = (
            broker_connection if broker_connection is not None else link.broker_connection
        )
        route_errors = _validate_link_route(
            next_route, next_connection, link.account.workspace_id, link.strategy_version
        )
        if route_errors:
            raise ValidationError(route_errors)
        changes["route"] = next_route
        changes["broker_connection"] = (
            next_connection if next_route == PaperStrategyLink.ROUTE_BROKER else None
        )
    if is_active is not None:
        changes["is_active"] = bool(is_active)
    if quantity is not None:
        try:
            value = Decimal(quantity)
        except Exception:  # noqa: BLE001
            raise ValidationError({"quantity": "Quantity must be a number."}) from None
        if value <= 0:
            raise ValidationError({"quantity": "Quantity must be greater than zero."})
        changes["quantity"] = _quantity(value)
    if parameters is not None:
        changes["parameters"] = _clean_parameters(parameters)
    if max_order_value is not _UNSET:
        changes["max_order_value"] = max_order_value
    if max_position_value is not _UNSET:
        changes["max_position_value"] = max_position_value
    with transaction.atomic():
        locked = PaperStrategyLink.objects.select_for_update().get(pk=link.pk)
        was_auto_paused = locked.auto_paused
        resuming = changes.get("is_active") is True and (
            not locked.is_active or locked.auto_paused
        )
        for field, value in changes.items():
            setattr(locked, field, value)
        update_fields = [*changes, "updated_at"]
        if resuming:
            # Start again from the newest stored candle; do not trade while paused.
            locked.last_candle_at = _latest_candle_time(locked.instrument, locked.timeframe)
            locked.processing_candle_at = None
            locked.processing_started_at = None
            locked.retry_count = 0
            locked.last_error = ""
            locked.auto_paused = False
            locked.auto_pause_reason = ""
            locked.auto_paused_at = None
            update_fields.extend(
                [
                    "last_candle_at",
                    "processing_candle_at",
                    "processing_started_at",
                    "retry_count",
                    "last_error",
                    "auto_paused",
                    "auto_pause_reason",
                    "auto_paused_at",
                ]
            )
        if changes:
            locked.save(update_fields=update_fields)
            record_audit_event(
                workspace=locked.account.workspace,
                action="paper_strategy_link.updated",
                actor=actor,
                target_type="paper_strategy_link",
                target_id=str(locked.id),
                metadata={
                    "is_active": locked.is_active,
                    "fields": sorted(changes),
                    "max_order_value": (
                        None
                        if locked.max_order_value is None
                        else format(locked.max_order_value, "f")
                    ),
                    "max_position_value": (
                        None
                        if locked.max_position_value is None
                        else format(locked.max_position_value, "f")
                    ),
                },
            )
            if was_auto_paused and resuming:
                resolve_alerts(
                    workspace=locked.account.workspace,
                    source_type="paper_strategy_link",
                    source_id=str(locked.pk),
                )
    return locked


def delete_strategy_link(*, link: PaperStrategyLink, actor=None) -> None:
    """Remove a link. Existing orders stay in the account."""
    with transaction.atomic():
        workspace = link.account.workspace
        link_id = str(link.id)
        link.delete()
        record_audit_event(
            workspace=workspace,
            action="paper_strategy_link.deleted",
            actor=actor,
            target_type="paper_strategy_link",
            target_id=link_id,
            metadata={},
        )


def _first_error_message(exc: ValidationError) -> str:
    if hasattr(exc, "message_dict"):
        messages = []
        for field_messages in exc.message_dict.values():
            messages.extend(field_messages)
        if messages:
            return str(messages[0])
    return str(exc.messages[0]) if exc.messages else str(exc)


def _alert_kind_for_message(message: str) -> str:
    text = (message or "").lower()
    if "data quality" in text:
        return Alert.Kind.DATA_QUALITY
    if "safety" in text or "paused" in text:
        return Alert.Kind.SAFETY_PAUSE
    if any(
        token in text
        for token in ("limit", "insufficient cash", "exceeds", "maximum")
    ):
        return Alert.Kind.RISK_LIMIT
    return Alert.Kind.LINK_FAILURE


def _raise_order_alert(account: PaperAccount, order: PaperOrder, message: str, summary: str) -> None:
    """Record a risk alert for a rejected order without failing the order flow."""
    try:
        raise_alert(
            workspace=account.workspace,
            kind=Alert.Kind.RISK_LIMIT,
            summary=summary,
            detail=message,
            source_type="paper_order",
            source_id=str(order.id),
        )
    except Exception:  # noqa: BLE001 - alert storage must not fail order processing.
        logger.exception("Could not record alert for paper order %s", order.pk)


def _raise_link_alert(link: PaperStrategyLink, message: str) -> None:
    """Record an open alert for a link failure without breaking trading."""
    try:
        raise_alert(
            workspace=link.account.workspace,
            kind=_alert_kind_for_message(message),
            summary=(message or "Strategy link failed.")[:200],
            detail=(
                f"Strategy link {link.pk} on {link.instrument_id} "
                f"({link.timeframe}): {message}"
            ),
            source_type="paper_strategy_link",
            source_id=str(link.pk),
        )
    except Exception:  # noqa: BLE001 - alert storage must not fail trading.
        logger.exception("Could not record alert for paper strategy link %s", link.pk)


def _finish_link_candle(
    link_id, candle_timestamp, *, signal=None, error=None, update_signal=False
) -> None:
    with transaction.atomic():
        locked = PaperStrategyLink.objects.select_for_update().filter(pk=link_id).first()
        if locked is None:
            return
        fields = {
            "last_candle_at": candle_timestamp,
            "last_error": (error or "")[:200],
            "processing_candle_at": None,
            "processing_started_at": None,
            "retry_count": 0,
            "updated_at": timezone.now(),
        }
        if update_signal:
            fields["last_signal"] = signal
        PaperStrategyLink.objects.filter(pk=link_id).update(**fields)
        if error:
            _raise_link_alert(locked, error)
        else:
            resolve_alerts(
                workspace=locked.account.workspace,
                source_type="paper_strategy_link",
                source_id=str(locked.pk),
            )


def _release_link_error(link_id, candle_timestamp, message: str, mode: str) -> None:
    """Release a claimed bar after a failure.

    ``mode`` is ``retry`` (leave the bar for a later retry), ``attempt``
    (count a transient attempt and skip the bar at the limit) or ``skip``
    (advance past a deterministic failure).
    """
    with transaction.atomic():
        locked = PaperStrategyLink.objects.select_for_update().filter(pk=link_id).first()
        if locked is None or locked.processing_candle_at != candle_timestamp:
            return
        update_fields = [
            "last_error",
            "processing_candle_at",
            "processing_started_at",
            "retry_count",
            "updated_at",
        ]
        locked.last_error = message[:200]
        locked.processing_candle_at = None
        locked.processing_started_at = None
        paused = False
        if mode == "attempt":
            attempts = locked.retry_count + 1
            if attempts >= MAX_CANDLE_ATTEMPTS:
                locked.last_candle_at = candle_timestamp
                locked.retry_count = 0
                paused = True
            else:
                locked.retry_count = attempts
            update_fields.append("last_candle_at")
        elif mode == "skip":
            locked.last_candle_at = candle_timestamp
            locked.retry_count = 0
            update_fields.append("last_candle_at")
        locked.save(update_fields=update_fields)
        if paused:
            _mark_link_auto_paused(
                locked,
                SANDBOX_FAILURE_PAUSE_REASON,
                timezone.now(),
            )
        else:
            _raise_link_alert(locked, message)


def _process_link_candle(link: PaperStrategyLink, candle_timestamp, runner) -> bool:
    """Try to process one candle for one link. Return True when it claimed the bar."""
    now = timezone.now()
    with transaction.atomic():
        locked = (
            PaperStrategyLink.objects.select_for_update()
            .select_related("account", "instrument", "strategy_version")
            .filter(pk=link.pk)
            .first()
        )
        if (
            locked is None
            or not locked.is_active
            or locked.auto_paused
            or not locked.account.is_active
            or _account_pause_reason(locked.account)
        ):
            return False
        if _auto_trading_paused(locked.account.workspace_id):
            return False
        if locked.last_candle_at is not None and candle_timestamp <= locked.last_candle_at:
            return False
        if locked.processing_candle_at is not None:
            started = locked.processing_started_at
            if started is not None and now - started < PROCESSING_STALE_AFTER:
                return False
        if not Candle.objects.filter(
            instrument=locked.instrument,
            timeframe=locked.timeframe,
            timestamp=candle_timestamp,
        ).exists():
            return False
        locked.processing_candle_at = candle_timestamp
        locked.processing_started_at = now
        locked.save(
            update_fields=["processing_candle_at", "processing_started_at", "updated_at"]
        )

    if PaperOrder.objects.filter(
        source_link_id=locked.pk, source_candle_at=candle_timestamp
    ).exists():
        # A previous worker placed the order but stopped before saving the link.
        _finish_link_candle(locked.pk, candle_timestamp)
        return True

    candles = list(
        Candle.objects.filter(
            instrument=locked.instrument,
            timeframe=locked.timeframe,
            timestamp__lte=candle_timestamp,
        )
        .order_by("-timestamp")[:MAX_HISTORY_CANDLES]
    )
    candles.reverse()
    prices = [float(candle.close) for candle in candles]
    try:
        result = run_strategy_version(
            version=locked.strategy_version,
            prices=prices,
            parameters=locked.parameters or None,
            runner=runner,
            trigger="paper",
        )
    except StrategyInputError as exc:
        _release_link_error(locked.pk, candle_timestamp, str(exc), "skip")
        return True
    except StrategyConcurrencyError as exc:
        _release_link_error(locked.pk, candle_timestamp, str(exc), "retry")
        return True
    except (StrategySandboxError, StrategyOutputError) as exc:
        logger.warning("Paper strategy link %s failed: %s", locked.pk, exc)
        _release_link_error(locked.pk, candle_timestamp, SANDBOX_FAILURE_MESSAGE, "attempt")
        return True

    signal = result.signals[-1]
    # Signals are target positions: 1 long, 0 flat, -1 short.
    target = locked.quantity * Decimal(signal)
    error = ""
    held = held_quantity(locked.account, locked.instrument)
    from apps.journal.services import correlation_id_for, record_event

    # One deterministic correlation id per link and candle: retries of the
    # same bar share it, so replay can tie the signal to its order and fills.
    correlation_id = correlation_id_for(
        "paper-link", locked.pk, candle_timestamp.isoformat()
    )
    record_event(
        event_type="strategy.signal",
        source="strategies",
        event_key=f"link:{locked.pk}:candle:{candle_timestamp.isoformat()}",
        occurred_at=candle_timestamp,
        correlation_id=correlation_id,
        aggregate_type="paper_strategy_link",
        aggregate_id=str(locked.pk),
        workspace_id=locked.account.workspace_id,
        payload={
            "link_id": str(locked.pk),
            "account_id": str(locked.account_id),
            "strategy_version_id": str(locked.strategy_version_id),
            "instrument_id": str(locked.instrument_id),
            "timeframe": locked.timeframe,
            "candle_at": candle_timestamp,
            "signal": int(signal),
            "target_quantity": target,
            "held_quantity": held,
            "parameters": locked.parameters or {},
            "route": locked.route,
            "candle_count": len(prices),
            "last_price": prices[-1] if prices else None,
        },
    )
    if locked.route == PaperStrategyLink.ROUTE_BROKER:
        connection = locked.broker_connection
        if connection is None or not connection.is_active:
            error = "Broker connection is missing or disabled."
        else:
            try:
                from django.conf import settings

                if connection.mode == "live" and settings.ALLOW_LIVE_TRADING:
                    from apps.strategies.services import require_live_version_approval

                    require_live_version_approval(locked.strategy_version)
                from apps.brokers.broker_ops import execute_target_position_order

                execute_target_position_order(
                    connection=connection,
                    instrument=locked.instrument,
                    target_quantity=target,
                    actor=locked.created_by,
                    max_order_value=locked.max_order_value,
                    max_position_value=locked.max_position_value,
                )
            except ValidationError as exc:
                error = _first_error_message(exc)[:200]
            except Exception as exc:  # noqa: BLE001 - broker error must not fail the link.
                error = str(exc)[:200]
    else:
        try:
            if target > held:
                place_order(
                    account=locked.account,
                    instrument=locked.instrument,
                    side=PaperOrder.Side.BUY,
                    quantity=target - held,
                    created_by=None,
                    source_link=locked,
                    source_candle_at=candle_timestamp,
                    correlation_id=correlation_id,
                )
            elif target < held:
                place_order(
                    account=locked.account,
                    instrument=locked.instrument,
                    side=PaperOrder.Side.SELL,
                    quantity=held - target,
                    created_by=None,
                    source_link=locked,
                    source_candle_at=candle_timestamp,
                    correlation_id=correlation_id,
                )
        except ValidationError as exc:
            error = _first_error_message(exc)[:200]
        except IntegrityError:
            # Another worker placed the order for this link and candle.
            error = ""
    _finish_link_candle(
        locked.pk, candle_timestamp, signal=signal, error=error, update_signal=True
    )
    return True


def _process_link_candles(
    link: PaperStrategyLink, runner, *, up_to=None, limit=MAX_CATCH_UP_CANDLES
) -> int:
    """Process stored candles after ``last_candle_at`` for one link in order."""
    queryset = Candle.objects.filter(
        instrument_id=link.instrument_id, timeframe=link.timeframe
    )
    if link.last_candle_at is not None:
        queryset = queryset.filter(timestamp__gt=link.last_candle_at)
    if up_to is not None:
        queryset = queryset.filter(timestamp__lte=up_to)
    timestamps = list(
        queryset.order_by("timestamp").values_list("timestamp", flat=True)[:limit]
    )
    processed = 0
    for timestamp in timestamps:
        if _process_link_candle(link, timestamp, runner):
            processed += 1
        link.refresh_from_db(
            fields=[
                "last_candle_at",
                "is_active",
                "auto_paused",
                "processing_candle_at",
                "processing_started_at",
                "retry_count",
                "last_error",
            ]
        )
        # Stop at the first bar that is still pending, paused or retryable.
        if not link.is_active or link.auto_paused or (
            link.last_candle_at is None or link.last_candle_at < timestamp
        ):
            break
    return processed


def process_new_candles(
    *,
    instrument: Instrument,
    timeframe: str,
    timestamps,
    runner: StrategyRunner | None = None,
) -> int:
    """Run active strategy links for new candles and any earlier missed bars.

    Returns the number of link-candle pairs claimed. Each link handles stored
    candles after its ``last_candle_at`` in timestamp order, up to the newest
    timestamp in ``timestamps``. A signal of 1 buys the link quantity. A
    signal of 0 or -1 closes the held position.
    """
    timestamps = sorted({timestamp for timestamp in timestamps if timestamp is not None})
    if not timestamps:
        return 0
    workspace_ids = set(
        PaperStrategyLink.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            is_active=True,
        ).values_list("account__workspace_id", flat=True)
    )
    for workspace_id in workspace_ids:
        workspace = Workspace.objects.filter(pk=workspace_id).first()
        if workspace is not None:
            evaluate_paper_safety_pauses(workspace=workspace)
    links = list(
        PaperStrategyLink.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            is_active=True,
            auto_paused=False,
            account__is_active=True,
            account__auto_paused=False,
            account__trading_paused=False,
        ).select_related("account", "instrument", "strategy_version")
    )
    paused = _paused_workspace_ids()
    links = [link for link in links if link.account.workspace_id not in paused]
    if not links:
        return 0
    if runner is None:
        runner = get_runner()
    up_to = timestamps[-1]
    processed = 0
    for link in links:
        processed += _process_link_candles(link, runner, up_to=up_to)
    return processed


def catch_up_strategy_links(*, runner: StrategyRunner | None = None) -> int:
    """Process candles missed while workers were down or a bar failed."""
    for workspace in Workspace.objects.all():
        evaluate_paper_safety_pauses(workspace=workspace)
    links = list(
        PaperStrategyLink.objects.filter(
            is_active=True,
            auto_paused=False,
            account__is_active=True,
            account__auto_paused=False,
            account__trading_paused=False,
        ).select_related("account", "instrument", "strategy_version")
    )
    paused = _paused_workspace_ids()
    links = [link for link in links if link.account.workspace_id not in paused]
    if not links:
        return 0
    if runner is None:
        runner = get_runner()
    processed = 0
    for link in links:
        processed += _process_link_candles(link, runner)
    return processed


def _positions_for(account: PaperAccount) -> list[dict]:
    fills = (
        PaperFill.objects.filter(order__account=account)
        .select_related("order", "order__instrument")
        .order_by("filled_at", "id")
    )
    state: dict = {}
    for fill in fills:
        instrument = fill.order.instrument
        entry = state.setdefault(
            instrument.id,
            {
                "instrument": instrument,
                "quantity": Decimal("0"),
                "cost_total": Decimal("0"),
            },
        )
        signed = fill.quantity if fill.order.side == PaperOrder.Side.BUY else -fill.quantity
        quantity = entry["quantity"]
        if quantity == 0 or (quantity > 0) == (signed > 0):
            entry["quantity"] = quantity + signed
            entry["cost_total"] += signed * fill.price
        else:
            was_long = quantity > 0
            closed = min(abs(signed), abs(quantity))
            average = entry["cost_total"] / quantity
            direction = Decimal("1") if was_long else Decimal("-1")
            new_quantity = quantity + signed
            if new_quantity == 0:
                entry["cost_total"] = Decimal("0")
            elif (new_quantity > 0) != was_long:
                # The fill flipped the position. The remainder opens at this price.
                entry["cost_total"] = new_quantity * fill.price
            else:
                entry["cost_total"] -= average * closed * direction
            entry["quantity"] = new_quantity

    positions = []
    for entry in state.values():
        quantity = entry["quantity"]
        if quantity == 0:
            continue
        instrument = entry["instrument"]
        market_price = latest_price(instrument)
        average_cost = entry["cost_total"] / quantity
        market_value = quantity * market_price if market_price is not None else None
        unrealized = (
            (market_price - average_cost) * quantity
            if market_price is not None
            else None
        )
        positions.append(
            {
                "instrument_id": instrument.id,
                "symbol": instrument.symbol,
                "exchange": instrument.exchange,
                "quantity": _quantity(entry["quantity"]),
                "average_cost": _money(average_cost),
                "market_price": _money(market_price) if market_price is not None else None,
                "market_value": _money(market_value) if market_value is not None else None,
                "unrealized_pnl": _money(unrealized) if unrealized is not None else None,
            }
        )
    positions.sort(key=lambda item: item["symbol"])
    return positions


def account_snapshot(account: PaperAccount) -> dict:
    """Return cash, positions, equity and values for one account."""
    positions = _positions_for(account)
    positions_value = sum(
        (item["market_value"] for item in positions if item["market_value"] is not None),
        Decimal("0"),
    )
    return {
        "account": account,
        "positions": positions,
        "cash": account.cash,
        "positions_value": _money(positions_value),
        "equity": _money(account.cash + positions_value),
    }


def _unique_account_name(workspace: Workspace, base: str) -> str:
    base = (base or "Paper account")[:100].strip() or "Paper account"
    candidate = base
    index = 2
    while PaperAccount.objects.filter(workspace=workspace, name=candidate).exists():
        candidate = f"{base} {index}"[:120]
        index += 1
    return candidate


def reset_account(*, account: PaperAccount, actor=None) -> PaperAccount:
    """Clear orders, fills, snapshots and pause state; keep linked strategies."""
    with transaction.atomic():
        locked = PaperAccount.objects.select_for_update().get(pk=account.pk)
        PaperLedgerEntry.objects.filter(account=locked).delete()
        PaperOrder.objects.filter(account=locked).delete()
        PaperEquitySnapshot.objects.filter(account=locked).delete()
        links = PaperStrategyLink.objects.select_for_update().filter(account=locked)
        for link in links:
            link.last_signal = None
            link.last_candle_at = _latest_candle_time(link.instrument, link.timeframe)
            link.processing_candle_at = None
            link.processing_started_at = None
            link.retry_count = 0
            link.last_error = ""
            link.auto_paused = False
            link.auto_pause_reason = ""
            link.auto_paused_at = None
            link.last_drift_checked_at = None
            link.last_drift_status = ""
            link.last_drift_return_gap = None
            link.last_drift_drawdown_gap = None
            link.is_active = True
            link.save(
                update_fields=[
                    "last_signal",
                    "last_candle_at",
                    "processing_candle_at",
                    "processing_started_at",
                    "retry_count",
                    "last_error",
                    "auto_paused",
                    "auto_pause_reason",
                    "auto_paused_at",
                    "last_drift_checked_at",
                    "last_drift_status",
                    "last_drift_return_gap",
                    "last_drift_drawdown_gap",
                    "is_active",
                    "updated_at",
                ]
            )
        locked.cash = locked.initial_cash
        locked.peak_equity = locked.initial_cash
        locked.is_active = True
        locked.archived_at = None
        locked.trading_paused = False
        locked.paused_at = None
        locked.paused_by = None
        locked.auto_paused = False
        locked.auto_pause_reason = ""
        locked.auto_paused_at = None
        locked.save(
            update_fields=[
                "cash",
                "peak_equity",
                "is_active",
                "archived_at",
                "trading_paused",
                "paused_at",
                "paused_by",
                "auto_paused",
                "auto_pause_reason",
                "auto_paused_at",
                "updated_at",
            ]
        )
        from apps.journal.services import record_event

        record_event(
            event_type="account.reset",
            source="paper_trading",
            occurred_at=timezone.now(),
            aggregate_type="paper_account",
            aggregate_id=str(locked.id),
            workspace_id=locked.workspace_id,
            payload={
                "account_id": str(locked.id),
                "initial_cash": locked.initial_cash,
            },
        )
        record_initial_deposit(locked, actor=actor)
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.reset",
            actor=actor,
            target_type="paper_account",
            target_id=str(locked.id),
        )
        resolve_alerts(
            workspace=locked.workspace,
            source_type="paper_account",
            source_id=str(locked.pk),
        )
    return locked


def clone_account(
    *, account: PaperAccount, name: str | None = None, actor=None
) -> PaperAccount:
    """Create a new account with the same settings, limits and costs."""
    new_name = _unique_account_name(account.workspace, (name or f"{account.name} copy"))
    cloned = create_account(
        workspace=account.workspace,
        name=new_name,
        initial_cash=account.initial_cash,
        base_currency=account.base_currency,
        fee_rate=account.fee_rate,
        slippage_bps=account.slippage_bps,
        spread_bps=account.spread_bps,
        fill_delay_seconds=account.fill_delay_seconds,
        volume_limit_pct=account.volume_limit_pct,
        max_order_value=account.max_order_value,
        max_position_value=account.max_position_value,
        daily_loss_limit=account.daily_loss_limit,
        max_drawdown_pct=account.max_drawdown_pct,
        created_by=actor,
    )
    record_audit_event(
        workspace=account.workspace,
        action="paper_account.cloned",
        actor=actor,
        target_type="paper_account",
        target_id=str(cloned.id),
        metadata={"source_account_id": str(account.id)},
    )
    return cloned


def set_account_archived(*, account: PaperAccount, archived: bool, actor=None) -> PaperAccount:
    archived = bool(archived)
    now = timezone.now()
    with transaction.atomic():
        locked = PaperAccount.objects.select_for_update().get(pk=account.pk)
        if archived:
            locked.archived_at = now
            locked.is_active = False
            locked.trading_paused = True
            locked.paused_at = now
            locked.paused_by = actor
            PaperStrategyLink.objects.filter(account=locked, is_active=True).update(
                is_active=False, updated_at=now
            )
            update_fields = [
                "archived_at",
                "is_active",
                "trading_paused",
                "paused_at",
                "paused_by",
                "updated_at",
            ]
        else:
            locked.archived_at = None
            locked.is_active = True
            update_fields = ["archived_at", "is_active", "updated_at"]
        locked.save(update_fields=update_fields)
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.archived" if archived else "paper_account.unarchived",
            actor=actor,
            target_type="paper_account",
            target_id=str(locked.id),
        )
    return locked


def adjust_account_cash(
    *, account: PaperAccount, amount, reason: str = "", actor=None
) -> PaperAccount:
    try:
        delta = Decimal(amount)
    except Exception:  # noqa: BLE001
        raise ValidationError({"amount": "Amount must be a number."}) from None
    delta = _money(delta)
    if delta == 0:
        raise ValidationError({"amount": "Amount must not be zero."})
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": "Reason is required for a cash adjustment."})
    with transaction.atomic():
        locked = PaperAccount.objects.select_for_update().get(pk=account.pk)
        old_cash = locked.cash
        apply_cash_movement(
            locked,
            PaperLedgerEntry.EntryType.ADJUSTMENT,
            delta,
            reason=reason,
            actor=actor,
        )
        new_cash = locked.cash
        record_audit_event(
            workspace=locked.workspace,
            action="paper_account.cash_adjusted",
            actor=actor,
            target_type="paper_account",
            target_id=str(locked.id),
            metadata={
                "amount": format(delta, "f"),
                "old_cash": format(old_cash, "f"),
                "new_cash": format(new_cash, "f"),
                "reason": reason[:200],
            },
        )
    return locked


def bulk_paper_control(
    *,
    workspace: Workspace,
    action: str,
    scope: str = "accounts",
    account_ids=None,
    actor=None,
) -> dict:
    """Pause or resume many accounts or strategy links in one request."""
    if action not in ("pause", "resume"):
        raise ValidationError({"action": "Action must be pause or resume."})
    if scope not in ("accounts", "links", "all"):
        raise ValidationError({"scope": "Scope must be accounts, links or all."})
    paused = action == "pause"
    result = {"accounts": 0, "links": 0}
    accounts = PaperAccount.objects.filter(workspace=workspace).exclude(
        archived_at__isnull=False
    )
    if account_ids:
        accounts = accounts.filter(pk__in=account_ids)
    if scope in ("accounts", "all"):
        for account in accounts:
            set_account_trading_paused(account=account, paused=paused, actor=actor)
            result["accounts"] += 1
    if scope in ("links", "all"):
        links = PaperStrategyLink.objects.filter(account__workspace=workspace).exclude(
            account__archived_at__isnull=False
        )
        if account_ids:
            links = links.filter(account_id__in=account_ids)
        for link in links.select_related("instrument", "account"):
            update_strategy_link(link=link, is_active=not paused, actor=actor)
            result["links"] += 1
    record_audit_event(
        workspace=workspace,
        action="paper.bulk_control",
        actor=actor,
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={"action": action, "scope": scope, **result},
    )
    return result


def _timeline_uuid(value):
    """Parse an optional timeline filter id; return None for invalid values."""
    if value is None:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def paper_incident_timeline(
    *,
    workspace: Workspace,
    account_id=None,
    link_id=None,
    limit: int = 100,
) -> list[dict]:
    """Return a merged timeline of paper alerts and related audit events.

    The timeline covers safety, data-quality, link-failure, backtest-drift,
    risk-limit and execution-anomaly alerts. Filtering by account includes
    the account's own alerts, alerts of its strategy links and alerts on its
    orders; filtering by link includes the link's alerts and alerts on orders
    the link placed. Audit events follow the same scope.
    """
    from apps.workspaces.models import AuditLog

    account_uuid = _timeline_uuid(account_id)
    if account_id is not None and account_uuid is None:
        return []
    link_uuid = _timeline_uuid(link_id)
    if link_id is not None and link_uuid is None:
        return []
    link_ids: list = []
    if account_uuid is not None:
        link_ids = list(
            PaperStrategyLink.objects.filter(
                account_id=account_uuid, account__workspace=workspace
            ).values_list("id", flat=True)
        )
    orders_qs = PaperOrder.objects.filter(account__workspace=workspace)
    if account_uuid is not None:
        orders_qs = orders_qs.filter(account_id=account_uuid)
    if link_uuid is not None:
        orders_qs = orders_qs.filter(source_link_id=link_uuid)
    order_ids: list[str] = []
    if account_uuid is not None or link_uuid is not None:
        order_ids = [str(item) for item in orders_qs.values_list("id", flat=True)]

    alerts_qs = Alert.objects.filter(workspace=workspace).filter(
        kind__in=[
            Alert.Kind.SAFETY_PAUSE,
            Alert.Kind.DATA_QUALITY,
            Alert.Kind.LINK_FAILURE,
            Alert.Kind.BACKTEST_DRIFT,
            Alert.Kind.RISK_LIMIT,
            Alert.Kind.EXECUTION_ANOMALY,
        ]
    )
    if account_uuid is not None:
        scope = Q(
            source_type__in=["paper_account", "paper_strategy_link"],
            source_id__in=[str(account_uuid)] + [str(item) for item in link_ids],
        )
        if order_ids:
            scope |= Q(source_type="paper_order", source_id__in=order_ids)
        alerts_qs = alerts_qs.filter(scope)
    if link_uuid is not None:
        scope = Q(source_type="paper_strategy_link", source_id=str(link_uuid))
        if order_ids:
            scope |= Q(source_type="paper_order", source_id__in=order_ids)
        alerts_qs = alerts_qs.filter(scope)
    items = []
    for alert in alerts_qs.order_by("-created_at")[: max(1, int(limit))]:
        items.append(
            {
                "type": "alert",
                "id": str(alert.id),
                "event": alert.kind,
                "summary": alert.summary,
                "status": "resolved" if alert.is_resolved else "open",
                "source_type": alert.source_type,
                "source_id": alert.source_id,
                "created_at": alert.created_at.isoformat(),
                "detail": alert.detail,
            }
        )
    audit_qs = AuditLog.objects.filter(workspace=workspace).filter(
        action__startswith="paper_"
    )
    if account_uuid is not None:
        audit_qs = audit_qs.filter(
            target_type__in=["paper_account", "paper_order", "paper_strategy_link"],
            target_id__in=[str(account_uuid)]
            + [str(item) for item in link_ids]
            + order_ids,
        )
    if link_uuid is not None:
        scope = Q(target_type="paper_strategy_link", target_id=str(link_uuid))
        if order_ids:
            scope |= Q(target_type="paper_order", target_id__in=order_ids)
        audit_qs = audit_qs.filter(scope)
    for event in audit_qs.order_by("-created_at")[: max(1, int(limit))]:
        items.append(
            {
                "type": "audit",
                "id": str(event.id),
                "event": event.action,
                "summary": event.action.replace(".", " "),
                "status": "recorded",
                "source_type": event.target_type,
                "source_id": event.target_id,
                "created_at": event.created_at.isoformat(),
                "detail": event.metadata or {},
            }
        )
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return items[: max(1, min(int(limit), 200))]


def evaluate_paper_drift(*, workspace=None, now=None) -> int:
    """Compare active links with their matching backtest and alert on drift."""
    from .performance import link_performance

    now = now or timezone.now()
    max_return_gap = Decimal(str(getattr(settings, "PAPER_DRIFT_MAX_RETURN_GAP", 0.10)))
    max_drawdown_gap = Decimal(str(getattr(settings, "PAPER_DRIFT_MAX_DRAWDOWN_GAP", 0.10)))
    min_trades = int(getattr(settings, "PAPER_DRIFT_MIN_TRADES", 5))
    auto_pause = bool(getattr(settings, "PAPER_DRIFT_AUTO_PAUSE_ENABLED", True))
    links = PaperStrategyLink.objects.filter(
        is_active=True,
        auto_paused=False,
        account__is_active=True,
        account__archived_at__isnull=True,
    ).select_related("account", "account__workspace", "instrument", "strategy_version__strategy")
    if workspace is not None:
        links = links.filter(account__workspace=workspace)
    triggered = 0
    for link in links:
        data = link_performance(link)
        paper = data["paper"]
        comparison = data["comparison"]
        if not comparison["matched"] or paper["trade_count"] < min_trades:
            link.last_drift_checked_at = now
            link.last_drift_status = "insufficient_data"
            link.save(
                update_fields=["last_drift_checked_at", "last_drift_status", "updated_at"]
            )
            continue
        differences = comparison["differences"] or {}
        return_gap = differences.get("total_return")
        drawdown_gap = differences.get("max_drawdown")
        breached = (
            (return_gap is not None and abs(Decimal(str(return_gap))) > max_return_gap)
            or (drawdown_gap is not None and abs(Decimal(str(drawdown_gap))) > max_drawdown_gap)
        )
        link.last_drift_checked_at = now
        link.last_drift_status = "drift" if breached else "ok"
        link.last_drift_return_gap = (
            Decimal(str(return_gap)).quantize(Decimal("0.00000001"))
            if return_gap is not None
            else None
        )
        link.last_drift_drawdown_gap = (
            Decimal(str(drawdown_gap)).quantize(Decimal("0.00000001"))
            if drawdown_gap is not None
            else None
        )
        link.save(
            update_fields=[
                "last_drift_checked_at",
                "last_drift_status",
                "last_drift_return_gap",
                "last_drift_drawdown_gap",
                "updated_at",
            ]
        )
        if breached:
            triggered += 1
            detail = (
                f"Return difference {return_gap:.4f} and drawdown difference "
                f"{drawdown_gap:.4f} exceed the limits "
                f"({max_return_gap:.4f} return, {max_drawdown_gap:.4f} drawdown)."
            )
            raise_alert(
                workspace=link.account.workspace,
                kind=Alert.Kind.BACKTEST_DRIFT,
                summary=f"Backtest drift on {link.instrument.symbol} {link.timeframe}"[:200],
                detail=detail,
                source_type="paper_strategy_link",
                source_id=str(link.id),
            )
            if auto_pause and not link.auto_paused:
                _mark_link_auto_paused(
                    link,
                    DRIFT_PAUSE_PREFIX + detail[:150],
                    now,
                )
        else:
            resolve_alerts(
                workspace=link.account.workspace,
                source_type="paper_strategy_link",
                source_id=str(link.id),
                kind=Alert.Kind.BACKTEST_DRIFT,
            )
            if auto_pause and link.auto_paused and (
                link.auto_pause_reason or ""
            ).startswith(DRIFT_PAUSE_PREFIX):
                link.auto_paused = False
                link.auto_pause_reason = ""
                link.auto_paused_at = None
                link.last_error = ""
                link.save(
                    update_fields=[
                        "auto_paused",
                        "auto_pause_reason",
                        "auto_paused_at",
                        "last_error",
                        "updated_at",
                    ]
                )
    return triggered


def portfolio_risk_summary(
    account: PaperAccount,
    *,
    confidence: Decimal = Decimal("0.95"),
    shock_pct: Decimal = Decimal("-0.10"),
) -> dict:
    """Return a small portfolio risk summary for ``account``.

    Phase 1 scope: historical value-at-risk from daily equity snapshots and a
    single uniform price-shock stress scenario. VaR is the loss at the
    (1 - confidence) quantile of daily returns; ``None`` when there are fewer
    than two snapshots. The stress scenario revalues every position at
    (1 + shock_pct) of its current market price.
    """
    snapshot = account_snapshot(account)
    equity = Decimal(str(snapshot["equity"]))
    cash = Decimal(str(snapshot["cash"]))
    positions_value = Decimal(str(snapshot["positions_value"]))

    # Historical VaR from daily equity snapshots.
    snapshots = list(account.equity_snapshots.order_by("recorded_for"))
    returns = []
    for previous, current in zip(snapshots, snapshots[1:]):
        prev_equity = Decimal(str(previous.equity))
        if prev_equity == 0:
            continue
        returns.append((Decimal(str(current.equity)) - prev_equity) / prev_equity)
    var = None
    if returns:
        returns_sorted = sorted(returns)
        index = int((Decimal("1") - confidence) * len(returns_sorted))
        index = max(0, min(index, len(returns_sorted) - 1))
        quantile_return = returns_sorted[index]
        var = -(quantile_return * equity)

    # Uniform price-shock stress scenario.
    stressed_positions_value = positions_value * (Decimal("1") + shock_pct)
    stressed_equity = cash + stressed_positions_value
    stress_loss = equity - stressed_equity

    return {
        "account_id": str(account.id),
        "equity": _money(equity),
        "cash": _money(cash),
        "positions_value": _money(positions_value),
        "confidence": str(confidence),
        "var": _money(var) if var is not None else None,
        "var_returns_used": len(returns),
        "shock_pct": str(shock_pct),
        "stressed_equity": _money(stressed_equity),
        "stress_loss": _money(stress_loss),
    }


def workspace_portfolio_risk(
    workspace,
    *,
    confidence: Decimal = Decimal("0.95"),
    shock_pct: Decimal = Decimal("-0.10"),
) -> dict:
    """Aggregate VaR and stress results across all paper accounts in a workspace."""
    accounts = PaperAccount.objects.filter(workspace=workspace, is_active=True)
    per_account = []
    total_equity = Decimal("0")
    total_cash = Decimal("0")
    total_positions_value = Decimal("0")
    total_var = Decimal("0")
    total_stress_loss = Decimal("0")
    has_var = False
    for account in accounts:
        summary = portfolio_risk_summary(
            account, confidence=confidence, shock_pct=shock_pct
        )
        per_account.append(summary)
        total_equity += Decimal(str(summary["equity"]))
        total_cash += Decimal(str(summary["cash"]))
        total_positions_value += Decimal(str(summary["positions_value"]))
        if summary["var"] is not None:
            total_var += Decimal(str(summary["var"]))
            has_var = True
        total_stress_loss += Decimal(str(summary["stress_loss"]))
    return {
        "workspace_id": str(workspace.id),
        "account_count": len(per_account),
        "confidence": str(confidence),
        "shock_pct": str(shock_pct),
        "total_equity": _money(total_equity),
        "total_cash": _money(total_cash),
        "total_positions_value": _money(total_positions_value),
        "total_var": _money(total_var) if has_var else None,
        "total_stress_loss": _money(total_stress_loss),
        "accounts": per_account,
    }


def evaluate_paper_link_lag(
    *, workspace=None, now=None, max_bars: int = 3, max_consecutive_lags: int = 3
) -> int:
    """Raise alerts when an active strategy link falls behind real time.

    Auto-pause a link after ``max_consecutive_lags`` consecutive lag
    evaluations. The counter resets when the link catches up.
    """
    from apps.workspaces.services import raise_alert, resolve_alerts

    now = now or timezone.now()
    links = PaperStrategyLink.objects.filter(
        is_active=True,
        auto_paused=False,
        account__is_active=True,
        account__archived_at__isnull=True,
    ).select_related("account", "account__workspace", "instrument")
    if workspace is not None:
        links = links.filter(account__workspace=workspace)
    triggered = 0
    for link in links:
        latest = (
            Candle.objects.filter(
                instrument=link.instrument, timeframe=link.timeframe
            )
            .order_by("-timestamp", "-id")
            .values_list("timestamp", flat=True)
            .first()
        )
        if latest is None:
            continue
        last = link.last_candle_at
        caught_up = last is not None and last >= latest
        if not caught_up:
            # Count missed bars between last processed candle and the head.
            if last is None:
                missed = 1
            else:
                missed = Candle.objects.filter(
                    instrument=link.instrument,
                    timeframe=link.timeframe,
                    timestamp__gt=last,
                    timestamp__lte=latest,
                ).count()
            caught_up = missed <= max_bars
        if caught_up:
            resolve_alerts(
                workspace=link.account.workspace,
                source_type="paper_strategy_link",
                source_id=str(link.id),
                kind=Alert.Kind.WORKER_LAG,
            )
            if link.lag_count:
                PaperStrategyLink.objects.filter(pk=link.pk).update(
                    lag_count=0, updated_at=timezone.now()
                )
            continue
        lag_count = link.lag_count + 1
        if lag_count >= max_consecutive_lags:
            PaperStrategyLink.objects.filter(pk=link.pk).update(
                auto_paused=True,
                auto_paused_at=timezone.now(),
                last_error="Auto-paused: worker lag.",
                lag_count=lag_count,
                updated_at=timezone.now(),
            )
            resolve_alerts(
                workspace=link.account.workspace,
                source_type="paper_strategy_link",
                source_id=str(link.id),
                kind=Alert.Kind.WORKER_LAG,
            )
            continue
        PaperStrategyLink.objects.filter(pk=link.pk).update(
            lag_count=lag_count, updated_at=timezone.now()
        )
        triggered += 1
        raise_alert(
            workspace=link.account.workspace,
            kind=Alert.Kind.WORKER_LAG,
            summary=(
                f"Strategy link lagging on {link.instrument.symbol} "
                f"{link.timeframe}"
            )[:200],
            detail=(
                f"Link is {missed} bars behind real time "
                f"(last {last}, latest {latest})."
            ),
            source_type="paper_strategy_link",
            source_id=str(link.id),
        )
    return triggered


def evaluate_paper_risk_alerts() -> int:
    """Raise risk-limit alerts for accounts whose stress loss is material."""
    from apps.workspaces.services import raise_alert

    raised = 0
    for account in PaperAccount.objects.filter(is_active=True).select_related("workspace"):
        try:
            summary = portfolio_risk_summary(account)
        except Exception:  # noqa: BLE001
            continue
        equity = Decimal(str(summary["equity"]))
        if equity <= 0:
            continue
        stress_loss = Decimal(str(summary["stress_loss"]))
        if stress_loss <= 0:
            continue
        if stress_loss / equity < Decimal("0.05"):
            continue
        raise_alert(
            workspace=account.workspace,
            kind=Alert.Kind.RISK_LIMIT,
            summary=f"Paper account {account.name} stress loss exceeds 5% of equity.",
            detail=(
                f"Stress loss {stress_loss} on equity {equity} "
                f"(shock {summary['shock_pct']})."
            ),
            source_type="paper_account",
            source_id=str(account.id),
        )
        raised += 1
    return raised


def account_tax_lots(account: PaperAccount) -> dict:
    """Compute FIFO tax lots and realized gains for ``account``.

    Returns open lots (remaining positions) and closed lots (realized gains)
    grouped by instrument. No database writes.
    """
    fills = (
        PaperFill.objects.filter(order__account=account)
        .select_related("order", "order__instrument")
        .order_by("filled_at", "id")
    )
    open_lots: dict = {}
    closed: list = []
    for fill in fills:
        instrument = fill.order.instrument
        side = fill.order.side
        quantity = Decimal(str(fill.quantity))
        price = Decimal(str(fill.price))
        signed_qty = quantity if side == PaperOrder.Side.BUY else -quantity
        bucket = open_lots.setdefault(instrument.id, {"instrument": instrument, "lots": []})
        if signed_qty > 0:
            bucket["lots"].append(
                {"quantity": signed_qty, "price": price, "filled_at": fill.filled_at}
            )
        else:
            remaining = -signed_qty
            for lot in list(bucket["lots"]):
                if remaining <= 0:
                    break
                matched = min(lot["quantity"], remaining)
                realized = (price - lot["price"]) * matched
                closed.append(
                    {
                        "instrument_id": str(instrument.id),
                        "symbol": instrument.symbol,
                        "quantity": _quantity(matched),
                        "cost_price": _money(lot["price"]),
                        "proceeds_price": _money(price),
                        "realized_pnl": _money(realized),
                        "opened_at": lot["filled_at"].isoformat(),
                        "closed_at": fill.filled_at.isoformat(),
                    }
                )
                lot["quantity"] -= matched
                remaining -= matched
                if lot["quantity"] <= 0:
                    bucket["lots"].remove(lot)
    open_list = []
    for bucket in open_lots.values():
        instrument = bucket["instrument"]
        for lot in bucket["lots"]:
            if lot["quantity"] <= 0:
                continue
            open_list.append(
                {
                    "instrument_id": str(instrument.id),
                    "symbol": instrument.symbol,
                    "quantity": _quantity(lot["quantity"]),
                    "cost_price": _money(lot["price"]),
                    "opened_at": lot["filled_at"].isoformat(),
                }
            )
    total_realized = sum(
        (Decimal(str(item["realized_pnl"])) for item in closed), Decimal("0")
    )
    return {
        "account_id": str(account.id),
        "open_lots": open_list,
        "closed_lots": closed,
        "total_realized_pnl": _money(total_realized),
    }


def optimize_rebalance(
    *,
    workspace: Workspace,
    instrument_ids,
    risk_aversion: float = 1.0,
    max_weight=None,
    allow_short: bool = False,
    lookback: int = 252,
) -> dict:
    """Compute mean-variance weights and turn them into rebalance order deltas."""
    from apps.analytics.portfolio import mean_variance_weights

    if not instrument_ids:
        raise ValidationError({"instrument_ids": "Provide at least one instrument."})
    if lookback < 3:
        raise ValidationError({"lookback": "Lookback must be at least 3 candles."})
    instruments = {
        item.id: item for item in Instrument.objects.filter(pk__in=instrument_ids)
    }
    missing = [item for item in instrument_ids if item not in instruments]
    if missing:
        raise ValidationError({"instrument_ids": f"Unknown instrument: {missing[0]}."})
    series = []
    ordered = []
    for instrument_id in instrument_ids:
        instrument = instruments[instrument_id]
        closes = list(
            Candle.objects.filter(instrument=instrument)
            .order_by("-timestamp", "-id")
            .values_list("close", flat=True)[:lookback]
        )
        closes.reverse()
        if len(closes) < 3:
            raise ValidationError(
                {"instrument_ids": f"Not enough price history for {instrument.symbol}."}
            )
        series.append([float(value) for value in closes])
        ordered.append(instrument)
    length = min(len(item) for item in series)
    series = [item[-length:] for item in series]
    try:
        weights = mean_variance_weights(
            series,
            risk_aversion=float(risk_aversion),
            max_weight=float(max_weight) if max_weight is not None else None,
            allow_short=bool(allow_short),
        )
    except ValueError as exc:
        raise ValidationError({"instrument_ids": str(exc)}) from exc
    targets = []
    weight_rows = []
    for instrument, weight in zip(ordered, weights):
        weight_value = Decimal(str(round(float(weight), 10)))
        targets.append(
            {"instrument_id": instrument.id, "target_weight": weight_value}
        )
        weight_rows.append(
            {"instrument_id": str(instrument.id), "symbol": instrument.symbol, "target_weight": format(weight_value, "f")}
        )
    simulation = simulate_rebalance(workspace=workspace, targets=targets)
    simulated_breaches = simulation.pop("breaches", [])
    simulation.pop("within_limits", None)
    return {
        **simulation,
        "weights": weight_rows,
        "breaches": simulated_breaches,
        "within_limits": len(simulated_breaches) == 0,
    }


ORDER_ISSUE_CATEGORIES = {
    "overfilled": "order_fill_mismatch",
    "pending_with_fills": "order_fill_mismatch",
    "partial_quantity_mismatch": "order_fill_mismatch",
    "filled_quantity_mismatch": "order_fill_mismatch",
    "rejected_with_fills": "order_fill_mismatch",
    "terminal_quantity_mismatch": "order_fill_mismatch",
    "missing_event_log": "missing_event_log",
    "lifecycle_incomplete": "event_lifecycle_mismatch",
    "event_sequence_gap": "event_sequence_gap",
    "last_event_status_mismatch": "event_status_mismatch",
    "fill_event_mismatch": "fill_event_mismatch",
}


def _order_reconciliation_issues(order, fills, fill_total) -> list[tuple[str, str]]:
    """Return (code, detail) inconsistencies for one order."""
    issues: list[tuple[str, str]] = []
    quantity = order.quantity
    status = order.status

    if fill_total > quantity:
        issues.append(
            (
                "overfilled",
                f"Fills total {fill_total} exceed order quantity {quantity}.",
            )
        )
    if status == PaperOrder.Status.PENDING and fill_total != 0:
        issues.append(("pending_with_fills", "A pending order already has fills."))
    elif status == PaperOrder.Status.PARTIALLY_FILLED and not (
        Decimal("0") < fill_total < quantity
    ):
        issues.append(
            (
                "partial_quantity_mismatch",
                f"A partially filled order has filled quantity {fill_total} of {quantity}.",
            )
        )
    elif status == PaperOrder.Status.FILLED and fill_total != quantity:
        issues.append(
            (
                "filled_quantity_mismatch",
                f"A filled order has filled quantity {fill_total} of {quantity}.",
            )
        )
    elif status == PaperOrder.Status.REJECTED and fill_total != 0:
        issues.append(("rejected_with_fills", "A rejected order has fills."))
    elif status in {PaperOrder.Status.CANCELLED, PaperOrder.Status.EXPIRED} and (
        fill_total == quantity
    ):
        issues.append(
            (
                "terminal_quantity_mismatch",
                f"A {status} order has a fully filled quantity of {quantity}.",
            )
        )

    events = list(order.events.all())
    if not events:
        issues.append(("missing_event_log", "The order has no lifecycle events."))
        return issues

    sequences = [event.sequence for event in events]
    if sequences != list(range(1, len(events) + 1)):
        issues.append(
            (
                "event_sequence_gap",
                f"Event sequences are {sequences}, expected 1..{len(events)}.",
            )
        )
    expected_prefix = ["created", "validated", "submitted", "acknowledged"]
    actual_prefix = [event.event_type for event in events[: len(expected_prefix)]]
    if actual_prefix != expected_prefix:
        issues.append(
            (
                "lifecycle_incomplete",
                f"Event log starts with {actual_prefix}, expected {expected_prefix}.",
            )
        )
    if events[-1].to_status != status:
        issues.append(
            (
                "last_event_status_mismatch",
                f"Last event status is {events[-1].to_status or 'empty'} but the order is {status}.",
            )
        )
    fill_events = [
        event
        for event in events
        if event.event_type
        in {
            PaperOrderEvent.EventType.PARTIALLY_FILLED,
            PaperOrderEvent.EventType.FILLED,
        }
        and event.fill_quantity is not None
    ]
    event_fill_total = sum(
        (event.fill_quantity for event in fill_events), Decimal("0")
    )
    if event_fill_total != fill_total or len(fill_events) != len(fills):
        issues.append(
            (
                "fill_event_mismatch",
                (
                    f"Fill events total {event_fill_total} across {len(fill_events)} events, "
                    f"fills total {fill_total} across {len(fills)} fills."
                ),
            )
        )
    return issues


LEDGER_ISSUE_CATEGORIES = {
    "missing_ledger": "missing_ledger",
    "ledger_sequence_gap": "ledger_mismatch",
    "initial_deposit_mismatch": "ledger_mismatch",
    "ledger_balance_mismatch": "ledger_mismatch",
    "fill_ledger_mismatch": "ledger_mismatch",
}


def _ledger_reconciliation_issues(
    account, entries, fills_by_id
) -> tuple[list[dict], Decimal]:
    """Check the cash ledger against account funding and stored fills."""
    issues: list[dict] = []

    def add(code, detail):
        issues.append({"code": code, "detail": detail})

    if not entries:
        add("missing_ledger", "The account has no cash ledger entries.")
        return issues, Decimal("0")

    sequences = [entry.sequence for entry in entries]
    if sequences != list(range(1, len(entries) + 1)):
        add(
            "ledger_sequence_gap",
            f"Ledger sequences are {sequences}, expected 1..{len(entries)}.",
        )
    first = entries[0]
    if first.entry_type != PaperLedgerEntry.EntryType.INITIAL_DEPOSIT:
        add(
            "initial_deposit_mismatch",
            "The first ledger entry is not the initial deposit.",
        )
    elif _money(first.amount) != _money(account.initial_cash):
        add(
            "initial_deposit_mismatch",
            f"Initial deposit is {first.amount}, expected {account.initial_cash}.",
        )
    extra_deposits = [
        entry.sequence
        for entry in entries[1:]
        if entry.entry_type == PaperLedgerEntry.EntryType.INITIAL_DEPOSIT
    ]
    if extra_deposits:
        add(
            "initial_deposit_mismatch",
            f"Unexpected initial deposit entries at sequences {extra_deposits}.",
        )

    running = Decimal("0")
    balance_issues = []
    for entry in entries:
        running += entry.amount
        if _money(entry.balance_after) != _money(running):
            balance_issues.append(
                f"sequence {entry.sequence} shows {entry.balance_after}, "
                f"expected {_money(running)}"
            )
    if balance_issues:
        add(
            "ledger_balance_mismatch",
            "Stored ledger balances disagree with the running sum: "
            + "; ".join(balance_issues[:5])
            + ("." if len(balance_issues) <= 5 else "; ..."),
        )

    trade_entries = {}
    for entry in entries:
        if entry.entry_type != PaperLedgerEntry.EntryType.TRADE:
            continue
        if entry.fill_id is None or entry.fill_id not in fills_by_id:
            add(
                "fill_ledger_mismatch",
                f"Ledger sequence {entry.sequence} is a trade not linked to one "
                "of this account's fills.",
            )
            continue
        trade_entries[entry.fill_id] = entry

    for fill_id, (order, fill) in fills_by_id.items():
        entry = trade_entries.get(fill_id)
        if entry is None:
            add(
                "fill_ledger_mismatch",
                f"Fill {fill_id} has no matching trade ledger entry.",
            )
            continue
        fee = fill.fee or Decimal("0")
        notional = fill.quantity * fill.price
        expected_amount = (
            -(notional + fee)
            if order.side == PaperOrder.Side.BUY
            else notional - fee
        )
        mismatches = []
        if _money(entry.amount) != _money(expected_amount):
            mismatches.append(
                f"amount {entry.amount} != expected {_money(expected_amount)}"
            )
        if _money(entry.fee) != _money(fee):
            mismatches.append(f"fee {entry.fee} != fill fee {fee}")
        if entry.quantity != fill.quantity:
            mismatches.append(
                f"quantity {entry.quantity} != fill quantity {fill.quantity}"
            )
        if entry.price != fill.price:
            mismatches.append(f"price {entry.price} != fill price {fill.price}")
        if entry.order_id != order.id:
            mismatches.append("order reference differs from the fill's order")
        if mismatches:
            add(
                "fill_ledger_mismatch",
                f"Trade ledger entry for fill {fill_id}: "
                + "; ".join(mismatches)
                + ".",
            )

    ledger_cash = _money(sum((entry.amount for entry in entries), Decimal("0")))
    return issues, ledger_cash


def reconcile_paper_account(account: PaperAccount) -> dict:
    """Compare stored cash, orders, fills and the cash ledger."""
    orders = list(
        PaperOrder.objects.filter(account=account)
        .select_related("instrument")
        .prefetch_related("fills", "events")
        .order_by("created_at", "id")
    )
    total_fees = Decimal("0")
    buy_count = 0
    sell_count = 0
    fill_count = 0
    event_count = 0
    status_counts = {value: 0 for value in PaperOrder.Status.values}
    order_issues = []
    fills_by_id = {}
    for order in orders:
        status_counts[order.status] = status_counts.get(order.status, 0) + 1
        fills = list(order.fills.all())
        fill_count += len(fills)
        event_count += len(order.events.all())
        fill_total = Decimal("0")
        for fill in fills:
            fill_total += fill.quantity
            fills_by_id[fill.id] = (order, fill)
            fee = fill.fee or Decimal("0")
            total_fees += fee
            if order.side == PaperOrder.Side.BUY:
                buy_count += 1
            else:
                sell_count += 1
        for code, detail in _order_reconciliation_issues(order, fills, fill_total):
            order_issues.append(
                {
                    "order_id": str(order.id),
                    "code": code,
                    "detail": detail,
                }
            )

    ledger_entries = list(
        PaperLedgerEntry.objects.filter(account=account).order_by("sequence")
    )
    ledger_issues, computed_cash = _ledger_reconciliation_issues(
        account, ledger_entries, fills_by_id
    )
    computed_cash = _money(computed_cash)
    issues = []
    if computed_cash != account.cash:
        issues.append("cash_mismatch")
    issue_categories = {
        ORDER_ISSUE_CATEGORIES.get(item["code"], "order_mismatch")
        for item in order_issues
    }
    issue_categories.update(
        LEDGER_ISSUE_CATEGORIES.get(item["code"], "ledger_mismatch")
        for item in ledger_issues
    )
    issues.extend(sorted(issue_categories))
    open_orders = status_counts[PaperOrder.Status.PENDING] + status_counts[
        PaperOrder.Status.PARTIALLY_FILLED
    ]
    positions = _positions_for(account)
    net_adjustments = _money(
        sum(
            (
                entry.amount
                for entry in ledger_entries
                if entry.entry_type == PaperLedgerEntry.EntryType.ADJUSTMENT
            ),
            Decimal("0"),
        )
    )
    return {
        "account_id": str(account.id),
        "name": account.name,
        "stored_cash": _money(account.cash),
        "computed_cash": computed_cash,
        "cash_difference": _money(account.cash - computed_cash),
        "initial_cash": _money(account.initial_cash),
        "total_fees": _money(total_fees),
        "fill_count": fill_count,
        "buy_count": buy_count,
        "sell_count": sell_count,
        "order_count": len(orders),
        "event_count": event_count,
        "ledger_entry_count": len(ledger_entries),
        "net_adjustments": net_adjustments,
        "ledger_issues": ledger_issues,
        "pending_orders": open_orders,
        "open_orders": open_orders,
        "partially_filled_orders": status_counts[PaperOrder.Status.PARTIALLY_FILLED],
        "filled_orders": status_counts[PaperOrder.Status.FILLED],
        "rejected_orders": status_counts[PaperOrder.Status.REJECTED],
        "cancelled_orders": status_counts[PaperOrder.Status.CANCELLED],
        "expired_orders": status_counts[PaperOrder.Status.EXPIRED],
        "order_issues": order_issues,
        "positions": positions,
        "issues": issues,
        "ok": not issues,
    }
