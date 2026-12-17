# ADR 0005: Binance Spot Adapter

## Status

Accepted (milestone 4).

## Context

Milestone 4 needs a real market data provider behind the `MarketDataAdapter`
interface from ADR 0004. The first adapter should need no account or API key,
return historical OHLCV bars for crypto, and be testable without a network
connection.

## Decision

1. **Provider: Binance Spot REST API, public klines.**
   - Endpoint: `GET https://api.binance.com/api/v3/klines`.
   - Parameters: `symbol`, `interval`, `startTime`, `endTime`, `limit`.
   - Public market data needs no API key and no secret.
   - The adapter covers instruments with `exchange == "BINANCE"` only. Other
     instruments raise `ValueError`.

2. **Timeframe mapping.** Aegis `1mo` maps to Binance `1M`. All other
   timeframes use the same text in both systems.

3. **Row mapping.** Each kline row is
   `[openTime, open, high, low, close, volume, closeTime, ...]` with times in
   milliseconds UTC and numbers as strings. The adapter converts prices and
   volume with `Decimal(str(value))` and timestamps to timezone-aware UTC
   `datetime` values. `CandleRecord.timestamp` is the bar open time.

4. **Pagination.** Binance returns at most 1000 bars per request. If a page is
   full, the adapter requests the next page from `last closeTime + 1` until it
   gets a short or empty page, or the window is covered. A safety limit of 200
   pages raises `MarketDataProviderError` instead of looping forever.

5. **Errors.** HTTP errors, network errors, invalid JSON, Binance error
   objects (`{"code", "msg"}`), malformed rows and unexpected payloads raise
   `MarketDataProviderError` with a short message. No error message contains a
   credential.

6. **Transport injection.** The adapter takes a `transport` callable that maps
   a URL to parsed JSON. The default transport uses `urllib.request`, so no
   new dependency is added. Tests pass a transport that reads saved sample
   responses from `backend/tests/fixtures/binance/`. Tests also patch
   `urllib.request.urlopen` to fail, so a network call cannot pass silently.

## Consequences

- Ingestion is a two-step call: `ingest_from_adapter(adapter=BinanceSpotAdapter(),
  instrument=..., timeframe=..., start=..., end=...)`.
- The adapter is synchronous and not scheduled. A Celery task and other
  providers (equities, forex, ETFs, indices) come later.
- Binance may change its API. Sample responses make the parsing tests stable;
  a live check belongs in a separate optional test, not in the default suite.
