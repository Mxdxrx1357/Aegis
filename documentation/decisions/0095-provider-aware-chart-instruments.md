# 0095 - Provider-aware chart timeframes and more demo instruments

## Status

Accepted (follow-up to ADR 0093 and ADR 0094).

## Context

The `/paper` chart offered the same instruments and the same five timeframes
to everyone. The demo seeded only BTCUSDT and ETHUSDT, so the picker was
nearly empty, and the chart offered `5m`, `15m`, `1h`, `4h` and `1d` for every
instrument. Equities providers (Yahoo Finance and Stooq) only return daily
bars, so choosing AAPL on `1h` always ended in "No candles stored for AAPL
(1h)" even though the provider could serve daily candles. The user could not
tell from the chart which timeframes an instrument can actually load.

Adding instruments exposed a second problem. `seed_demo` and the live chart
refresh both wrote provider bars on top of whatever was stored, so a series
whose history had fallen back to generated demo bars later received real bars
at a much lower price. The seam looked like a huge close-to-close price jump
and the paper data-quality guard blocked fills for that instrument (ADAUSDT
1h was seeded near 1.15 and later refreshed at 0.13).

## Decision

- **Instrument API reports usable timeframes.** `InstrumentSerializer` adds a
  read-only `available_timeframes` field: the `Candle.Timeframe` values for
  which at least one registered market data provider can serve the
  instrument's market and exchange. It is computed from the provider registry
  on each list/detail response, so adding a provider or a market-data
  capability extends it automatically. No model, migration or environment key
  changed.
- **The chart follows the instrument.** `/paper` lists only instruments with
  at least one available timeframe in the chart picker (the order ticket still
  lists every instrument), renders only the supported timeframe buttons, and
  switches to a supported timeframe (preferring `1h`, then `4h`, `15m`, `5m`,
  `1d`) when the instrument changes. The order form's default instrument and
  the chart fallback also prefer an instrument with chart data.
- **More seeded instruments with history.** `seed_demo` now seeds eight
  crypto pairs on Binance (BTCUSDT, ETHUSDT, BNBUSDT, SOLUSDT, XRPUSDT,
  ADAUSDT, DOGEUSDT, LTCUSDT) with hourly and daily candles, and nine US
  stocks and ETFs on NASDAQ (AAPL, MSFT, NVDA, TSLA, AMZN, GOOGL, META, SPY,
  QQQ) with daily candles. Each series is filled from the real providers first
  and falls back to the existing deterministic generated bars only when no
  provider answers (or with `--synthetic`). A series with fewer bars than its
  minimum is topped up, so an instrument that earlier had only a handful of
  candles (AAPL had three) is filled in. BTCUSDT stays the first seeded
  instrument used for the demo orders, strategy link and backtest.
- **Generated bars are never mixed with provider bars.** A series is either
  entirely provider history or entirely generated demo bars:
  - `seed_demo` fetches real history with `replace=True`, so the series
    becomes exactly the provider window. A generated fallback replaces the
    stored series (inside one transaction) instead of being layered on it, and
    every run retries a generated series, so the next run with a reachable
    provider upgrades it to real history. A generated series is left as it is
    when the provider still answers nothing.
  - `refresh_recent_candles` (the chart's `refresh=1` path) detects a series
    holding `seed` bars and replaces it with provider history (240 bars, or
    180 for daily) rather than appending the newest bars to it. If the
    provider returns no history, the generated series is kept and the refresh
    reports an error. `fetch_candle_history(replace=True)` deletes nothing
    when the provider returns no bars.
- **Clearer empty state.** When an instrument has only one timeframe the empty
  message no longer suggests picking another timeframe; multi-timeframe
  instruments keep the existing hint.
- **Kill switch race.** The paper page now ignores a `GET .../paper/control/`
  answer that a newer pause or resume click has superseded. Before, the slow
  first read could land after the click and flip the button back to the old
  state even though the workspace had been paused or resumed.

## Consequences

- US stock and ETF charts open on daily candles and show a single `1d`
  button; crypto pairs keep the five intraday and daily buttons.
- Instruments whose symbol a provider cannot resolve (hand-added tickers or
  test instruments) still appear in the chart picker when their market and
  exchange are supported; until data arrives their chart shows the empty
  message, with the pick-another-timeframe hint only when the instrument has
  more than one timeframe.
- Re-running `seed_demo` on an existing demo database adds the new
  instruments and fills missing history without duplicating rows. A demo
  database whose history fell back to generated bars is repaired the same way:
  one more `seed_demo` run, or opening the chart, replaces those series with
  provider history.