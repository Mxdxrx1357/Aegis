# 0059 - Paper risk-decision log and unified risk gate

## Status

Accepted (M5 · Enforce risk and portfolio integrity).

## Context

Paper orders were checked against account limits, strategy-link limits and
workspace portfolio limits, but the checks raised `ValidationError` straight
from the order code without leaving a record. A manual order blocked by a
risk limit produced no audit row or alert, and strategy-runtime blocks were
only visible through the link's `last_error` and alert. In addition, fill
re-checks covered account and portfolio limits but not the strategy link's
own limits, so a pending link order placed under an older link limit could
fill after that limit was lowered.

Phase 6 requires audit trails for risk decisions, recorded risk events and a
risk layer that a strategy runtime cannot bypass.

## Decision

1. **Append-only decision rows.** New model `PaperRiskDecision` records one
   row per limit evaluation: the account (`CASCADE`), optional strategy link,
   order and instrument (`SET_NULL`), `stage` (`placement` or `fill`),
   `outcome` (`allowed` or `blocked`), side, order type, quantity and
   price, `reasons` and a `context` snapshot, plus `created_by` and
   `created_at`. Each reason is `{scope, code, message}` with scope
   `account`, `strategy_link` or `portfolio`; the code matches the
   `ValidationError` field key. The context holds the account limits and
   current quantity, daily loss and daily-loss flag, the link limits when the
   order came from a link, and, only when workspace portfolio limits are
   configured, the evaluated limits, hypothetical gross and net exposure,
   instrument, account and link exposure, workspace daily loss and whether
   the order reduced risk. Check constraints limit `stage` and `outcome`;
   `save()` refuses updates to existing rows. Rows are deleted only with
   their account.

2. **Error-returning limit helpers.** `apps.risk` now exposes
   `account_risk_limit_errors` and `strategy_link_risk_limit_errors`
   returning a dict of code to message. The existing
   `check_account_risk_limits` and `check_strategy_link_risk_limits`
   wrappers raise the same `ValidationError` as before, so broker paths and
   their callers are unchanged.

3. **One gate for placement and fills.** `paper_trading.services` evaluates
   all three scopes together in `_evaluate_order_risk`. Errors merge in
   account, strategy-link, portfolio order and the first message per code is
   kept, so existing `ValidationError` keys and message priority do not
   change. `_enforce_order_risk` runs at order placement, writes the decision
   row and raises `RiskBlocked`, a `ValidationError` subclass. At fill time
   `_enforce_fill_risk` re-evaluates account, strategy-link and portfolio
   limits, including the order's link limits, and writes the allowed row in
   the same transaction as the fill. A blocked fill raises `RiskBlocked`
   without writing; callers append the blocked row once the rejection is
   settled: limit and stop orders that cross at placement and pending orders
   rejected in `process_pending_orders` record it alongside the rejected
   order, while a market order whose whole placement rolls back records the
   block after the rollback. Because allowed fill rows and ledger entries
   share the fill transaction, a fill that fails for a non-risk reason rolls
   back its allowed fill decision with the fill.

4. **Read-only API.** `GET .../paper/risk-decisions/` lists the workspace's
   decisions newest first with `account_id`, `link_id`, `outcome`,
   `stage` and `limit` filters (default 100, clamped to 1 to 500). Any
   workspace member, including viewers, may read; non-members get 404 and
   invalid filter values get 400.

5. **Unchanged controls.** Account pauses, workspace kill switches, data
   quality checks and insufficient-cash rejections keep their existing
   behaviour. Strategy-link blocks still set `last_error` and raise a
   risk-limit alert, and rejected pending orders still raise an alert.

## Consequences

- Every limit evaluation at placement or fill leaves a row, so a filled
  manual order produces a placement row and a fill row; a blocked placement
  produces one blocked row with its reasons and limits. Order history stays
  explainable after limits, links or accounts change.
- Strategy-generated paper orders cannot skip the gate at placement or fill;
  lowering a link limit also applies to that link's pending orders.
- Decision rows accumulate per evaluation. They are removed when the account
  is deleted and are not pruned yet.
- Direct ORM edits can still bypass the gate; service functions remain the
  supported write path.
