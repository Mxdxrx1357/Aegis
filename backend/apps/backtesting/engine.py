"""Historical simulation engine for target-position signals.

Rules (see ADR 0013):
- A signal is a target position per bar: -1 short, 0 flat, 1 long.
- The signal from bar ``i`` is executed at the open of bar ``i + 1``. This
  avoids look-ahead bias. The last signal never trades because no later bar
  exists.
- When the target changes, the position is rebalanced at the open to the
  equity value at that open, divided by the execution price and fee
  allowance. No leverage is used.
- Execution price includes slippage against the trade direction: buy price is
  ``price * (1 + slip)`` and sell price is ``price * (1 - slip)``.
- Fees are ``notional * fee_rate`` on each trade.
- Equity is marked at each bar close. Any open position is closed at the last
  bar close with normal costs so the final equity is cash only.
- If equity falls to zero or below (possible with short positions), trading
  stops and equity is fixed at zero.

Money calculations use ``Decimal``. Performance metrics use the analytics
package in ``float64``.
"""

from dataclasses import dataclass
from datetime import datetime, time as dt_time, timedelta, timezone as dt_timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from apps.analytics.risk import (
    annualized_return,
    annualized_volatility,
    calmar_ratio,
    max_drawdown,
    sharpe_ratio,
    sortino_ratio,
)

MAX_BACKTEST_CANDLES = 5000
ENGINE_VERSION = "aegis-backtest-v3"
TIMEFRAME_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
    "1w": 10080,
    "1mo": 43200,
}


class BacktestInputError(ValueError):
    """The backtest inputs cannot produce a simulation."""


@dataclass(frozen=True)
class Bar:
    timestamp: object
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Decimal("0")


@dataclass(frozen=True)
class Trade:
    timestamp: object
    side: str
    quantity: Decimal
    price: Decimal
    fee: Decimal


@dataclass(frozen=True)
class BacktestResult:
    final_equity: Decimal
    equity_curve: list[tuple[object, Decimal]]
    trades: list[Trade]
    metrics: dict


EQUITY_TRADING_MINUTES_PER_DAY = 390  # 6.5 hours

def periods_per_year_for(timeframe: str, market: str = "crypto") -> int:
    """Return periods per year for the given timeframe and market.

    Crypto trades 24/7. Equities trade 252 days a year during a 6.5 hour
    session, so intraday counts use the session length instead of 24 hours.
    """
    if timeframe not in TIMEFRAME_MINUTES:
        raise BacktestInputError(f"Unknown timeframe: {timeframe}.")
    minutes = TIMEFRAME_MINUTES[timeframe]
    if market == "equity":
        if timeframe == "1d":
            return 252
        if timeframe == "1w":
            return 52
        if timeframe == "1mo":
            return 12
        if minutes >= 1440:
            return 252
        periods_per_day = EQUITY_TRADING_MINUTES_PER_DAY // minutes
        if periods_per_day < 1:
            periods_per_day = 1
        return 252 * periods_per_day
    if market == "forex":
        if timeframe == "1d":
            return 260
        if timeframe == "1w":
            return 52
        if timeframe == "1mo":
            return 12
        if minutes >= 1440:
            return 260
        periods_per_day = (24 * 60) // minutes
        if periods_per_day < 1:
            periods_per_day = 1
        return 260 * periods_per_day
    return (365 * 24 * 60) // minutes


