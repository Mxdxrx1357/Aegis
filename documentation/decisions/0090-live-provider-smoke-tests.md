# 0090 - Opt-in live market data provider smoke tests

## Status

Accepted (Phase 12 follow-up - data provider reliability).

## Context

The adapter conformance suite (ADR 0084), provider registry (ADR 0085) and
drift self-check (ADR 0086) are proven with fake HTTP transports, so they
cannot notice when a provider changes its real endpoint, starts blocking the
default user agent or requires browser verification. Operators need a way to
check the real public endpoints on demand without making the normal test
suite depend on the internet.

## Decision

- **Opt-in test module.** `backend/tests/test_live_provider_smoke.py` probes
  every registered provider (Binance, Kraken, Stooq) through
  `probe_provider` using `registry.create_adapter(name, timeout=...)` and the
  real public endpoints. It is skipped unless `AEGIS_TEST_LIVE_PROVIDERS` is
  set: `1` (or `all`) selects every registered provider, and a
  comma-separated list such as `binance,kraken` selects a subset.
  `AEGIS_TEST_LIVE_PROVIDER_TIMEOUT` sets the per-request timeout in seconds
  (default 10). Each provider gets one retry for a transient network blip,
  then the test fails with the probe's contract problems. Probes neither
  write candles nor touch the database (`SimpleTestCase`).
- **Wider smoke window.** `probe_window` and `probe_provider` accept an
  optional `window_bars` override; the scheduled drift check keeps the
  default `WINDOW_BARS = 3`, while the live smoke test asks for 12 bars so a
  daily equities probe still returns rows across weekends and market
  holidays. The returned rows are validated with the same
  `validate_provider_records` contract rules.
- **Stooq browser challenge.** A live run from the development network showed
  stooq.com returning HTTP 200 with an HTML JavaScript browser-verification
  page instead of CSV. `StooqDailyAdapter` now detects a payload starting with
  `<` and raises `MarketDataProviderError` saying the response was HTML
  instead of CSV, rather than the misleading "no data rows". The drift check
  therefore raises a clear service health alert when this happens in
  production. An offline contract test covers the detection.

## Consequences

- The default test suite still makes no outbound requests; the live module
  reports as one skipped test unless opted in.
- On the development network Binance and Kraken passed the live smoke test
  and Stooq failed with the browser-verification message. Until stooq.com
  serves CSV to the adapter again, equities sync, repair and drift checks
  against the default Stooq provider will fail clearly; operators can choose
  another registered equities provider or update the Stooq adapter's base URL
  to a reachable mirror.
- `backend/tests/test_market_data_adapter_contract.py` gains the browser
  challenge test; the live smoke module is documented in the README and
  deployment guide.