# 0086 - Scheduled market-data provider drift self-check

## Status

Accepted (Phase 12 follow-up - live provider safety).

## Context

ADR 0084's conformance suite proves every adapter against hand-built
in-memory payloads, and ADR 0085 chooses providers from the registry. Neither
notices when a real provider changes its answer: a renamed field, a payload
that is no longer a list, rows outside the requested window, timestamps that
lose their timezone or rows out of order. Without a check, such drift shows
up as bad candles or failed syncs rather than as a named provider problem.

## Decision

- **Probe and validate without writing.** `apps.markets.provider_health`
  asks each registered provider for a tiny recent window (the last closed bar
  and the two before it) using an unsaved `Instrument` chosen for the
  provider: `BTCUSDT` 1h on Binance and Kraken, `AAPL` 1d on Stooq, and for
  any other registered provider a probe derived from its declared
  capabilities. `validate_provider_records` checks the answer against the
  adapter contract: a list, non-empty, every row a `CandleRecord` with a
  timezone-aware UTC timestamp aligned to the timeframe, inside the inclusive
  window, strictly ascending with no repeated timestamp and valid under
  `validate_record`. The probe never saves candles or instruments.
- **Failures are findings, not crashes.** `probe_provider` also checks that
  the adapter labels rows with its registered `provider_name`; a provider
  error, an unexpected exception, a blank or mismatched name, an empty
  answer and a contract violation each produce a non-`ok` result with the
  problems listed.
- **Workspace alerts.** `check_provider_contracts` probes every registered
  provider (one failing provider never stops the others). For each active
  workspace it raises a `service_health` alert with source type
  `market_data_provider` and source id equal to the provider name when the
  probe fails, refreshing the same open alert on repeated failures, and
  resolves it on the next clean probe.
- **Schedule.** The `apps.markets.tasks.check_market_providers` task
  (`restart`-safe, in the maintenance queue) runs every six hours from Beat
  and can be disabled with `MARKET_DATA_PROVIDER_CHECK_ENABLED=false`. The
  job ledger records each run and the scheduled-job liveness check treats it
  like any other scheduled job.

## Consequences

- Provider payload drift or an unreachable provider surfaces within one
  scheduled interval as a named service health alert in every active
  workspace, and clears itself when the provider answers cleanly again.
- The check makes one small public request per provider every six hours; no
  API key is used and no row is written to shared market data.
- `backend/tests/test_provider_drift_check.py` covers the contract
  validation rules, probe request and window selection for shipped and
  custom providers, clean/drift/error outcomes, alert raising, refresh and
  resolution per active workspace, the disabled setting and Beat registration.