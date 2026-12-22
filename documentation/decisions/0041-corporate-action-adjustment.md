# ADR 0041: Corporate Action Adjustment Conventions

## Status

Accepted (idea 1 phase 2).

## Context

Historical prices change meaning across dividend, split and similar events.
Backtests and paper trading need comparable prices before and after the
ex-date. This ADR records the conventions used by
`apps.markets.corporate_actions`.

## Decision

1. **Scope.** Adjustment applies to bars whose timestamp date is before
   `ex_date`. Bars on or after `ex_date` keep raw prices.
2. **Dividends.** Subtract the cash dividend per share from open, high, low
   and close of pre-ex-date bars. Volume is unchanged.
3. **Splits and reverse splits.** Divide (split) or multiply (reverse split)
   open, high, low and close by the ratio for pre-ex-date bars. Multiply
   (split) or divide (reverse split) volume by the same ratio.
4. **Other events.** Mergers, spin-offs and rights issues use the same price
   and volume math as splits, with their `ratio`.
5. **Status.** Cancelled actions are ignored. Pending and applied actions are
   applied because the event is known before the ex-date.
6. **Order.** Actions are applied in ex-date order. Multiple events compound.
7. **Safety.** If an adjustment produces a non-positive price or breaks OHLC
   ordering, the row is left unchanged. A zero split ratio is ignored.

## Edge cases

- A dividend larger than the bar price leaves the row unchanged.
- A split ratio of zero is ignored.
- Reverse-split volume division uses the ratio; a zero ratio is ignored.
- Adjusted prices are checked for positive values and valid OHLC ordering.
- Corporate actions are loaded from the instrument by default during
  ingestion. Callers can override the list.
