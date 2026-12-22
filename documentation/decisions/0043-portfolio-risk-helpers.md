# ADR 0043: Portfolio Risk Helpers

## Status

Accepted (portfolio risk phase 1).

## Context

Project Aegis needs portfolio-level risk tools beyond single-strategy metrics.
The pure analytics package is the right place for deterministic helpers.

## Decision

1. Add `value_at_risk` and `conditional_value_at_risk` to the analytics
   risk module. They use historical returns and a confidence level.
2. Add `stress_equity` to apply a one-off shock to an equity series.
3. Add `normalise_weights` and `rebalance_deltas` helpers for target
   weights and rebalancing.
4. Keep these helpers free of database or framework dependencies.

## Consequences

- Callers can compute portfolio VaR and stress scenarios from return or
  equity series.
- Target weights and rebalancing remain future work.
