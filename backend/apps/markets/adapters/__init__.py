"""Market data provider adapters."""

from .base import MarketDataAdapter, ProviderNotSupportedError
from .binance import BinanceSpotAdapter, MarketDataProviderError
from .kraken import KrakenSpotAdapter
from .stooq import (
    EquitiesAdapter,
    EquitiesProviderAdapter,
    StooqAdapter,
    StooqDailyAdapter,
)

__all__ = [
    "MarketDataAdapter",
    "ProviderNotSupportedError",
    "BinanceSpotAdapter",
    "KrakenSpotAdapter",
    "MarketDataProviderError",
    "StooqDailyAdapter",
    "StooqAdapter",
    "EquitiesAdapter",
    "EquitiesProviderAdapter",
]
