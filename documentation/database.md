# Project Aegis — Database Design

PostgreSQL is the production database. SQLite is used only for schema tests.

## 1. Rules

1. Financial values use `Decimal`, never binary floating-point.
2. All timestamps are stored in UTC. Django runs with `USE_TZ = True`,
   `TIME_ZONE = "UTC"`.
3. Historical candles are unique on `(instrument, timeframe, timestamp)`.
4. Strategy versions are immutable once used in a backtest.
5. Every user-owned resource is scoped to a workspace. Shared market data is
   the exception: instruments and candles are not duplicated per tenant.
6. Market data is shared where licensing permits.

## 2. Entities

| Entity | Purpose | Scope | State |
| --- | --- | --- | --- |
| User | Authentication | global | Implemented (milestone 3) |
| Workspace | Tenant isolation | global | Implemented (milestone 3) |
| Membership | Workspace permissions | workspace | Implemented (milestone 3) |
| Instrument | Tradable asset definitions | shared | Implemented |
| Candle | Historical OHLCV data | shared | Implemented |
| Strategy | Strategy metadata | workspace | Implemented (milestone 5) |
| StrategyVersion | Versioned algorithm definitions | workspace | Implemented (milestone 5) |
| StrategyState | Latest persisted state per strategy version | workspace | Implemented |
| SandboxSlot | Active sandbox run slot per workspace | workspace | Implemented |
| SandboxRunRecord | Runner service quota, audit and run history record | workspace | Implemented |
| BacktestRun | Simulation results | workspace | Implemented (milestone 6) |
| PaperAccount | Virtual trading accounts | workspace | Implemented (milestone 7) |
| PaperOrder | Simulated orders | workspace | Implemented (milestone 7) |
| PaperFill | Simulated executions | workspace | Implemented (milestone 7) |
| PaperStrategyLink | Strategy version linked to a paper account | workspace | Implemented |
| WorkspacePortfolioLimits | Workspace exposure, allocation and daily loss limits | workspace | Implemented |
| WorkspaceNotificationSettings | Alert email and webhook settings | workspace | Implemented |
| AlertDelivery | Deduplicated outbound alert delivery record | workspace | Implemented |
| Alert | Open and resolved operations alerts | workspace | Implemented |
| AuditLog | Important user and system events | workspace | Implemented (milestone 3) |

## 3. Implemented: market data

### `Instrument`

- Primary key: UUID (safe to expose in URLs, stable across environments).
- Identity: `UNIQUE (market, exchange, symbol)`. The same ticker on two
  exchanges or in two markets is two instruments.
- Prices and quantities:
  - `tick_size`, `lot_size`, `contract_size`: `Decimal(28,10)` /
    `Decimal(36,12)`, all constrained to be greater than zero.
- `timezone`: IANA name of the venue session, default `UTC`.
- `is_active`: false for delisted or untracked instruments.
- `metadata`: JSON for venue-specific attributes. Use it sparingly; promote
  fields to columns when queries depend on them.
- Deletion is not allowed while candles exist (`on_delete=PROTECT`).

### `Candle`

- Primary key: auto-incrementing big integer. High-volume append-only data does
  not benefit from a 16-byte UUID key.
- `instrument` FK, `timeframe` (`1m, 5m, 15m, 30m, 1h, 4h, 1d, 1w, 1mo`),
  `timestamp` (start of bar, UTC).
- `open`, `high`, `low`, `close`: `Decimal(28,10)`, greater than zero.
- `volume`: `Decimal(36,12)`, greater than or equal to zero.
- `source`: provider or feed that wrote the current values, for example
  `binance`, `kraken`, `stooq`, `csv`, `binance:stream` or a caller-supplied
  label. Blank for legacy rows and unknown adapters.
- `revision`: positive integer, starts at `1` and increments only when a
  re-delivery changes OHLCV values. Identical redelivery keeps the original
  revision and source.
- Unique constraint: `(instrument, timeframe, timestamp)`.
- Check constraint `candle_valid_ohlc`:
  `low <= open`, `low <= close`, `low <= high`, `high >= open`, `high >= close`,
  all prices `> 0`.
- Check constraint `candle_non_negative_volume`.
- Check constraint `candle_positive_revision` (`revision >= 1`).
- Index on `(timeframe, timestamp)` for cross-market scans and on `source`.
- Python-level `clean()` repeats the OHLCV checks and rejects naive
  timestamps, so admin and forms give friendly errors. The database constraint
  is the final authority.

### `CandleRevision`

- `candle` FK, `revision` (the superseded revision number), `source` (who
  wrote the superseded values), superseded OHLCV, `replaced_by_source` (who
  supplied the replacement), `replaced_at`.
