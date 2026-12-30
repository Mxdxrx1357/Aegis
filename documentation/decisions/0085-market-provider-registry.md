# 0085 - Market-data provider registry with capability-driven failover

## Status

Accepted (Phase 12 follow-up - research reproducibility and live readiness).

## Context

ADR 0084 gave every market-data adapter one contract, but the scheduled tasks
still imported adapter classes directly: `sync_binance_candles` built
`BinanceSpotAdapter()` and `KrakenSpotAdapter()`, `sync_equities_candles`
built `StooqDailyAdapter()`, `monitor_and_repair_market_data` built a Binance
adapter for every instrument, `cross_check_market_data` hard-coded Kraken and
a list of timeframes, and quality repair chose between Binance and Kraken by
exchange string. Failover only happened when the primary raised
`MarketDataProviderError`, so a provider that could not serve a timeframe at
all (for example Kraken has no monthly bars) was still called and counted as
a failure, and adding a forex or second equities provider meant editing each
task.

## Decision

- **Capabilities on the adapter.** Every shipped adapter declares
  `ProviderCapabilities` (`apps.markets.adapters.base`): the markets it
  serves, the timeframes it supports and, when it is exchange specific, the
  exchanges it covers. Binance serves crypto on BINANCE; Kraken serves crypto
  on any exchange and opts in to automatic failover (`supports_failover`);
  Stooq serves equities, ETFs and indices for daily, weekly and monthly bars.
- **One registry keyed by `provider_name`.** `apps.markets.adapters.registry`
  holds a `ProviderSpec` per provider (adapter class, capabilities, priority,
  failover flag). `register_provider(adapter_class, priority=..., failover=...)`
  adds a provider after checking it declares a non-empty `provider_name` and
  `ProviderCapabilities`; a duplicate or unknown name raises
  `ProviderNotSupportedError`. Lookups are `get_provider`, `providers_for`
  (filtered by market, timeframe and exchange, best priority first),
  `select_provider`, `secondary_providers` (capable providers other than the
  primary, failover ones only by default) and `create_adapter`. An adapter
  without declared capabilities and not in the registry (a hand-written test
  fake) is treated as unrestricted.
- **Tasks select through the registry.** `MARKET_DATA_CRYPTO_PROVIDER`
  (default `binance`) and `MARKET_DATA_EQUITIES_PROVIDER` (default `stooq`)
  name the primary. When failover is enabled, the tasks build every capable
  provider marked as failover, and the sync loop chooses candidates per
  instrument and timeframe: the primary when it supports the request, then
  each capable fallback in priority order. Capability mismatches skip the
  provider instead of calling it; a request no provider supports is reported
  once as a failure without any call. `fallback_used` counts every
  instrument-timeframe served by a non-primary provider, including when the
  primary was unsupported rather than failing. Equities sync gains the same
  fallback support. Sync catches `ValueError` from a primary (including
  `ProviderNotSupportedError`) as a provider failure rather than aborting the
  batch.
- **Repair and cross-check use the same metadata.** Quality repair picks the
  highest-priority provider that supports the instrument's market, exchange
  and the timeframe being repaired (so equities gaps are now repaired through
  Stooq, non-Binance crypto through Kraken). The cross-check uses the first
  capable provider other than the configured primary for each stored
  timeframe and skips timeframes no second provider serves, replacing the
  hard-coded Kraken class and timeframe tuple.

## Consequences

- Adding a provider is a `register_provider` call with an adapter class and
  its capabilities plus optional environment settings; the tasks do not
  change.
- Existing `sync_tracked_*` call signatures keep `fallback_adapter` and add
  `fallback_adapters`; tests that patched adapter classes in
  `apps.markets.tasks` now patch `create_adapter`.
- With the shipped registry, crypto sync behaves as before (Binance primary,
  Kraken fallback) except unsupported timeframes are routed to Kraken and the
  cross-check no longer requests monthly bars from Kraken. Equities sync is
  unchanged until a second equities provider opts in to failover.
- `backend/tests/test_market_provider_registry.py` covers registration,
  capability matching, ordering, unknown names, task-level primary
  configuration, registered crypto and equities failover, repair selection
  and cross-check provider choice.