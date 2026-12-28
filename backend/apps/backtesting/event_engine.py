"""Event-driven simulation engine with an explicit order lifecycle.

Rules (see ADR 0054):

- Signals are target positions per bar: ``-1`` short, ``0`` flat, ``1`` long.
  The signal from bar ``i`` becomes an order at the open of bar ``i + 1``;
  the last signal never trades.
- Every target change produces an explicit order that walks the lifecycle
  ``created -> validated -> submitted -> acknowledged -> partially_filled ->
  filled``, or ends ``rejected``, ``cancelled`` or ``expired``.
- A market order fills at the execution bar's open with direction-aware
  slippage, optional market impact and fees on traded notional. A limit order
  rests at a fixed price offset from the creation bar's open, fills only when
  the bar range crosses it (at the limit price, without slippage or impact),
  and otherwise keeps working on later bars until filled, cancelled, expired
  or the data ends.
- A participation cap limits how much of a bar's volume one fill may use.
  The unfilled remainder stays working on later bars (``partially_filled``).
  A new target supersedes a working order: the remainder is cancelled and a
  fresh order is sized from current equity.
- Orders are rejected when they cannot be executed: non-positive equity,
  invalid quantity/price, or no volume under a participation cap.
- Equity is cash plus position marked at each bar close. If equity reaches
  zero or below (possible with short positions), working orders are cancelled
  and the position is liquidated at the close with zero fee; the account is
  halted at zero equity. Any position left at the last bar is closed at the
  last close with normal costs.
- Portfolio transitions are recorded per bar (cash, position, equity,
  realized PnL on a weighted-average cost basis) and every lifecycle step and
  fill is appended to a sequence-numbered event log. Identical inputs produce
  identical results, fills, portfolio snapshots and event logs.

Money uses ``Decimal``. Capital and cost inputs come from the shared
``ExecutionAssumptions`` (ADR 0053). Metrics use the bar engine's analytics.
Without participation caps, market impact or limit offsets the results match
``apps.backtesting.engine.simulate`` and the vectorized research engine.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from apps.analytics.execution import ExecutionAssumptions
from apps.backtesting.engine import (
    BacktestInputError,
    _trade_metrics,
    compute_metrics,
)

ENGINE_VERSION = "aegis-event-v1"


class OrderStatus:
    """Order lifecycle states (plain strings for a JSON-friendly log)."""

    CREATED = "created"
    VALIDATED = "validated"
    SUBMITTED = "submitted"
    ACKNOWLEDGED = "acknowledged"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class RejectionReason:
    INVALID_QUANTITY = "invalid_quantity"
    INVALID_PRICE = "invalid_price"
    NO_LIQUIDITY = "no_liquidity"
    INSUFFICIENT_EQUITY = "insufficient_equity"


@dataclass(frozen=True)
class OrderEvent:
    """One step of an order's lifecycle, in deterministic sequence order."""

    sequence: int
    timestamp: object
    order_id: str
    status: str
    side: str
    order_type: str
    order_quantity: Decimal
    filled_quantity: Decimal
    fill_quantity: Decimal = Decimal("0")
    price: Decimal | None = None
    fee: Decimal = Decimal("0")
    reason: str = ""


@dataclass(frozen=True)
class EventFill:
    """A simulated execution of (part of) an order."""

    sequence: int
    timestamp: object
    order_id: str
    side: str
    quantity: Decimal
    price: Decimal
    fee: Decimal


@dataclass(frozen=True)
class PortfolioSnapshot:
    """Portfolio state at the close of a bar."""

    timestamp: object
    cash: Decimal
    position: Decimal
    equity: Decimal
    realized_pnl: Decimal


@dataclass(frozen=True)
class EventBacktestResult:
    final_equity: Decimal
    equity_curve: list
    fills: list
    order_events: list
    portfolio: list
    metrics: dict
    assumptions: ExecutionAssumptions
    engine_version: str = ENGINE_VERSION


