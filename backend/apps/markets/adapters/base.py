"""Shared contracts for market data providers.

A provider adapter turns a remote market data API into Aegis candle records.
Every adapter implements :class:`MarketDataAdapter`. New asset classes (equities,
forex, ETFs) ship as new adapters that follow this contract so ingestion,
quality checks and backtests stay provider independent.

The protocol itself lives in :mod:`apps.markets.ingestion` and is re-exported
here so both import paths name the same class. The contract is proven for
every shipped adapter by ``backend/tests/test_market_data_adapter_contract.py``:
a list of validated ``CandleRecord`` rows in ascending order inside the
requested window, UTC timestamps on the timeframe grid, a non-empty
``provider_name``, ``ValueError`` for unsupported requests, and
``MarketDataProviderError`` for provider failures.

Each shipped adapter also declares :class:`ProviderCapabilities` (which markets,
timeframes and exchanges it can serve). ``apps.markets.adapters.registry``
uses that metadata to pick the primary provider, order failover providers and
choose a repair adapter for an instrument. Adding a provider is a
registration, not an edit to the scheduled tasks.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.markets.ingestion import MarketDataAdapter, ProviderNotSupportedError

__all__ = [
    "MarketDataAdapter",
    "ProviderCapabilities",
    "ProviderNotSupportedError",
]


@dataclass(frozen=True)
class ProviderCapabilities:
    """What one market data provider can serve.

    ``markets`` holds :class:`apps.markets.models.Instrument` market values,
    ``timeframes`` holds ``Candle.Timeframe`` values and ``exchanges`` is the
    set of exchange codes the provider covers (``None`` means any exchange).
    """

    markets: frozenset[str]
    timeframes: frozenset[str]
    exchanges: frozenset[str] | None = None

    def supports(
        self,
        *,
        market: str,
        timeframe: str | None = None,
        exchange: str | None = None,
    ) -> bool:
        # Market values are stored upper case; accept either spelling.
        if str(market).upper() not in {str(item).upper() for item in self.markets}:
            return False
        if timeframe is not None and timeframe not in self.timeframes:
            return False
        if exchange and self.exchanges is not None:
            if exchange.strip().upper() not in self.exchanges:
                return False
        return True

    def as_dict(self) -> dict:
        return {
            "markets": sorted(str(market) for market in self.markets),
            "timeframes": sorted(str(timeframe) for timeframe in self.timeframes),
            "exchanges": (
                None if self.exchanges is None else sorted(self.exchanges)
            ),
        }