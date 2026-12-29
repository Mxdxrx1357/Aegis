# 0079 - Independent paper risk engine with injected account metrics

## Status

Accepted (Phase 12 follow-up - autonomous paper operation).

## Context

The paper order risk gate (account, strategy-link and workspace portfolio
limits) lived as private helpers inside `apps/paper_trading/services.py`
alongside order placement, strategy links, reconciliation and the ledger.
Those helpers reached directly for service helpers such as `held_quantity`,
`_daily_loss` and `account_drawdown`, so the gate could only be exercised
through the whole service module and any refactor of the service layer could
change limit evaluation without touching a risk file. The gate also had no
stated independence boundary: it could freely import the OMS or strategies.

## Decision

- **New module `apps/paper_trading/risk_engine.py`.** It owns
  `RiskBlocked`, account, strategy-link and portfolio limit evaluation, the
  workspace exposure inputs and totals, and the order and fill enforcement
  helpers that append the risk decision. It imports only models, `risk_log`,
  `apps.risk`, market/workspace models and the standard library. It imports
  no paper-trading service, OMS, ledger, strategy, backtesting, broker or
  analytics module (including lazily inside functions); this is enforced by
  an AST test.
- **Metrics are injected.** `account_risk_evaluation`,
  `link_risk_evaluation`, `portfolio_limit_evaluation`, `evaluate_order_risk`,
  `enforce_order_risk` and `enforce_fill_risk` take a keyword-only `metrics`
  adapter with three methods: `current_quantity(account, instrument)` (signed
  net quantity), `daily_loss(account)` and `drawdown(account)` (peak equity,
  drawdown percent, whether the limit is reached). `RiskMetrics` documents
  the protocol. The engine never reaches for a service helper to obtain
  them, and the metrics are only requested when a limit needs them (for
  example daily loss is not computed when the account has no daily-loss
  limit).
- **The service layer keeps the same entry points.**
  `apps.paper_trading.services` defines `RISK_METRICS`, a small adapter backed
  by its live `held_quantity`, `_daily_loss` and `account_drawdown` functions,
  and keeps thin wrappers named `_evaluate_order_risk`, `_enforce_order_risk`
  and `_enforce_fill_risk` that delegate with the adapter. `RiskBlocked`,
  `_workspace_exposure_inputs`, `_exposure_totals` and `_record_blocked_fill`
  are aliases of the engine objects. Existing call sites in `place_order`,
  `process_pending_orders`, `process_new_candles` and `portfolio_snapshot`
  are unchanged, so patch points such as `services._enforce_order_risk` and
  imports such as `_workspace_exposure_inputs` continue to work, and the
  live metrics are still resolved at call time from the service module.
- **Behaviour is unchanged.** Messages, error codes, escalation order across
  scopes (`account`, `strategy_link`, `portfolio`), the risk-reducing
  exemption, placement versus fill decisions and the rule that a blocked fill
  writes no row until `record_blocked_fill` is called are identical.

Proof tests live in `backend/tests/test_risk_engine_independence.py`: a
static AST check that the module imports none of the forbidden layers, a
check that every metrics consumer takes a `metrics` argument and the module
code names no service metric helper, pure unit tests that drive account and
link evaluation with a stub metrics object (including risk-reducing orders
and missing limits), database tests that prove `evaluate_order_risk`,
`enforce_order_risk` and the fill path record decisions correctly while
metrics stay stubbed, and a test that the `services` adapter still consults
the patched live `held_quantity`, `account_drawdown` and `_daily_loss`.
Existing risk, portfolio, OMS, reconciliation, safety-pause and acceptance
suites run unchanged against the refactored module.

## Consequences

- Limit evaluation can be reasoned about and unit-tested without the service
  module: a stub metrics object is enough. Any accidental import of the
  service, OMS or strategy layer fails the independence test.
- The service layer remains the single owner of how metrics are computed
  (held quantity from fills, daily loss from the UTC day baseline, drawdown
  including its peak-equity update side effect), and the wrappers keep the
  existing patch points stable.
- Adding a new account metric to the gate means extending the `RiskMetrics`
  protocol, the `services.RISK_METRICS` adapter and the stub in the new test
  module; forgetting the adapter is a runtime attribute error in the
  wrappers' own tests, not a silent fallback.