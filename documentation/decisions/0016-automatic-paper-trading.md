# ADR 0016: Automatic Paper Trading for Strategy Links

## Status

Accepted.

## Context

Paper trading took manual orders only. Strategy versions and paper accounts
were not connected. A workspace needs a way to let one immutable strategy
version trade one paper account when new candles arrive, without real money
or a broker.

## Decision

1. **Model.**
   - `PaperStrategyLink` joins one `PaperAccount`, one `StrategyVersion`, one
     instrument and one timeframe.
   - Fields: account (`CASCADE`), strategy version (`CASCADE`), instrument
     (`PROTECT`), timeframe, positive `quantity`, JSON `parameters`, active
     flag, `last_signal`, `last_candle_at`, `last_error`, creator and
     timestamps.
   - `UNIQUE (account, strategy_version, instrument, timeframe)`.
     Check constraints require positive quantity and a last signal of -1, 0, 1
     or null.
   - The link is workspace-scoped through its account. The service and model
     reject a strategy version from another workspace.

2. **Starting point.**
   - `create_strategy_link` sets `last_candle_at` to the latest stored candle
     for the instrument and timeframe. The link starts trading on the next new
     candle. It does not backfill old candles.

3. **Candle trigger.**
   - `ingest_candles` sends the `candles_ingested` signal after the database
     transaction commits, with only newly inserted timestamps.
   - The paper trading receiver queues the Celery task
     `run_paper_strategy_links` with the instrument, timeframe and timestamps.
     A broker outage is logged and does not fail ingestion.
   - The task calls `process_new_candles`. Tests call the service directly with
     a fake runner.

4. **Trading rule.**
   - For each active link and each candle, the link claims the bar under a row
     lock and advances `last_candle_at` only after success or a skip.
     ADR 0020 replaces the first version of this rule: failed bars now retry,
     missed bars catch up and automatic orders are idempotent per link and
     candle.
   - The runner gets the stored closes up to that candle, up to 5000 bars, and
     the link parameter overrides merged over the version defaults.
   - The last signal of the run is the target. Signal 1 keeps the link
     quantity as a long position. Signal 0 or -1 closes the position because
     paper trading is long-only.
   - Orders are market orders through `place_order`, so they fill at the
     latest stored close and use the account fee rate. The order creator is
     null because the order is automatic. Account risk limits in ADR 0019
     apply to these orders too.
   - A sandbox failure stores the generic message
     `The strategy sandbox failed.` and retries the bar. A cash, position or
     risk limit error stores the field message and advances the bar. Both are
     visible in `last_error`.

5. **API.**
   - `GET/POST /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/`
     lists links and creates a link.
   - `GET/PATCH/DELETE .../strategies/{link_id}/` reads, updates or deletes one
     link. PATCH can change `is_active`, `quantity` and `parameters`.
   - Non-members get 404. Viewers read. Owners, admins and members write. A
     version from another workspace returns 404.
   - Audit events: `paper_strategy_link.created`,
     `paper_strategy_link.updated` and `paper_strategy_link.deleted`.

## Consequences

- Strategy code still runs only in the strategy runner. Tests use
  `FakeStrategyRunner` or a small scripted runner and need no Docker.
- The link uses market orders and one fixed quantity. Signal-based sizing,
  stop orders, short selling and fill history for automatic runs are later
  work.
- Deleting an account or a strategy version removes its links by cascade.
  Existing orders and fills stay with the account until it is deleted.