- Written by ingestion only when an existing candle's OHLCV values change.
  Append-only feeds and identical redelivery create no revision rows, so the
  history stays proportional to actual corrections.
- Unique constraint `(candle, revision)`; check constraint
  `candle_revision_positive_revision` (`revision >= 1`). Deleting a candle
  cascades to its revisions.

### Data-quality checks in ingestion (milestone 4)

The model blocks impossible bars. `apps.markets.ingestion` also handles:

- timestamp alignment to the timeframe grid (implemented: unaligned rows are
  rejected),
- timezone-aware UTC timestamps and `Decimal` values only (implemented),
- duplicate deliveries (implemented: upsert on the unique key),
- duplicate timestamps inside one batch (implemented: last row wins),
- bad rows are reported with a reason and are not written (implemented).

The read-only quality monitor in `apps.markets.quality` now checks stale
candles, missing bars, duplicate bars, price outliers and clock drift. Paper
fills are blocked when the recent window is not clean. The monitor endpoint is
`GET /api/v1/instruments/quality/`. See ADR 0036.

The following items still need work in provider adapters and scheduled jobs:

- older gaps beyond the scheduled sync lookback,
- corporate actions for equities,
- exchange sessions and holidays.

## 4. Implemented: identity and tenancy

### `User` (`accounts`)

- Custom user model (`AUTH_USER_MODEL = "accounts.User"`), primary key UUID.
- `email`: login identifier, `UNIQUE`, stored lowercase. A unique constraint
  on `Lower("email")` makes uniqueness case-insensitive.
- `full_name` (optional), `is_active`, `is_staff`, `is_superuser`,
  `date_joined`, `created_at`, `updated_at`.
- Password is hashed with Django's default hasher. No plain-text password is
  stored.

### `Workspace` (`workspaces`)

- Primary key UUID. `name`, unique `slug` (max 63), `created_by` FK to User
  (`PROTECT`), `is_active`, timestamps.
- Check constraints `workspace_name_not_empty` and `workspace_slug_not_empty`.
- Deleting the creator is blocked while the workspace exists.

### `Membership` (`workspaces`)

- Links `user` and `workspace` with a `role` (`owner`, `admin`, `member`,
  `viewer`), default `member`.
- `UNIQUE (workspace, user)` named `membership_unique_workspace_user`.
- Check constraint `membership_valid_role` limits the role values.
- Index on `(user, role)`.
- Both foreign keys use `CASCADE`: deleting a workspace or a user removes the
  membership.

### `AuditLog` (`workspaces`)

- Append-only. `workspace` FK (`CASCADE`), optional `actor` FK (`SET_NULL`),
  `action`, `target_type`, `target_id`, JSON `metadata`, `created_at` (UTC).
- Check constraint `audit_log_action_not_empty`.
- Ordered newest first.
- Services call `apps.workspaces.services.record_audit_event`. The current
  events are `workspace.created`, `workspace.member_added`,
  `strategy.created`, `strategy.version_added`, `backtest.completed`,
  `backtest.failed`, `paper_account.created`, `paper_order.placed`,
  `paper_order.filled`, `paper_order.rejected`, `paper_order.cancelled`,
  `paper_strategy_link.created`, `paper_strategy_link.updated` and
  `paper_strategy_link.deleted`.

### `AlertDelivery` and `WorkspaceNotificationSettings` (`workspaces`)

- `WorkspaceNotificationSettings` stores one row per workspace with
  `email_enabled`, an optional `webhook_url`, optional UTC
  `quiet_hours_start` and `quiet_hours_end`, and `email_min_severity` and
  `webhook_min_severity` (`info`, `warning`, `critical`).
- `AlertDelivery` stores one outbound email or webhook attempt per alert,
  event (`opened`, `resolved`) and recipient. A unique constraint on those
  fields deduplicates repeated alert updates and resolve calls. Status is
  `pending`, `sent`, `retrying`, `deferred` or `failed`. It also records
  `attempt_count`, `last_attempt_at` and `next_attempt_at`. Retries use
  exponential backoff and quiet-hour rows become due when quiet hours end.
  See ADR 0033 and ADR 0035.
- Alert kinds are `risk_limit`, `link_failure`, `data_quality`, `safety_pause`
  and `test`. The severity follows the kind: safety pauses are critical,
  data-quality and risk alerts are warnings, test alerts are info.

### `WorkspacePortfolioLimits` (`workspaces`)

- One row per workspace with optional positive limits: `max_gross_exposure`,
  `max_net_exposure`, `max_instrument_exposure`, `max_account_exposure`,
  `max_link_exposure` and `max_daily_loss`.
