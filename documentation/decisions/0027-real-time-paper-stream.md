# ADR 0027: Real-Time Binance Stream for Automatic Paper Trading

## Status

Accepted.

## Context

Automatic paper strategy links ran only after candle ingestion. The scheduled
sync fetched `1h` and `1d` candles every 15 minutes, and a per-minute catch-up
task retried missed bars. A link on a `1m` candle could wait minutes, and a
closed bar on any timeframe was not processed at the moment it closed.

Live trading is out of scope. Real-time here means real-time market data and
automatic paper order placement as soon as a closed candle arrives.

## Decision

1. **Websocket stream worker.**
   - `python manage.py run_realtime_paper_stream` runs a long-lived worker.
   - `apps.markets.realtime` builds Binance combined kline stream URLs, parses
     kline messages and ignores every event that is not a closed candle
     (`k.x == true`). Open candles never enter the database.
   - `apps.paper_trading.realtime` discovers `(symbol, timeframe)` pairs for
     active links on active accounts in active workspaces for active Binance
     instruments.
   - The worker checks the active stream list every
     `REALTIME_STREAM_DISCOVERY_SECONDS` (default 2). When the list changes, it
     closes the current connection and reconnects at once with the new
     combined-stream URL. It also refreshes every
     `REALTIME_STREAM_REFRESH_SECONDS` (default 60) and retries after errors
     with `REALTIME_STREAM_RECONNECT_SECONDS` (default 5) delay.
   - `BINANCE_KLINE_STREAM_URL` defaults to
     `wss://stream.binance.com:9443`.

2. **Same ingestion path as REST.**
   - A closed candle becomes a `CandleRecord` and goes through `ingest_candles`.
     The existing idempotent upsert, OHLC checks and `candles_ingested` signal
     stay unchanged.
   - The signal queues `run_paper_strategy_links` on Celery. The Celery worker
     runs the linked strategy in the Docker sandbox and places the market
     order. A broker outage is retried by the existing catch-up task.
   - A repeated or delayed candle is harmless: the link processes each
     timestamp once and orders are unique per link and candle (ADR 0020).

3. **Configuration and deployment.**
   - `websockets` is a backend dependency. Tests inject a fake async connection
     and never open a network socket.
   - The production Compose stack runs the stream worker in a `realtime`
     service next to the Celery worker and Beat. The REST sync stays as a
     backfill and gap-healing path.

## Consequences

- Paper links on `1m` and other short timeframes can trade without waiting for
  the 15-minute REST sync.
- The stream worker needs a running Celery worker to execute strategies. If
  the Celery worker or stream worker stops, Beat catch-up and the next worker
  start recover stored missed candles.
- Only Binance Spot kline streams are supported. Other exchanges need a new
  adapter and stream provider.
- Tests in `tests/test_realtime.py` cover parsing, closed-candle filtering,
  stream URL building, stream discovery, ingestion dispatch, reconnect
  behavior and immediate reconnect when the active stream list changes.
- `tests/test_realtime_integration.py` is an opt-in live test. Set
  `AEGIS_TEST_REALTIME=1` to connect to Binance, wait for a closed 1-minute
  BTCUSDT candle and confirm that it triggers a paper strategy link and a
  filled paper order. Normal test runs skip it.
