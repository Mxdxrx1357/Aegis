"""Market data provider adapters."""

from .base import MarketDataAdapter, ProviderCapabilities, ProviderNotSupportedError
from .binance import BinanceSpotAdapter, MarketDataProviderError
from .kraken import KrakenSpotAdapter
from .registry import (
    PROVIDERS,
    ProviderSpec,
    create_adapter,
    get_provider,
    providers_for,
    register_provider,
    registered_providers,
    secondary_providers,
    select_provider,
)
from .stooq import (
    EquitiesAdapter,
    EquitiesProviderAdapter,
    StooqAdapter,
    StooqDailyAdapter,
)
from .yahoo import YahooAdapter, YahooFinanceAdapter

__all__ = [
    "MarketDataAdapter",
    "ProviderCapabilities",
    "ProviderNotSupportedError",
    "BinanceSpotAdapter",
    "KrakenSpotAdapter",
    "MarketDataProviderError",
    "StooqDailyAdapter",
    "StooqAdapter",
    "EquitiesAdapter",
    "EquitiesProviderAdapter",
    "YahooFinanceAdapter",
    "YahooAdapter",
    "PROVIDERS",
    "ProviderSpec",
    "create_adapter",
    "get_provider",
    "providers_for",
    "register_provider",
    "registered_providers",
    "secondary_providers",
    "select_provider",
]