@dataclass
class _WorkingOrder:
    order_id: str
    side: str
    order_type: str
    order_quantity: Decimal
    target: int
    limit_price: Decimal | None
    filled: Decimal = Decimal("0")
    bars_alive: int = 1

    @property
    def quantity(self) -> Decimal:
        return self.order_quantity - self.filled


def _to_decimal(value, name: str) -> Decimal:
    if isinstance(value, bool):
        raise BacktestInputError(f"{name} must be a finite positive number.")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise BacktestInputError(f"{name} must be a finite positive number.") from None
    if not number.is_finite() or number <= 0:
        raise BacktestInputError(f"{name} must be a finite positive number.")
    return number


def _volume(value) -> Decimal:
    if value is None:
        return Decimal("0")
    if isinstance(value, bool):
        raise BacktestInputError("Bar volume cannot be negative.")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise BacktestInputError("Bar volume must be a finite number.") from None
    if not number.is_finite() or number < 0:
        raise BacktestInputError("Bar volume cannot be negative.")
    return number


def _price_multipliers(assumptions: ExecutionAssumptions) -> tuple[Decimal, Decimal]:
    slip = Decimal(str(assumptions.slippage_bps)) / Decimal("10000")
    buy_mult = Decimal("1") + slip
    sell_mult = Decimal("1") - slip
    if sell_mult <= 0:
        raise BacktestInputError("Slippage is too large.")
    return buy_mult, sell_mult


def _normalize_bars(candles) -> list[tuple]:
    rows = []
    for index, bar in enumerate(candles):
        timestamp = getattr(bar, "timestamp", None)
        open_ = _to_decimal(getattr(bar, "open", None), f"Bar {index} open")
        high = _to_decimal(getattr(bar, "high", None), f"Bar {index} high")
        low = _to_decimal(getattr(bar, "low", None), f"Bar {index} low")
        close = _to_decimal(getattr(bar, "close", None), f"Bar {index} close")
        volume = _volume(getattr(bar, "volume", Decimal("0")))
        if high < low:
            raise BacktestInputError(f"Bar {index} high is below its low.")
        if high < max(open_, close) or low > min(open_, close):
            raise BacktestInputError(
                f"Bar {index} open/close must lie within its high/low range."
            )
        rows.append((timestamp, open_, high, low, close, volume))
    return rows


def _normalize_signals(signals, bars: int) -> list[int]:
    values = list(signals)
    if len(values) != bars:
        raise BacktestInputError("Signals must have one entry per candle.")
    result = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise BacktestInputError("Signals must be -1, 0 or 1.")
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise BacktestInputError("Signals must be -1, 0 or 1.") from None
        if number not in (Decimal("-1"), Decimal("0"), Decimal("1")):
            raise BacktestInputError("Signals must be -1, 0 or 1.")
        result.append(int(number))
    return result


def _optional_setting(value, name: str, *, positive: bool = False) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise BacktestInputError(f"{name} must be a finite number.")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise BacktestInputError(f"{name} must be a finite number.") from None
    if not number.is_finite():
        raise BacktestInputError(f"{name} must be a finite number.")
    if positive and number <= 0:
        raise BacktestInputError(f"{name} must be greater than zero.")
    if not positive and number < 0:
        raise BacktestInputError(f"{name} cannot be negative.")
    return number


def _position_target(position: Decimal) -> int:
    if position > 0:
        return 1
    if position < 0:
        return -1
    return 0


