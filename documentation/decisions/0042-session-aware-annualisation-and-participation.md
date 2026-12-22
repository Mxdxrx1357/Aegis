# ADR 0042: Session-Aware Annualisation and Participation Limits

## Status

Accepted (idea 2 phase 1).

## Context

Backtest metrics annualise returns using periods per year. Crypto markets
trade continuously, but equities trade on sessions. Fills also assume full
size at the open, which overstates capacity in thin bars.

## Decision

1. **Session-aware periods.** `periods_per_year_for(timeframe, market)`
   accepts a market. Crypto uses 365 trading days. Equities, ETFs and
   indices use 252 trading days. The timeframe multiplier stays the same.
2. **Participation limit.** `simulate` accepts `max_participation_rate` (or
   the alias `participation_rate`). When set, each rebalance delta is
   capped to that fraction of the bar volume. Bars without volume leave the
   delta unchanged.
3. **Market impact.** `simulate` accepts `market_impact_bps` (alias
   `market_impact`). When set, execution price moves by that many basis
   points per full unit of volume traded.
4. **Partial fills.** `partial_fills` controls whether an oversized order
   fills up to the capacity or is skipped. It defaults to `True`.
5. **Defaults.** The limit defaults to `None`, so existing runs keep full
   fills. Market defaults to crypto for backward compatibility.

## Consequences

- Equity backtests report lower annualised volatility and returns when the
  same bar count is used, because fewer periods per year apply.
- Strategies that trade more than the available volume see smaller fills.
- Market impact raises execution cost for large trades relative to volume.
- Partial fills can be disabled, which skips oversized orders entirely.
- Existing tests that call `periods_per_year_for(timeframe)` still pass.
