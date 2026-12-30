"""Registry of market data providers, keyed by ``provider_name``.

Every shipped adapter declares its capabilities (markets, timeframes and, when
it is exchange specific, exchanges) and is registered here with a priority.
Scheduled tasks ask the registry which provider to use instead of importing
adapter classes directly, so:

- ``sync_binance_candles`` uses the configured crypto primary provider and
  tries every other capable provider marked as failover, in priority order,
  for each instrument and timeframe it can actually serve;
- ``sync_equities_candles`` does the same for equities providers;
- quality repair picks the highest priority provider that supports the
  instrument's market, timeframe and exchange;
- the provider cross-check picks the first capable provider that is not the
  primary one.

Adding a provider (a forex feed, a second equities source) is a
``register_provider`` call; the tasks do not change. Capability mismatches are
reported as :class:`ProviderNotSupportedError` rather than being sent to a
provider that cannot serve the request.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.markets.ingestion import ProviderNotSupportedError

from .base import MarketDataAdapter, ProviderCapabilities
from .binance import BinanceSpotAdapter
from .kraken import KrakenSpotAdapter
from .stooq import StooqDailyAdapter
from .yahoo import YahooFinanceAdapter


@dataclass(frozen=True)
class ProviderSpec:
    """One registered provider: its adapter class, capabilities and order."""

    name: str
    adapter_class: type
    capabilities: ProviderCapabilities
    priority: int
    failover: bool

    def describe(self) -> dict:
        return {
            "name": self.name,
            "priority": self.priority,
            "failover": self.failover,
            "capabilities": self.capabilities.as_dict(),
        }


PROVIDERS: dict[str, ProviderSpec] = {}


def register_provider(
    adapter_class: type,
    *,
    priority: int = 50,
    failover: bool | None = None,
) -> ProviderSpec:
    """Register an adapter class under its ``provider_name``.

    ``failover`` defaults to the class's ``supports_failover`` attribute, so a
    provider is only used for automatic failover when it opts in. Lower
    ``priority`` values are preferred when several providers can serve a
    request.
    """
    name = getattr(adapter_class, "provider_name", "")
    if not isinstance(name, str) or not name.strip():
        raise ProviderNotSupportedError(
            "A market data adapter must declare a non-empty provider_name."
        )
    capabilities = getattr(adapter_class, "capabilities", None)
    if not isinstance(capabilities, ProviderCapabilities):
        raise ProviderNotSupportedError(
            f"Provider {name!r} must declare ProviderCapabilities."
        )
    if name in PROVIDERS:
        raise ProviderNotSupportedError(f"Provider {name!r} is already registered.")
    spec = ProviderSpec(
        name=name,
        adapter_class=adapter_class,
        capabilities=capabilities,
        priority=int(priority),
        failover=(
            bool(getattr(adapter_class, "supports_failover", False))
            if failover is None
            else bool(failover)
        ),
    )
    PROVIDERS[name] = spec
    return spec


def unregister_provider(name: str) -> None:
    """Remove a provider registration. Mostly useful for tests."""
    PROVIDERS.pop(name, None)


register_provider(BinanceSpotAdapter, priority=10)
register_provider(KrakenSpotAdapter, priority=20)
# Yahoo Finance is the default equities provider; Stooq stays available as a
# failover when operators point MARKET_DATA_EQUITIES_PROVIDER at stooq or
# Yahoo is unreachable.
register_provider(YahooFinanceAdapter, priority=10)
register_provider(StooqDailyAdapter, priority=20, failover=True)


def registered_providers() -> list[ProviderSpec]:
    """Every registered provider, highest priority first."""
    return sorted(PROVIDERS.values(), key=lambda spec: (spec.priority, spec.name))


def get_provider(name: str) -> ProviderSpec:
    spec = PROVIDERS.get((name or "").strip().lower())
    if spec is None:
        raise ProviderNotSupportedError(f"Unknown market data provider: {name!r}.")
    return spec


def providers_for(
    *,
    market: str,
    timeframe: str | None = None,
    exchange: str | None = None,
) -> list[ProviderSpec]:
    """Registered providers able to serve ``market`` (and timeframe/exchange)."""
    return [
        spec
        for spec in registered_providers()
        if spec.capabilities.supports(
            market=market, timeframe=timeframe, exchange=exchange
        )
    ]


def select_provider(
    *,
    market: str,
    timeframe: str | None = None,
    exchange: str | None = None,
    exclude: tuple[str, ...] | list[str] = (),
) -> ProviderSpec:
    """Return the highest priority provider that can serve the request."""
    excluded = set(exclude)
    for spec in providers_for(
        market=market, timeframe=timeframe, exchange=exchange
    ):
        if spec.name not in excluded:
            return spec
    raise ProviderNotSupportedError(
        f"No market data provider supports {market} {timeframe or '*'} "
        f"on {exchange or 'any exchange'}."
    )


def secondary_providers(
    primary_name: str,
    *,
    market: str,
    timeframe: str | None = None,
    exchange: str | None = None,
    failover_only: bool = True,
) -> list[ProviderSpec]:
    """Capable providers other than ``primary_name``, best priority first."""
    primary = (primary_name or "").strip().lower()
    return [
        spec
        for spec in providers_for(
            market=market, timeframe=timeframe, exchange=exchange
        )
        if spec.name != primary and (spec.failover or not failover_only)
    ]


def create_adapter(name: str, **kwargs) -> MarketDataAdapter:
    """Build the adapter registered under ``name``."""
    return get_provider(name).adapter_class(**kwargs)


def adapter_capabilities(adapter) -> ProviderCapabilities | None:
    """Capabilities of an adapter instance, or ``None`` when undeclared.

    An adapter that is not in the registry and does not declare capabilities
    (for example a hand-written test fake) is treated as unrestricted: calls
    are attempted and the adapter's own errors decide the outcome.
    """
    capabilities = getattr(adapter, "capabilities", None)
    if isinstance(capabilities, ProviderCapabilities):
        return capabilities
    name = getattr(adapter, "provider_name", "")
    if isinstance(name, str) and name.strip().lower() in PROVIDERS:
        return PROVIDERS[name.strip().lower()].capabilities
    return None


def adapter_supports(
    adapter,
    *,
    market: str,
    timeframe: str | None = None,
    exchange: str | None = None,
) -> bool:
    capabilities = adapter_capabilities(adapter)
    if capabilities is None:
        return True
    return capabilities.supports(
        market=market, timeframe=timeframe, exchange=exchange
    )