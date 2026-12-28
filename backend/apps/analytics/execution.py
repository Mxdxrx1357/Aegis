"""Shared execution assumptions for the simulation engines.

The vectorized research engine (``apps.analytics.vectorized``) and the
event-driven simulation engine use the same definitions for signal timing,
costs and annualisation. See ADR 0053.

Signals are target positions per bar: ``-1`` short, ``0`` flat, ``1`` long.
The signal from bar ``i`` is executed at the open of bar ``i + 1``. Slippage
moves the execution price against the trade direction and fees are charged on
traded notional.
"""

import math
from dataclasses import dataclass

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

EQUITY_TRADING_MINUTES_PER_DAY = 390  # 6.5 hours

SESSION_MINUTES = {
    "equity": EQUITY_TRADING_MINUTES_PER_DAY,
    "forex": 24 * 60,
    "crypto": 24 * 60,
}

BASE_DAYS = {"equity": 252, "forex": 260, "crypto": 365}


def periods_per_year_for(timeframe: str, market: str = "crypto") -> int:
    """Return periods per year for the given timeframe and market."""
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"Unknown timeframe: {timeframe}.")
    market = market if market in BASE_DAYS else "crypto"
    minutes = TIMEFRAME_MINUTES[timeframe]
    if timeframe == "1w":
        return 52
    if timeframe == "1mo":
        return 12
    if minutes >= 1440:
        return BASE_DAYS[market]
    session = SESSION_MINUTES[market]
    periods_per_day = session // minutes
    if periods_per_day < 1:
        periods_per_day = 1
    return BASE_DAYS[market] * periods_per_day


def _finite(value, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a finite number.") from None
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number.")
    return number


@dataclass(frozen=True)
class ExecutionAssumptions:
    """Costs and starting capital shared by the simulation engines."""

    initial_capital: float = 1000.0
    fee_rate: float = 0.0
    slippage_bps: float = 0.0

    def __post_init__(self):
        capital = _finite(self.initial_capital, "initial_capital")
        fee = _finite(self.fee_rate, "fee_rate")
        slippage = _finite(self.slippage_bps, "slippage_bps")
        if capital <= 0:
            raise ValueError("initial_capital must be greater than zero.")
        if not (0.0 <= fee < 1.0):
            raise ValueError("fee_rate must be at least 0 and less than 1.")
        if slippage < 0:
            raise ValueError("slippage_bps cannot be negative.")
        if slippage >= 10000:
            raise ValueError("slippage_bps must be less than 10000.")
        object.__setattr__(self, "initial_capital", capital)
        object.__setattr__(self, "fee_rate", fee)
        object.__setattr__(self, "slippage_bps", slippage)

    @property
    def slippage(self) -> float:
        """Slippage as a fraction of price (basis points / 10000)."""
        return self.slippage_bps / 10000.0

    def buy_price(self, price: float) -> float:
        """Execution price for a buy: price moved against the buyer."""
        return price * (1.0 + self.slippage)

    def sell_price(self, price: float) -> float:
        """Execution price for a sell: price moved against the seller."""
        return price * (1.0 - self.slippage)

    def fee(self, notional: float) -> float:
        """Fee charged on a traded notional."""
        return abs(notional) * self.fee_rate
