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
"""

from __future__ import annotations

from apps.markets.ingestion import MarketDataAdapter, ProviderNotSupportedError

__all__ = ["MarketDataAdapter", "ProviderNotSupportedError"]