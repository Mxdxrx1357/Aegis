# ADR 0014: Paper Trading Engine

## Status

Accepted (milestone 7).

## Context

Paper trading lets a workspace simulate orders and fills against shared
stored market data without real money or a broker. v0.1 needs virtual
accounts, orders, fills and positions with clear rules. Stored money and
quantities must use `Decimal` and every resource stays workspace-scoped.

## Decision

1. **Models.**
   - `PaperAccount`: workspace, name (unique per workspace), base currency,
     initial cash, cash, fee rate, active flag, creator, timestamps.
   - `PaperOrder`: account, instrument, side (`buy`/`sell`), type
     (`market`/`limit`), positive quantity, optional positive limit price,
     status (`pending`, `filled`, `cancelled`, `rejected`), reject reason,
     fill time, creator, timestamps.
   - `PaperFill`: order, quantity, price, fee, fill time. One fill per order
     in v0.1.
   - Database constraints enforce positive values, valid enum values and the
     rule that limit orders need a limit price while market orders must not
     have one.

2. **Pricing.**
   - The server uses the close of the latest stored candle for the instrument.
     Clients do not send prices. If no candle exists, the order is rejected
     with a field error.

3. **Order rules.**
   - Only long positions are supported. A sell cannot exceed the held
     quantity. A buy needs enough cash for notional plus fee.
   - Market orders fill immediately at the latest close. Fee is
     `quantity * price * account.fee_rate`.
   - A limit buy fills at its limit price when market price is at or below
     the limit. A limit sell fills at its limit price when market price is at
     or above the limit. Other limit orders stay pending.
   - A crossing limit order that fails the cash or position check is stored
     as rejected. A market order that fails the check raises a 400 error and
     no order is stored.
   - Pending orders can be cancelled. A later price move can fill them
     through `process_pending_orders`. Celery Beat runs that service every
     minute (`process-paper-pending-orders`).

4. **Positions and valuation.**
   - Positions are derived from fills with weighted average cost. Market
     value and unrealised profit use the latest stored close.
   - Account snapshots return cash, positions value and equity.

5. **API.**
   - `/api/v1/workspaces/{workspace_id}/paper/accounts/` lists accounts with
     a summary and creates an account.
   - `/accounts/{account_id}/` returns cash, positions and equity.
   - `/accounts/{account_id}/orders/` lists orders with fills and places an
     order.
   - `/accounts/{account_id}/orders/{order_id}/cancel/` cancels a pending
     order.
   - Non-members get 404. Viewers read. Owners, admins and members write.

## Consequences

- Paper trading shares market data with backtesting and never calls a broker.
- Short selling, partial fills, order reservation of cash, and multi-currency
  conversion are later work. These limits are explicit in the model checks
  and errors.
- Deleting a workspace removes its paper accounts and orders. Deleting an
  instrument is blocked while paper orders reference it.