def simulate(
    *,
    candles,
    signals,
    initial_capital: Decimal,
    fee_rate: Decimal,
    slippage_bps: Decimal,
    timeframe: str = "1d",
    market: str = "crypto",
    max_participation_rate: Decimal | None = None,
    market_impact_bps: Decimal | None = None,
    limit_offset_bps: Decimal | None = None,
) -> BacktestResult:
    """Run one simulation on ordered candles and validated signals."""
    bars = list(candles)
    if len(bars) < 2:
        raise BacktestInputError("A backtest needs at least two candles.")
    if len(bars) > MAX_BACKTEST_CANDLES:
        raise BacktestInputError(
            f"A backtest supports at most {MAX_BACKTEST_CANDLES} candles."
        )
    if len(signals) != len(bars):
        raise BacktestInputError("Signals must have one entry per candle.")
    initial_capital = Decimal(initial_capital)
    fee_rate = Decimal(fee_rate)
    slippage_bps = Decimal(slippage_bps)
    if max_participation_rate is not None:
        max_participation_rate = Decimal(max_participation_rate)
    if market_impact_bps is not None:
        market_impact_bps = Decimal(market_impact_bps)
    if initial_capital <= 0:
        raise BacktestInputError("Initial capital must be greater than zero.")
    if not (Decimal("0") <= fee_rate < Decimal("1")):
        raise BacktestInputError("Fee rate must be at least 0 and less than 1.")
    if slippage_bps < 0:
        raise BacktestInputError("Slippage cannot be negative.")

    slip = slippage_bps / Decimal("10000")
    buy_multiplier = Decimal("1") + slip
    sell_multiplier = Decimal("1") - slip

    if limit_offset_bps is not None:
        limit_offset_bps = Decimal(limit_offset_bps)
        if limit_offset_bps < 0:
            raise BacktestInputError("Limit offset cannot be negative.")
    if sell_multiplier <= 0:
        raise BacktestInputError("Slippage is too large.")

    cash = initial_capital
    quantity = Decimal("0")
    target_position = 0
    trades: list[Trade] = []
    equity_curve: list[tuple[object, Decimal]] = []
    bars_in_market = 0

    def execute(delta: Decimal, price: Decimal, timestamp, *, fee_override=None):
        nonlocal cash, quantity
        price = Decimal(price)
        notional = abs(delta) * price
        fee = notional * fee_rate if fee_override is None else fee_override
        side = "buy" if delta > 0 else "sell"
        if delta > 0:
            cash -= notional + fee
        else:
            cash += notional - fee
        quantity += delta
        trades.append(Trade(timestamp, side, abs(delta), price, fee))

    for index, bar in enumerate(bars):
        target = signals[index - 1] if index > 0 else 0
        if target != target_position:
            equity_at_open = cash + quantity * bar.open
            if equity_at_open <= 0:
                if quantity != 0:
                    trades.append(
                        Trade(
                            bar.timestamp,
                            "sell" if quantity > 0 else "buy",
                            abs(quantity),
                            bar.close,
                            Decimal("0"),
                        )
                    )
                    quantity = Decimal("0")
                cash = Decimal("0")
                target_position = 0
                target = 0
            else:
                if limit_offset_bps is None:
                    limit_price = None
                else:
                    offset = limit_offset_bps / Decimal("10000")
                    if target > 0:
                        limit_price = bar.open * (Decimal("1") - offset)
                    else:
                        limit_price = bar.open * (Decimal("1") + offset)
                bar_volume = Decimal(getattr(bar, "volume", 0) or 0)

                if target == 0:
                    desired = Decimal("0")
                else:
                    if limit_price is None:
                        exec_price = bar.open * (
                            buy_multiplier if target > 0 else sell_multiplier
                        )
                    else:
                        exec_price = limit_price
                    size = equity_at_open / (exec_price * (Decimal("1") + fee_rate))
                    desired = size if target > 0 else -size
                delta = desired - quantity
                skipped = False
                if delta != 0 and max_participation_rate is not None:
                    if bar_volume > 0:
                        max_delta = bar_volume * max_participation_rate
                        if abs(delta) > max_delta:
                            delta = max_delta if delta > 0 else -max_delta
                    else:
                        delta = Decimal("0")

                if delta != 0 and limit_price is not None:
                    # Limit order: fill only if this bar's range crosses the
                    # limit price. Fill at the limit price without slippage.
                    if target > 0 and delta > 0:
                        crossed = bar.low <= limit_price
                    elif target < 0 and delta < 0:
                        crossed = bar.high >= limit_price
                    elif delta > 0:
                        crossed = bar.low <= limit_price
                    else:
                        crossed = bar.high >= limit_price
                    if not crossed:
                        delta = Decimal("0")
                        skipped = True

                if delta != 0:
                    if limit_price is None:
                        impact = Decimal("0")
                        if market_impact_bps is not None and bar_volume > 0:
                            impact = (
                                abs(delta) / bar_volume
                            ) * (market_impact_bps / Decimal("10000"))
                        if delta > 0:
                            price = bar.open * buy_multiplier * (
                                Decimal("1") + impact
                            )
                        else:
                            price = bar.open * sell_multiplier * (
                                Decimal("1") - impact
                            )
                    else:
                        price = limit_price
                    execute(delta, price, bar.timestamp)
                if not skipped:
                    target_position = target
                # If a limit order did not cross, leave target_position
                # unchanged so the order is retried on a later bar.

        if quantity != 0:
            bars_in_market += 1
        equity = cash + quantity * bar.close
        if equity <= 0:
            if quantity != 0:
                trades.append(
                    Trade(
                        bar.timestamp,
                        "sell" if quantity > 0 else "buy",
                        abs(quantity),
                        bar.close,
                        Decimal("0"),
                    )
                )
                quantity = Decimal("0")
                target_position = 0
            cash = Decimal("0")
            equity = Decimal("0")
        equity_curve.append((bar.timestamp, equity))

        last_bar = bars[-1]
    if quantity != 0:
        impact = Decimal("0")
        bar_volume = Decimal(getattr(last_bar, "volume", 0) or 0)
        if market_impact_bps is not None and bar_volume > 0:
            impact = (
                abs(quantity) / bar_volume
            ) * (market_impact_bps / Decimal("10000"))
        if quantity > 0:
            price = last_bar.close * sell_multiplier * (Decimal("1") - impact)
        else:
            price = last_bar.close * buy_multiplier * (Decimal("1") + impact)
        execute(-quantity, price, last_bar.timestamp)
        target_position = 0
        equity_curve[-1] = (last_bar.timestamp, cash)

    final_equity = cash
    metrics = compute_metrics(
        equity_curve=equity_curve,
        initial_capital=initial_capital,
        final_equity=final_equity,
        trade_count=len(trades),
        timeframe=timeframe,
        market=market,
    )
    metrics.update(
        _trade_metrics(
            bars=bars,
            trades=trades,
            initial_capital=initial_capital,
            bars_in_market=bars_in_market,
        )
    )
    return BacktestResult(
        final_equity=final_equity,
        equity_curve=equity_curve,
        trades=trades,
        metrics=metrics,
    )


