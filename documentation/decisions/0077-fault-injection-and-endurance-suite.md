# 0077 - Fault-injection matrix and endurance recovery equivalence

## Status

Accepted (Phase 12 follow-up - reliability and correctness).

## Context

The unified event journal (ADR 0075) and the scheduled reconciliation guard
(ADR 0076) made paper-trading state auditable and self-halting, and the
platform acceptance test covers one worker crash and a redelivered batch.
What was still unproven was recovery from a failure at every write point of
the order path: if a journal write fails halfway through placing or filling
an order, does the business transaction roll back completely, and does a
single retry leave exactly the same orders, fills, ledger, cash and journal
history as an undisturbed run? A partial rollback would corrupt cash or the
ledger silently, which is the failure class reconciliation is meant to catch
only after the fact.

## Decision

Add `backend/tests/test_fault_injection_endurance.py` with three proof
suites. No production behaviour changes.

- **Journal-hook fault matrix.** For each order-chain journal event in turn
  (`order.created`, `order.validated`, `order.submitted`,
  `order.acknowledged`, `ledger.entry.recorded`, `fill.recorded`,
  `order.filled`) the test patches `apps.journal.services.record_event` to
  raise a `RuntimeError` for that event type only, then places a market order.
  It requires the error to propagate, the order transaction to roll back
  completely (no order, fill, order event, trade ledger entry or order-linked
  risk decision, cash unchanged, position flat), the placement-stage
  `risk.decision` to survive as the only orphan decision with its own
  one-event correlation chain, and a single retry without the fault to
  succeed with the full nine-event correlation chain. Replay, journal
  comparison and reconciliation must all be clean afterwards.
- **Endurance recovery-equivalence run.** Two isolated environments
  (workspace, account, instrument, strategy link of quantity 2) run the same
  36-bar scripted signal schedule in the same database. The reference
  environment is never disturbed; the fault-injected environment receives ten
  faults on order-producing bars, every fault class twice: a runner
  `StrategySandboxError`, a `strategy.signal` journal failure, a crash around
  `place_order`, a crash in `_finish_link_candle` after the order committed,
  and a `fill.recorded` journal failure inside the order transaction. After
  every bar the test compares business state signatures (cash, peak equity,
  held quantity, orders keyed by source candle with status, quantity, fills,
  events and order-linked risk decisions, and the full ledger) and journal
  event-type counts. The only permitted difference is one extra placement
  `risk.decision` (row and journal event) for each order transaction that
  rolled back; the schedule asserts that exact count. Claimed-but-unfinished
  bars are retried with `PROCESSING_STALE_AFTER` patched to zero, as a later
  worker would after the stale window.
- **Scheduled partial-failure retry.** `catch_up_paper_strategy_links` runs
  through `run_scheduled_job` for two accounts while `place_order` fails on
  the second account. The job attempt is recorded as `FAILED` with a
  `next_retry_at` backoff, a rerun before the backoff is skipped without a
  new ledger row or duplicate order, and the attempt after the backoff
  abandons the stale bar claim, leaves the finished account untouched and
  completes only the pending account. Both workspaces reconcile and compare
  cleanly at the end.

The scripted runner slices the signal schedule to the length of the request
price list and delegates to `FakeStrategyRunner`, so a signal count mismatch
fails the test rather than passing silently.

## Consequences

Rollback and retry behaviour of the order path is now pinned by tests rather
than argued from the code: any future change that lets a partial order, fill,
ledger entry or journal event survive a failed write, or that makes a retry
produce an extra order or event, fails CI. The endurance run also documents
the intended semantics of each failure class, including that a retry after
`_finish_link_candle` fails uses the existing-order shortcut without rerunning
the strategy, and that a rolled-back order leaves exactly one placement risk
decision behind.

The endurance run is deterministic and in-process (fake runner, fixed
candles) and finishes in seconds; it complements, but does not replace,
`scripts/soak.py` against a live deployment and the Docker-based recovery
checks in the deployment guide. It runs on SQLite in the test suite, so
database-specific locking behaviour under PostgreSQL is not exercised here.