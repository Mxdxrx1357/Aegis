"""Shared contracts for market data providers.

A provider adapter turns a remote market data API into Aegis candle records.
Every adapter implements :class:`MarketDataAdapter`. New asset classes (equities,
forex, ETFs) ship as new adapters that follow this contract so ingestion,
quality checks and backtests stay provider independent.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from apps.markets.ingestion import CandleRecord
from apps.markets.models import Instrument


@runtime_checkable
class MarketDataAdapter(Protocol):
    """Contract every market data provider adapter must satisfy."""

    def fetch_candles(
        self,
        *,
        instrument: Instrument,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> list[CandleRecord]:
        """Return candles for ``instrument`` between ``start`` and ``end`` (UTC)."""
        ...


class ProviderNotSupportedError(ValueError):
    """Raised when an adapter cannot serve the requested instrument."""