def _trade_metrics(
    *,
    bars: list,
    trades: list[Trade],
    initial_capital: Decimal,
    bars_in_market: int,
) -> dict:
    """Return extra analysis metrics: buy-and-hold, win rate, exposure, turnover."""
    first_close = bars[0].close
    last_close = bars[-1].close
    buy_and_hold = (
        float(last_close / first_close - Decimal("1")) if first_close > 0 else None
    )

    position = Decimal("0")
    average_cost = Decimal("0")
    closed_results: list[Decimal] = []
    turnover_notional = Decimal("0")
    for trade in trades:
        signed = trade.quantity if trade.side == "buy" else -trade.quantity
        turnover_notional += abs(trade.quantity * trade.price)
        if position == 0 or (position > 0) == (signed > 0):
            new_position = position + signed
            if new_position != 0:
                average_cost = (position * average_cost + signed * trade.price) / new_position
            else:
                average_cost = Decimal("0")
            position = new_position
        else:
            was_long = position > 0
            closed = min(abs(signed), abs(position))
            direction = Decimal("1") if was_long else Decimal("-1")
            closed_results.append((trade.price - average_cost) * closed * direction)
            position += signed
            if position == 0:
                average_cost = Decimal("0")
            elif (position > 0) != was_long:
                # The trade flipped the position. The remaining units opened
                # at this trade price, so the average cost resets.
                average_cost = trade.price

    win_rate = None
    if closed_results:
        wins = sum(1 for value in closed_results if value > 0)
        win_rate = wins / len(closed_results)
    exposure = bars_in_market / len(bars) if bars else 0.0
    turnover = float(turnover_notional / initial_capital) if initial_capital > 0 else 0.0
    return {
        "buy_and_hold_return": buy_and_hold,
        "win_rate": win_rate,
        "exposure": exposure,
        "turnover": turnover,
    }


def _optional_metric(value: float) -> float | None:
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


def compute_metrics(
    *,
    equity_curve: list[tuple[object, Decimal]],
    initial_capital: Decimal,
    final_equity: Decimal,
    trade_count: int,
    timeframe: str,
    market: str = "crypto",
) -> dict:
    """Compute performance metrics from the equity curve.

    Research metrics are ``float64``. Undefined ratios (for example Sharpe
    with zero volatility) are stored as ``None``.
    """
    periods_per_year = periods_per_year_for(timeframe, market)
    initial = float(initial_capital)
    equities = [float(value) for _, value in equity_curve]
    final = float(final_equity)

    returns: list[float] = []
    previous = initial
    for value in equities:
        if previous > 0:
            returns.append(value / previous - 1.0)
        else:
            returns.append(0.0)
        previous = value

    total_return = final / initial - 1.0
    path = [initial, *equities]
    if min(path) <= 0:
        drawdown = 1.0
    else:
        drawdown = max_drawdown(path)

    annualized = None
    if len(returns) >= 1 and all(value > -1 for value in returns):
        try:
            annualized = _optional_metric(
                annualized_return(returns, periods_per_year=periods_per_year)
            )
        except ValueError:
            annualized = None

    volatility = None
    if len(returns) >= 2:
        volatility = _optional_metric(
            annualized_volatility(returns, periods_per_year=periods_per_year)
        )

    sharpe = None
    sortino = None
    if len(returns) >= 2:
        sharpe = _optional_metric(sharpe_ratio(returns, periods_per_year=periods_per_year))
        sortino = _optional_metric(sortino_ratio(returns, periods_per_year=periods_per_year))

    calmar = None
    if len(returns) >= 1 and all(value > -1 for value in returns) and drawdown > 0:
        try:
            calmar = _optional_metric(calmar_ratio(returns, periods_per_year=periods_per_year))
        except ValueError:
            calmar = None

    return {
        "periods_per_year": periods_per_year,
        "initial_capital": _money_string(initial_capital),
        "final_equity": _money_string(final_equity),
        "total_return": total_return,
        "annualized_return": annualized,
        "annualized_volatility": volatility,
        "max_drawdown": drawdown,
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "calmar_ratio": calmar,
        "number_of_trades": trade_count,
    }


