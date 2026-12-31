# 0093 - Live candle refresh and the paper trading terminal

## Status

Accepted (Phase 12 follow-up - paper trading UI/UX).

## Context

The `/paper` page showed every panel at once - chart, order ticket, portfolio
limits, kill switches, paper accounts, strategy links, link performance,
rebalance simulation, cash reconciliation and account tools - so the page read
like a settings screen and the order form and activity were hard to find. The
price chart only read stored candles, which on a development machine were the
generated `seed` bars written by `seed_demo`; nothing pulled fresh market data
until the scheduled sync ran. The live account stream also never reached the
browser: the view returned 406 to the `Accept: text/event-stream` header that
`EventSource` sends, and after that was fixed Next.js still buffered the
proxied stream because it gzip-compressed the response, so the "Today P&L" tile
stayed empty.

## Decision

- **Refresh on read.** `GET /api/v1/instruments/{id}/candles/?refresh=true`
  calls `apps.markets.live.refresh_recent_candles` before building the
  response. It asks the providers that can serve the series - the configured
  primary for the instrument's market first, then failover in registry
  priority order - for the newest closed bars only (`REFRESH_LOOKBACK_BARS = 4`)
  and stores them
  through the normal ingestion path, so provenance and revisions still apply.
  At most one provider refresh runs per instrument and timeframe every
  `REFRESH_MIN_INTERVAL_SECONDS = 10`. The header `X-Aegis-Candle-Status`
  reports `refreshed`, `throttled`, `timeframe`, `unsupported` or `error`.
  Provider failures never fail the read: stored candles are returned either
  way. `latest=true` selects the newest `limit` bars, oldest first.
- **History backfill command.** `python manage.py sync_candles
  [--instrument SYMBOL] [--timeframe TF] [--bars 500] [--replace]` calls
  `fetch_candle_history` for each selected (or every active) instrument and
  timeframe. `--instrument` accepts `SYMBOL` or `EXCHANGE:SYMBOL` and
  `--timeframe` is repeatable; the defaults are `5m`, `15m`, `1h`, `4h` and
  `1d`. `--replace` deletes stored rows outside the fetched window so old
  synthetic bars do not linger next to real history. Every series is
  attempted; the command raises at the end if any failed.
- **Real data for the demo.** `seed_demo` now downloads real Binance history
  for its demo crypto instruments (same default timeframes, 500 bars) and only
  falls back to deterministic generated candles, source `seed`, when no
  provider answers. `--synthetic` forces generated candles for offline runs.
- **Terminal layout.** `/paper` opens on a candlestick chart with an
  instrument picker, five timeframe buttons (`5m`, `15m`, `1h`, `4h`, `1d`), a
  Live / Reconnecting status with the time of the last successful update, and
  a compact order ticket for the chart's instrument (Buy/Sell, Market / Limit /
  Stop, quantity, 25/50/100% shortcuts, estimated total). Positions and Orders
  are tabs below. Every other panel lives in a right-hand "Extra options"
  drawer with a search box that filters sections by title, summary and
  keywords. Nothing was removed from the page's capabilities, only relocated.
- **Chart polling.** The page requests candles with `latest=true&refresh=true`
  on load, on instrument or timeframe change, and every 15 seconds while the
  document is visible; hidden tabs skip the poll. A failed poll keeps the
  candles already on screen and marks the chart as reconnecting.
- **Live account stream.** `PaperAccountStreamView` overrides
  `perform_content_negotiation` (returning the JSON renderer) so DRF no longer
  rejects `Accept: text/event-stream` with 406, and sets
  `Content-Encoding: identity` to discourage proxy compression. Because
  Next.js compresses proxied responses and buffers the chunks while doing so,
  `frontend/next.config.ts` sets `compress: false`; an HTTPS reverse proxy in
  front of the stack can still compress ordinary HTML and asset responses. The
  page keeps the latest stream snapshot's `intraday` P&L so a REST detail
  reload does not blank "Today P&L".
- **Navigation.** The app bar keeps Strategies, Backtests and Paper trading;
  Brokers and Operations move into a "More" menu.

## Consequences

- The chart needs outbound access to the configured providers. Without it,
  stored candles are still shown, the refresh status is `error` or
  `throttled`, and the next successful poll updates the chart. A new
  environment should run `sync_candles` (or `seed_demo`) once for initial
  history.
- Each open paper page makes one lightweight candle request every 15 seconds
  per tab, and the server contacts the provider at most every 10 seconds per
  instrument and timeframe regardless of how many tabs are open.
- The account stream view has a regression test that sends the browser's
  `Accept: text/event-stream` header. Other server-sent event views (brokers,
  sessions, live approval) use the same DRF pattern and still need the same
  negotiation override if they are used through `EventSource`.
- Turning off Next.js compression means `next start` does not gzip responses
  itself; deployments should keep compression on the TLS reverse proxy.