def _resolve_assumptions(
    assumptions,
    initial_capital,
    fee_rate,
    slippage_bps,
) -> ExecutionAssumptions:
    if assumptions is not None:
        if any(v is not None for v in (initial_capital, fee_rate, slippage_bps)):
            raise BacktestInputError(
                "Pass either assumptions or capital/cost overrides, not both."
            )
        if not isinstance(assumptions, ExecutionAssumptions):
            raise BacktestInputError("assumptions must be ExecutionAssumptions.")
        return assumptions
    return ExecutionAssumptions(
        initial_capital=1000.0 if initial_capital is None else initial_capital,
        fee_rate=0.0 if fee_rate is None else fee_rate,
        slippage_bps=0.0 if slippage_bps is None else slippage_bps,
    )


def simulate_events(
    *,
    candles,
    signals,
    assumptions: ExecutionAssumptions | None = None,
    initial_capital: float | None = None,
    fee_rate: float | None = None,
    slippage_bps: float | None = None,
    timeframe: str = "1d",
    market: str = "crypto",
    max_participation_rate=None,
    market_impact_bps=0,
    limit_offset_bps=None,
    order_time_to_live_bars: int | None = None,
) -> EventBacktestResult:
    """Run one event-driven simulation.

    Capital, fees and slippage come from ``assumptions`` or from the
    ``initial_capital`` / ``fee_rate`` / ``slippage_bps`` overrides. The
    remaining keyword arguments model venue constraints:

    - ``max_participation_rate``: cap on the fraction of bar volume per fill;
    - ``market_impact_bps``: impact in basis points per unit of bar volume
      traded, applied against the fill direction for market orders;
    - ``limit_offset_bps``: when set, orders are limit orders placed that
      many basis points from the creation bar's open instead of market orders;
    - ``order_time_to_live_bars``: cancel/expire a working order after this
      many bars (the creation bar counts as the first).
    """
    bars = list(candles)
    if len(bars) < 2:
        raise BacktestInputError("A backtest needs at least two candles.")
    rows = _normalize_bars(bars)
    normalized_signals = _normalize_signals(signals, len(rows))
    try:
        settings = _resolve_assumptions(
            assumptions, initial_capital, fee_rate, slippage_bps
        )
    except ValueError as error:
        raise BacktestInputError(str(error)) from None

    participation = _optional_setting(
        max_participation_rate, "max_participation_rate", positive=True
    )
    if participation is not None and participation > 1:
        raise BacktestInputError("max_participation_rate cannot exceed 1.")
    impact_bps = _optional_setting(market_impact_bps, "market_impact_bps")
    offset_bps = _optional_setting(limit_offset_bps, "limit_offset_bps")
    if offset_bps is not None and offset_bps >= Decimal("10000"):
        raise BacktestInputError("limit_offset_bps must be less than 10000.")
    if order_time_to_live_bars is not None:
        if (
            isinstance(order_time_to_live_bars, bool)
            or not isinstance(order_time_to_live_bars, int)
            or order_time_to_live_bars < 1
        ):
            raise BacktestInputError(
                "order_time_to_live_bars must be a positive whole number."
            )

    capital = Decimal(str(settings.initial_capital))
    fee_rate_dec = Decimal(str(settings.fee_rate))
    buy_mult, sell_mult = _price_multipliers(settings)
    impact_rate = impact_bps / Decimal("10000") if impact_bps is not None else Decimal("0")
    offset = offset_bps / Decimal("10000") if offset_bps is not None else None

    cash = capital
    position = Decimal("0")
    average_cost = Decimal("0")
    realized_pnl = Decimal("0")
    halted = False
    working: _WorkingOrder | None = None
    target = 0
    order_counter = 0
    sequence = 0

    order_events: list[OrderEvent] = []
    fills: list[EventFill] = []
    portfolio: list[PortfolioSnapshot] = []
    equity_curve: list[tuple] = []
    bars_in_market = 0

    def emit(
        order_status: str,
        *,
        timestamp,
        order: _WorkingOrder,
        bar_fill: Decimal = Decimal("0"),
        price: Decimal | None = None,
        fee: Decimal = Decimal("0"),
        reason: str = "",
    ) -> None:
        nonlocal sequence
        sequence += 1
        order_events.append(
            OrderEvent(
                sequence=sequence,
                timestamp=timestamp,
                order_id=order.order_id,
                status=order_status,
                side=order.side,
                order_type=order.order_type,
                order_quantity=order.order_quantity,
                filled_quantity=order.filled,
                fill_quantity=bar_fill,
                price=price,
                fee=fee,
                reason=reason,
            )
        )

    def new_order(side: str, quantity: Decimal, wanted_target: int, price, timestamp) -> _WorkingOrder:
        nonlocal order_counter
        order_counter += 1
        order_type = "limit" if price is not None else "market"
        order = _WorkingOrder(
            order_id=f"O{order_counter:06d}",
            side=side,
            order_type=order_type,
            order_quantity=quantity,
            target=wanted_target,
            limit_price=price,
        )
        emit(OrderStatus.CREATED, timestamp=timestamp, order=order)
        return order

    def apply_fill(order: _WorkingOrder, quantity: Decimal, price: Decimal, fee: Decimal) -> None:
        nonlocal cash, position, average_cost, realized_pnl
        signed = quantity if order.side == "buy" else -quantity
        notional = quantity * price
        if order.side == "buy":
            cash -= notional + fee
        else:
            cash += notional - fee
        if position == 0 or (position > 0) == (signed > 0):
            new_position = position + signed
            if new_position != 0:
                average_cost = (
                    position * average_cost + signed * price
                ) / new_position
            else:
                average_cost = Decimal("0")
            position = new_position
        else:
            was_long = position > 0
            closed = min(abs(signed), abs(position))
            direction = Decimal("1") if was_long else Decimal("-1")
            realized_pnl += (price - average_cost) * closed * direction
            position += signed
            if position == 0:
                average_cost = Decimal("0")
            elif (position > 0) != was_long:
                average_cost = price

    def record_fill(
        order: _WorkingOrder,
        quantity: Decimal,
        price: Decimal,
        fee: Decimal,
        timestamp,
        *,
        status: str,
        reason: str = "",
    ) -> None:
        nonlocal sequence
        apply_fill(order, quantity, price, fee)
        order.filled += quantity
        sequence += 1
        fills.append(
            EventFill(
                sequence=sequence,
                timestamp=timestamp,
                order_id=order.order_id,
                side=order.side,
                quantity=quantity,
                price=price,
                fee=fee,
            )
        )
        emit(
            status,
            timestamp=timestamp,
            order=order,
            bar_fill=quantity,
            price=price,
            fee=fee,
            reason=reason,
        )

    def liquidate(
        *,
        timestamp,
        close_price: Decimal,
        bar_index: int,
        zero_fee: bool,
        reason: str,
    ) -> None:
        nonlocal working, target, cash, position, average_cost, halted
        if working is not None:
            emit(
                OrderStatus.CANCELLED,
                timestamp=timestamp,
                order=working,
                reason="insolvency" if zero_fee else "end_of_data",
            )
            working = None
        if position != 0:
            quantity = abs(position)
            order = new_order(
                "sell" if position > 0 else "buy", quantity, 0, None, timestamp
            )
            emit(OrderStatus.VALIDATED, timestamp=timestamp, order=order)
            emit(OrderStatus.SUBMITTED, timestamp=timestamp, order=order)
            emit(OrderStatus.ACKNOWLEDGED, timestamp=timestamp, order=order)
            if zero_fee:
                price = close_price
                fee = Decimal("0")
            else:
                volume = rows[bar_index][5]
                impact = Decimal("0")
                if impact_rate > 0 and volume > 0:
                    impact = (quantity / volume) * impact_rate
                if order.side == "buy":
                    price = close_price * buy_mult * (Decimal("1") + impact)
                else:
                    price = close_price * sell_mult * (Decimal("1") - impact)
                fee = quantity * price * fee_rate_dec
            record_fill(
                order,
                quantity,
                price,
                fee,
                timestamp,
                status=OrderStatus.FILLED,
                reason=reason,
            )
        if zero_fee:
            cash = Decimal("0")
            average_cost = Decimal("0")
            halted = True
        target = 0

    def attempt_fill(order: _WorkingOrder, bar_index: int) -> None:
        nonlocal working
        timestamp, open_, high, low, close, volume = rows[bar_index]
        if order.order_type == "limit":
            if order.side == "buy":
                if low > order.limit_price:
                    return
            elif high < order.limit_price:
                return
            base_price = order.limit_price
        else:
            base_price = open_
        quantity = order.quantity
        if participation is not None:
            if volume <= 0:
                return
            cap = volume * participation
            if quantity > cap:
                quantity = cap
        if quantity <= 0:
            return
        if order.order_type == "limit":
            price = base_price
        else:
            impact = Decimal("0")
            if impact_rate > 0 and volume > 0:
                impact = (quantity / volume) * impact_rate
            if order.side == "buy":
                price = base_price * buy_mult * (Decimal("1") + impact)
            else:
                price = base_price * sell_mult * (Decimal("1") - impact)
        fee = quantity * price * fee_rate_dec
        if quantity == order.quantity:
            record_fill(
                order, quantity, price, fee, timestamp, status=OrderStatus.FILLED
            )
            working = None
        else:
            record_fill(
                order,
                quantity,
                price,
                fee,
                timestamp,
                status=OrderStatus.PARTIALLY_FILLED,
            )

    adjacent_targets = [0, *normalized_signals[:-1]]
    for index, (timestamp, open_, high, low, close, volume) in enumerate(rows):
        desired_target = adjacent_targets[index]

        if not halted:
            # A working order pursues its own target; a new target supersedes it.
            if working is not None and working.target != desired_target:
                emit(
                    OrderStatus.CANCELLED,
                    timestamp=timestamp,
                    order=working,
                    reason="superseded",
                )
                working = None
                target = _position_target(position)

            if working is None and desired_target != target:
                equity_at_open = cash + position * open_
                if equity_at_open <= 0:
                    liquidate(
                        timestamp=timestamp,
                        close_price=close,
                        bar_index=index,
                        zero_fee=True,
                        reason="insolvency",
                    )
                else:
                    if desired_target == 0:
                        desired_quantity = Decimal("0")
                    else:
                        if offset is None:
                            estimate = open_ * (
                                buy_mult if desired_target > 0 else sell_mult
                            )
                        else:
                            estimate = (
                                open_ * (Decimal("1") - offset)
                                if desired_target > 0
                                else open_ * (Decimal("1") + offset)
                            )
                        if estimate <= 0:
                            raise BacktestInputError("Limit price must be positive.")
                        size = equity_at_open / (estimate * (Decimal("1") + fee_rate_dec))
                        desired_quantity = size if desired_target > 0 else -size
                    delta = desired_quantity - position
                    if delta == 0:
                        target = desired_target
                    else:
                        side = "buy" if delta > 0 else "sell"
                        limit_price = None
                        if offset is not None:
                            limit_price = (
                                open_ * (Decimal("1") - offset)
                                if side == "buy"
                                else open_ * (Decimal("1") + offset)
                            )
                        order = new_order(
                            side, abs(delta), desired_target, limit_price, timestamp
                        )
                        invalid_reason = ""
                        if order.order_quantity <= 0:
                            invalid_reason = RejectionReason.INVALID_QUANTITY
                        elif limit_price is not None and limit_price <= 0:
                            invalid_reason = RejectionReason.INVALID_PRICE
                        elif equity_at_open <= 0:
                            invalid_reason = RejectionReason.INSUFFICIENT_EQUITY
                        if invalid_reason:
                            emit(
                                OrderStatus.REJECTED,
                                timestamp=timestamp,
                                order=order,
                                reason=invalid_reason,
                            )
                        else:
                            emit(OrderStatus.VALIDATED, timestamp=timestamp, order=order)
                            emit(OrderStatus.SUBMITTED, timestamp=timestamp, order=order)
                            if participation is not None and volume <= 0:
                                emit(
                                    OrderStatus.REJECTED,
                                    timestamp=timestamp,
                                    order=order,
                                    reason=RejectionReason.NO_LIQUIDITY,
                                )
                            else:
                                emit(
                                    OrderStatus.ACKNOWLEDGED,
                                    timestamp=timestamp,
                                    order=order,
                                )
                                target = desired_target
                                working = order
                                attempt_fill(order, index)

            elif working is not None:
                working.bars_alive += 1
                attempt_fill(working, index)

            if (
                working is not None
                and order_time_to_live_bars is not None
                and working.bars_alive >= order_time_to_live_bars
            ):
                emit(
                    OrderStatus.EXPIRED,
                    timestamp=timestamp,
                    order=working,
                    reason="time_to_live",
                )
                working = None
                target = _position_target(position)

        if not halted:
            if position != 0:
                bars_in_market += 1
            equity = cash + position * close
            if equity <= 0:
                liquidate(
                    timestamp=timestamp,
                    close_price=close,
                    bar_index=index,
                    zero_fee=True,
                    reason="insolvency",
                )
                equity = Decimal("0")
        else:
            equity = Decimal("0")
        equity_curve.append((timestamp, equity))
        portfolio.append(
            PortfolioSnapshot(
                timestamp=timestamp,
                cash=cash,
                position=position,
                equity=equity,
                realized_pnl=realized_pnl,
            )
        )

    last_index = len(rows) - 1
    if not halted and position != 0:
        liquidate(
            timestamp=rows[last_index][0],
            close_price=rows[last_index][4],
            bar_index=last_index,
            zero_fee=False,
            reason="final_liquidation",
        )
        equity_curve[-1] = (rows[last_index][0], cash)
        last = portfolio[-1]
        portfolio[-1] = PortfolioSnapshot(
            timestamp=last.timestamp,
            cash=cash,
            position=position,
            equity=cash,
            realized_pnl=realized_pnl,
        )
    elif not halted and working is not None:
        emit(
            OrderStatus.CANCELLED,
            timestamp=rows[last_index][0],
            order=working,
            reason="end_of_data",
        )
        working = None

    final_equity = cash
    metrics = compute_metrics(
        equity_curve=equity_curve,
        initial_capital=capital,
        final_equity=final_equity,
        trade_count=len(fills),
        timeframe=timeframe,
        market=market,
    )
    metrics.update(
        _trade_metrics(
            bars=[_BarView(row[4]) for row in rows],
            trades=fills,
            initial_capital=capital,
            bars_in_market=bars_in_market,
        )
    )
    return EventBacktestResult(
        final_equity=final_equity,
        equity_curve=equity_curve,
        fills=fills,
        order_events=order_events,
        portfolio=portfolio,
        metrics=metrics,
        assumptions=settings,
    )


@dataclass(frozen=True)
class _BarView:
    close: Decimal


def replay_fills(
    fills,
    *,
    initial_capital: Decimal | float | str,
) -> tuple[Decimal, Decimal]:
    """Re-apply fills to an empty portfolio and return ``(cash, position)``.

    This is the deterministic replay check: feeding the recorded fills back
    through cash and position accounting must reproduce the engine's final
    balances.
    """
    cash = Decimal(str(initial_capital))
    position = Decimal("0")
    for fill in fills:
        notional = fill.quantity * fill.price
        if fill.side == "buy":
            cash -= notional + fill.fee
            position += fill.quantity
        elif fill.side == "sell":
            cash += notional - fill.fee
            position -= fill.quantity
        else:
            raise ValueError("Fill side must be 'buy' or 'sell'.")
    return cash, position