def _money_string(value: Decimal) -> str:
    return format(Decimal(value).quantize(Decimal("0.0000000001")), "f")


def resample_bars(bars, timeframe: str) -> list:
    """Aggregate bars into a higher timeframe.

    The bucket start is aligned to the Unix epoch. Open is the first open,
    close is the last close, high/low are extremes, and volume is summed.
    """
    if timeframe not in TIMEFRAME_MINUTES:
        raise BacktestInputError(f"Unknown timeframe: {timeframe}.")
    minutes = TIMEFRAME_MINUTES[timeframe]
    buckets: dict[int, dict] = {}
    order: list[int] = []
    for bar in bars:
        epoch_minutes = int(bar.timestamp.timestamp() // 60)
        key = (epoch_minutes // minutes) * minutes
        volume = Decimal(getattr(bar, "volume", 0) or 0)
        if key not in buckets:
            buckets[key] = {
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": volume,
            }
            order.append(key)
        else:
            row = buckets[key]
            row["high"] = max(row["high"], bar.high)
            row["low"] = min(row["low"], bar.low)
            row["close"] = bar.close
            row["volume"] += volume
    result = []
    for key in order:
        row = buckets[key]
        timestamp = datetime.fromtimestamp(
            key * 60, tz=bars[0].timestamp.tzinfo
        )
        result.append(
            Bar(
                timestamp=timestamp,
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
            )
        )
    return result


def align_signals(
    execution_bars,
    signal_bars,
    signal_values,
    *,
    signal_timeframe: str,
) -> list[int]:
    """Map higher-timeframe signals onto execution bars without look-ahead.

    A signal bar is usable only after it closes. The returned list fits
    ``simulate`` input: the value at index ``i - 1`` is executed at bar ``i``.
    """
    if signal_timeframe not in TIMEFRAME_MINUTES:
        raise BacktestInputError(f"Unknown timeframe: {signal_timeframe}.")
    if len(signal_bars) != len(signal_values):
        raise BacktestInputError("Signals must have one entry per candle.")
    duration = timedelta(minutes=TIMEFRAME_MINUTES[signal_timeframe])
    closes = [
        (bar.timestamp + duration, int(value))
        for bar, value in zip(signal_bars, signal_values)
    ]
    aligned = [0] * len(execution_bars)
    cursor = 0
    last_signal = 0
    for index in range(1, len(execution_bars)):
        cutoff = execution_bars[index].timestamp
        while cursor < len(closes) and closes[cursor][0] <= cutoff:
            last_signal = closes[cursor][1]
            cursor += 1
        aligned[index - 1] = last_signal
    return aligned

DEFAULT_SESSIONS = {
    "equity": (dt_time(9, 30), dt_time(16, 0)),
    "etf": (dt_time(9, 30), dt_time(16, 0)),
    "index": (dt_time(9, 30), dt_time(16, 0)),
    "forex": (dt_time(0, 0), dt_time(23, 59, 59)),
}

def in_session(timestamp, market: str = "crypto", tz: str = "UTC") -> bool:
    """Return True when ``timestamp`` falls inside the market session."""
    market = (market or "crypto").lower()
    if market == "crypto":
        return True
    session = DEFAULT_SESSIONS.get(market)
    if session is None:
        return True
    try:
        zone = ZoneInfo(tz or "UTC")
    except Exception:  # noqa: BLE001
        zone = ZoneInfo("UTC")
    if getattr(timestamp, "tzinfo", None) is None:
        timestamp = timestamp.replace(tzinfo=dt_timezone.utc)
    local = timestamp.astimezone(zone)
    if local.weekday() >= 5:
        return False
    open_time, close_time = session
    wall = local.timetz().replace(tzinfo=None)
    return open_time <= wall <= close_time

def filter_session_bars(bars, market: str = "crypto", tz: str = "UTC") -> list:
    """Keep only bars that fall inside the market session."""
    if (market or "crypto").lower() == "crypto":
        return list(bars)
    return [bar for bar in bars if in_session(bar.timestamp, market, tz)]
