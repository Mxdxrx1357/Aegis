# 0075 - Unified event journal and deterministic replay

## Status

Accepted (Phase 12 follow-up - reliability and correctness).

## Context

Paper trading, risk decisions, market-data ingestion and the account ledger
each kept their own history: order lifecycle rows in `PaperOrderEvent`,
risk decisions in `PaperRiskDecision`, fills in `PaperFill`, cash movements
in `PaperLedgerEntry` and candles in `Candle`/`CandleRevision`. Nothing
tied a strategy signal to the order it caused or to the risk decisions, fills
and ledger entries that followed, and there was no single ordered stream that
could be replayed to check whether the stored account and order state matches
the events Aegis actually recorded. Recovery and incident checks therefore
had to consult several tables and trust their current values.

## Decision

Add a dedicated `apps.journal` app with one append-only `JournalEvent`
table:

- **Ordering and identity.** Rows are ordered by the auto-incrementing `id`.
  Each row also has a stable public `event_id` (UUID). When a writer passes
  an `event_key`, the id is derived deterministically (`uuid5` in a fixed
  namespace), so a retry or duplicate delivery resolves to the same row. A
  unique constraint on `(source, event_type, event_key)` for non-empty keys
  is the database backstop. Rows are append-only: `save()` refuses updates
  and `delete()` raises; only `processing_status`, `processed_at` and
  `error` may be updated through `mark_event`.
- **Shape.** Every row has a dotted `event_type` (for example
  `order.filled`, `fill.recorded`, `risk.decision`,
  `strategy.signal`, `ledger.entry.recorded`, `account.reset`,
  `market.candles.ingested`), a `schema_version`, `source`,
  `occurred_at`, `received_at`, optional `workspace`,
  `correlation_id`, `aggregate_type`/`aggregate_id`, a JSON `payload`
  and a processing status (`recorded`, `processed`, `failed`). Payloads
  are normalised by `json_safe`: decimals become canonical strings
  (`100.5000` -> `100.5`), datetimes become UTC `...Z` strings and ids
  become strings, so replay does not depend on floating point or database
  rounding.
- **Correlation.** `PaperOrder` gains a `correlation_id`. `place_order`
  generates one when the caller does not supply it; strategy links derive a
  deterministic id from the link and candle timestamp, so a retried candle
  maps to the same correlation id. The placement and fill risk decisions, all
  order lifecycle events, the fill event and its ledger entry share that id.
- **Write path.** Hooks mirror the existing tables inside the business
  transaction: `oms.record_order_event` writes `order.<event_type>`,
  fill recording writes `fill.recorded`, `ledger` writes
  `ledger.entry.recorded`, `risk_log` writes `risk.decision`,
  strategy link processing writes `strategy.signal` before placing any
  order, account reset writes `account.reset`, and candle ingestion writes
  `market.candles.ingested` once per effective batch (inserted or revised
  bars), keyed by a SHA-256 of the canonical payload so an identical
  redelivery is a no-op. Because hooks run in the same transaction, a rolled
  back order also rolls back its journal rows. Market events carry no
  workspace and are therefore outside workspace-scoped replay.
- **Deterministic replay.** `apps.journal.replay` loads rows in `id`
  order, renders each as canonical JSON (sorted keys, stable separators) and
  computes a SHA-256 digest over the JSON lines. Replay derives order state
  (status from `order.*` target status, filled quantity and fill count from
  `fill.recorded`) and account state (cash running sum and the
  `balance_after` chain from ledger events; `account.reset` clears prior
  state) from the journal alone. The same rows always produce the same digest
  and state regardless of input order; replay does no network access and
  never writes.
- **Verification.** `compare_journal_to_database` reconciles derived state
  against the stored paper tables and reports `account_not_journaled`,
  `cash_mismatch`, `ledger_entry_count_mismatch`, `order_not_journaled`,
  `status_mismatch`, `filled_quantity_mismatch`, `fill_count_mismatch`
  and `journal_order_missing`, plus internal journal anomalies
  (`ledger_balance_mismatch`, `duplicate_initial_deposit`,
  `initial_deposit_mismatch`). `python manage.py replay_journal` prints
  the digest and derived state, can scope by workspace, account, correlation
  id, event type or time range, and `--verify` exits non-zero when the
  journal and the paper tables disagree.

## Consequences

One ordered, append-only stream now answers what happened and in what order,
and every strategy decision can be followed through its risk decisions,
orders, fills and ledger entries by correlation id. A mismatch between the
journal and the stored tables is detectable with a command and in tests, which
is the basis for the reconciliation and fault-injection work that follows.

The journal duplicates data that still lives in the specialized tables, so
each hooked write costs one extra insert. Existing orders and accounts created
before the journal are reported as `order_not_journaled` or
`account_not_journaled` by `--verify`; that is expected for pre-journal
development data and is not an error in new data. The journal has no
retention command yet, so it grows with activity and needs pruning once it
has been running for a while. Append-only is enforced at the model layer, not
by database permissions: an operator with direct SQL access can still rewrite
rows, and tamper evidence for the journal has the same residual limit as the
audit hash chain (ADR 0072).
