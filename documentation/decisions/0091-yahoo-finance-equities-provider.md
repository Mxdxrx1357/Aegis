# 0091 - Yahoo Finance equities provider as the default feed

## Status

Accepted (Phase 12 follow-up - data provider reliability).

## Context

ADR 0090 added opt-in live provider smoke tests and recorded that, from the
development network, stooq.com and stooq.pl answer the adapter with an HTML
JavaScript browser-verification page instead of CSV. The Stooq adapter now
reports that clearly, but the default equities sync, repair and drift checks
still had no working feed. Yahoo Finance's public chart endpoint
(`/v8/finance/chart/{symbol}`) was reachable from the same network and needs
no API key.

## Decision

- **New adapter.** `backend/apps/markets/adapters/yahoo.py` implements
  `YahooFinanceAdapter` (`provider_name = "yahoo"`, `supports_failover =
  True`) for equities, ETFs and indices on `1d`, `1w` and `1mo`. It requests
  `interval`, `period1` and `period2`, maps the symbol from
  `instrument.metadata["yahoo_symbol"]` when present (for example `^GSPC` for
  an index) and otherwise uses the ticker with a suffix for LSE, XETRA, WSE
  and TSE listings.
- **Timestamp normalisation.** Yahoo stamps each bar at the market open
  (for example 14:30 UTC for US equities). Every row is floored to the UTC
  bar grid with `floor_to_timeframe` (00:00 UTC for `1d`, Monday 00:00 UTC
  for `1w`, day 1 for `1mo`) before window filtering, then sorted and
  deduplicated so rows satisfy the shared adapter contract. Rows with missing
  prices (halts or placeholders) are skipped; HTTP errors, invalid JSON,
  HTML challenge pages, `chart.error` payloads and missing `quote` data
  raise `MarketDataProviderError`.
- **Registry and defaults.** Yahoo is registered at priority 10 and Stooq
  at priority 20 with failover enabled. `MARKET_DATA_EQUITIES_PROVIDER` now
  defaults to `yahoo` in settings, the scheduled task helper, both
  environment templates and the docs, so an equities primary failure falls
  over to Stooq (and an operator who selects Stooq as primary fails over to
  Yahoo). The provider drift self-check has an explicit `yahoo` probe.
- **Coverage.** The shared adapter contract suite has a `YahooContractTests`
  case with fake payloads (out-of-order/out-of-window rows, market-open
  timestamps, weekly/monthly flooring, skipped null rows, HTML and
  `chart.error` payloads). Registry, drift-check and live smoke expectations
  include the new provider; a live run of `AEGIS_TEST_LIVE_PROVIDERS=yahoo`
  and `binance,kraken,yahoo` passed from the development network.

## Consequences

- Equities sync, repair and provider drift checks work again out of the box
  on networks where Yahoo is reachable while Stooq serves a browser
  challenge. Operators who need Stooq can set
  `MARKET_DATA_EQUITIES_PROVIDER=stooq`.
- Yahoo is an unofficial public endpoint without an SLA; the drift self-check
  and opt-in live smoke test are the early warning if its payload changes.
  `yahoo_symbol` in `Instrument.metadata` lets operators override index and
  non-US tickers without a code change.
- Stooq remains registered and tested; no existing rows are rewritten and no
  migration is needed.