- Paper order fills read these limits while holding a workspace lock. See
  ADR 0034.

### Rules in code

- `apps.workspaces.services.create_workspace` creates the workspace and the
  owner's `owner` membership in one transaction. It builds a unique slug from
  the name when none is given.
- `apps.workspaces.services.add_member` adds a user with a role and rejects
  duplicate memberships and unknown roles.
- `raise_alert`, `resolve_alerts` and `resolve_alert` schedule deduplicated
  email and webhook delivery after commit.

## 5. Implemented: strategies (milestone 5)

### `Strategy` (`strategies`)

- Primary key UUID. `workspace` FK (`CASCADE`), `name`, `description`,
  optional `created_by` FK (`SET_NULL`), timestamps.
- `UNIQUE (workspace, name)` named `strategy_unique_workspace_name`.
- Check constraint `strategy_name_not_empty`.
- Ordered by workspace and name.

### `StrategyVersion` (`strategies`)

- Primary key UUID. `strategy` FK (`CASCADE`, related name `versions`),
  `version` (positive integer), `code` (text), `parameters` (JSON object),
  optional `created_by` FK (`SET_NULL`), `created_at` only (no `updated_at`).
- Workspace-scoped through `strategy.workspace`; there is no second workspace
  column.
- `UNIQUE (strategy, version)` named `strategy_version_unique_number`.
- Check constraints `strategy_version_positive_number` (`version >= 1`) and
  `strategy_version_code_not_empty`.
- Immutable: `save()` on a saved row raises `ValidationError` and
  `StrategyVersion.objects.update()` raises `ValidationError`. Deleting a
  strategy or workspace removes versions by cascade.
- Ordered newest version first within a strategy.

### `SandboxSlot` (`strategies`)

- Primary key UUID. `workspace` FK (`CASCADE`, related name `sandbox_slots`),
  `expires_at` (UTC, indexed), `created_at`.
- One row per active sandbox run. The service deletes the row after the run
  and removes expired rows before it checks the workspace limit. See ADR 0017.

### `SandboxRunRecord` (`strategies`)

- Primary key UUID. `workspace` FK (`CASCADE`, related name `sandbox_runs`),
  nullable `strategy_version` FK (`SET_NULL`, related name `sandbox_runs`),
  `trigger` (blank, `api`, `paper`, `broker`, `backtest` or `schedule`),
  `status` (`running`, `succeeded`, `failed`, `denied`), `error`,
  `started_at`, `finished_at`, `created_at`.
- The runner service uses these rows for concurrency and rate quotas. Every
  run also creates workspace audit events `sandbox_run.*` whose metadata
  carries the version id and trigger when set. See ADR 0032 and ADR 0050.
- Stale `running` rows older than `SANDBOX_RUNNER_STALE_AFTER_SECONDS` are
  failed with an `expired: true` audit marker by the scheduled reaper and by
  the next run in the same workspace. Expired `SandboxSlot` rows are deleted
  by the same reaper. See ADR 0052.

### `StrategyState` (`strategies`)

- Primary key is `strategy_version` (one-to-one `CASCADE`, related name
  `state`), so each version has at most one row and deleting the version or
  workspace deletes its state. `data` (JSON object, default `{}`),
  `revision` (positive integer, default 0, check constraint
  `strategy_state_revision_non_negative`) and `updated_at`.
- `clean()` rejects non-object data. Rows are created by the first accepted
  state write from a live run and cleared by the state reset endpoint, which
  writes a new revision rather than deleting the row. See ADR 0051.

### Rules in code

- `apps.strategies.services.create_strategy` strips the name and rejects
  empty or duplicate names in the same workspace.
- `apps.strategies.services.add_strategy_version` rejects empty code and
  non-object parameters, then assigns the next version number inside one
  transaction. The unique constraint is the final authority.
- Strategy code is stored as text only. It never runs in the Django process
  (ADR 0007).

## 6. Implemented: backtesting (milestone 6)

### `BacktestRun` (`backtesting`)

- Primary key UUID. `workspace` FK (`CASCADE`), `strategy_version` FK
  (`CASCADE`), `instrument` FK (`PROTECT`), `timeframe`, `start`, `end`,
  `initial_capital` `Decimal(28,10)`, `fee_rate` `Decimal(10,8)`,
  `slippage_bps` `Decimal(10,4)`, `parameters` JSON object.
- `status`: `pending`, `running`, `completed` or `failed`. `error_message`
  stores the generic sandbox message for sandbox failures.
