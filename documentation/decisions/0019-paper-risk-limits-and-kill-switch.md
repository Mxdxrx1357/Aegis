# ADR 0019: Paper Risk Limits and Kill Switch

## Status

Accepted.

## Context

Paper accounts could place orders with no size limit. A strategy link could
trade an account with no loss cap. A workspace also had no single control to
stop every automatic link during an incident. Risk controls must work for both
manual orders and automatic link orders.

## Decision

1. **Account risk limits.**
   - `PaperAccount` has three optional `Decimal` fields:
     `max_order_value`, `max_position_value` and `daily_loss_limit`.
   - An empty field means no limit. A set limit must be greater than zero.
     Database check constraints enforce this rule.
   - `max_order_value` limits the notional value of one order
     (`quantity * price`). The server uses the latest close for market orders
     and the limit price for limit orders.
   - `max_position_value` limits the market value of one instrument position
     (`(held + order quantity) * price`).
   - `daily_loss_limit` compares current equity with equity at 00:00 UTC. The
     server rebuilds day-start cash and positions from fills before midnight
     and values positions at the latest candle close at or before midnight.
   - The checks run in `place_order` and again in `_fill_order`. Sells are
     allowed so a user or link can reduce risk. New buys are blocked when a
     limit is broken. A pending limit order that breaks a limit at fill time
     becomes rejected with the reason.

2. **Kill switch.**
   - `PaperTradingControl` is one row per workspace (created on first use). It
     stores `auto_trading_paused`, `paused_at` and `paused_by`.
   - While paused, `process_new_candles` and the catch-up task skip every
     link in the workspace. Links keep their `last_candle_at`.
   - On resume, active links set `last_candle_at` to the newest stored candle.
     Candles that arrived during the pause are not traded later.
   - Audit events: `paper_trading.paused` and `paper_trading.resumed`.

3. **API.**
   - `PATCH /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/`
     sets or clears the three risk limit fields. Owners, admins and members
     write; viewers read.
   - `GET /api/v1/workspaces/{workspace_id}/paper/control/` reads the kill
     switch state.
   - `POST /api/v1/workspaces/{workspace_id}/paper/control/` with
     `{"auto_trading_paused": true|false}` pauses or resumes all automatic
     links. Owners, admins and members write.
   - `POST .../paper/accounts/` accepts the three limits when it creates an
     account.
   - Audit event: `paper_account.risk_limits_updated`.
   - `PATCH .../strategies/{link_id}/` with `is_active: true` on a paused link
     also starts again at the newest stored candle.

4. **UI.**
   - The paper page shows a kill switch card with a pause or resume button.
   - The account card shows a risk limit form. Empty inputs clear a limit.

## Consequences

- Existing accounts need no data change; all new limits default to empty.
- A daily loss limit is measured in account currency using stored candle
  closes. It does not fetch live prices.
- The kill switch stops automatic links only. Manual orders stay available.
- A sell order is never blocked by the position or daily loss limit, because
  reducing exposure lowers risk.
- Tests in `tests/test_paper_risk_and_reliability.py` cover the service rules,
  API permissions, audit events and kill switch behavior.