- `metrics` JSON (floats from the analytics package), `equity_curve` JSON list
  of `{timestamp, equity}` and `trades` JSON list of
  `{timestamp, side, quantity, price, fee}`. Money values in JSON are decimal
  strings.
- Check constraints: positive initial capital, `0 <= fee_rate < 1`,
  non-negative slippage, `end > start`, valid status.
- Index on `(workspace, -created_at)`.
- A backtest is workspace-scoped directly and pins one strategy version. The
  service rejects a version from another workspace.

## 7. Implemented: paper trading (milestone 7)

### `PaperAccount` (`paper_trading`)

- Primary key UUID. `workspace` FK (`CASCADE`), `name` (unique per
  workspace), `base_currency`, `initial_cash`, `cash`, `fee_rate`,
  `is_active`, `created_by` (`SET_NULL`), timestamps.
- Pause fields: `trading_paused`, `paused_at`, `paused_by` for the manual
  kill switch, and `auto_paused`, `auto_pause_reason`, `auto_paused_at` for a
  safety pause. See ADR 0037.
- Check constraints: non-empty name, positive initial cash, non-negative cash
  and `0 <= fee_rate < 1`.

### `PaperOrder` (`paper_trading`)

- Primary key UUID. `account` FK (`CASCADE`), `instrument` FK (`PROTECT`),
  `side` (`buy`/`sell`), `order_type` (`market`/`limit`), `quantity`
  `Decimal(36,12)`, optional `limit_price` `Decimal(28,10)`, `status`
  (`pending`, `filled`, `cancelled`, `rejected`), `reject_reason`, `created_by`
  (`SET_NULL`), `created_at`, `updated_at`, `filled_at`.
- Check constraints: positive quantity, valid side/type/status,
  `(order_type = 'market' AND limit_price IS NULL) OR (order_type = 'limit' AND
  limit_price > 0)`, the stop-price rule from migration 0007, and
  `paper_order_filled_at_required` (`status != 'filled' OR filled_at IS NOT
  NULL`). `UNIQUE (account, client_order_id)` where the client id is not
  empty, and `UNIQUE (source_link, source_candle_at)` for automatic orders.
- OMS ownership (ADR 0078): after insert, only `transition_order` may save
  the row and only the columns `status`, `reject_reason`, `filled_at` and
  `updated_at`. A `client_order_id` is unique per account and an
  idempotency key: an identical retry returns the stored order, different
  order terms return a validation error.
- Indexes on `(account, -created_at)` and `(account, status)`.

### `PaperFill` (`paper_trading`)

- Primary key UUID. `order` FK (`CASCADE`), `quantity` `Decimal(36,12)`,
  `price` and `fee` `Decimal(28,10)`, `filled_at` UTC. Check constraints
  require positive quantity and price and non-negative fee. Rows are
  append-only at the model layer (ADR 0078).

### `PaperStrategyLink` (`paper_trading`)

- Primary key UUID. `account` FK (`CASCADE`), `strategy_version` FK
  (`CASCADE`), `instrument` FK (`PROTECT`), `timeframe`, positive `quantity`
  `Decimal(36,12)`, `parameters` JSON object, `is_active`, `auto_paused`,
  `auto_pause_reason`, `auto_paused_at`, `last_signal` (-1, 0, 1 or null),
  `last_candle_at` (UTC), `last_error`, `created_by` (`SET_NULL`), timestamps.
- `UNIQUE (account, strategy_version, instrument, timeframe)` named
  `paper_strategy_link_unique`.
- Check constraints: positive quantity and valid last signal.
- Scoped to the account's workspace. The service rejects a strategy version
  from another workspace. See ADR 0016.

## 8. Storage growth plan

Candles grow without bound. Start with ordinary PostgreSQL and:

- keep the unique B-tree index on `(instrument, timeframe, timestamp)`,
- consider `BRIN` indexes on `timestamp` for large tables,
- batch bulk upserts (`bulk_create(..., update_conflicts=True)`),
- evaluate partitioning by time (declarative partitioning) and TimescaleDB
  only after measuring real query and ingest performance.

## 9. Money and quantity conventions

| Data | Type |
| --- | --- |
| Prices | `Decimal(28,10)` |
| Quantities, volumes, contract sizes | `Decimal(36,12)` |
| Fees, cash balances | `Decimal(28,10)` |
| Stored rates | `Decimal(10,8)`; research metrics may use `float64` inside NumPy |

`float` is allowed inside numerical algorithms, but never for stored money,
prices, quantities or order parameters.

## 10. Migrations

- One migration per logical change. Commit migrations with the code change.
- Never edit an applied migration.
- Every schema constraint needs a test that proves it rejects bad data.
