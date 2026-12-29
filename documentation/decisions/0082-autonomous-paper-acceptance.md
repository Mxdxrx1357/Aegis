# 0082 - Autonomous paper acceptance suite

## Status

Accepted (Phase 12 follow-up - autonomous paper operation).

## Context

The platform acceptance suite (ADR 0074) drives the paper workflow by
calling services directly. Autonomous paper operation adds scheduled tasks
that Celery Beat runs on its own timers: catch-up, pending-order sweep,
safety pauses, reconciliation guard (ADR 0075), link lag, drift, risk alerts,
execution anomalies and equity snapshots. Each piece has focused tests, and
the operator status (ADR 0081) summarises them, but nothing proved the loop
end to end through the task entry points and the job ledger, with market
data arriving bar by bar and the read-only status consulted after every
stage.

## Decision

Add `backend/tests/test_paper_autonomous_acceptance.py`: an acceptance suite
that drives the workspace only through the nine scheduled paper tasks (the
same callables Beat invokes, so every run goes through `run_scheduled_job`
and its ledger) plus the normal operator actions (placing a resting limit
order, resuming a link, pulling and releasing the workspace kill switch,
tampering with and repairing stored cash). After each stage it asserts on
`paper_operations_status`. A deterministic momentum runner is injected by
patching `get_runner`; one-minute bars are aligned to the current minute so
the data-quality gate stays healthy.

Five scenarios:

1. **Healthy loop.** Six bars move through a rise, a peak and a fall while
   every scheduled job runs each bar. A resting buy limit placed mid-run
   stays `pending` (counted in the status `open_orders`) and is filled at its
   limit price by the pending-order sweep on the falling bar, then closed by
   the link's next flat signal. The status is `ok` after every bar; all nine
   paper jobs are tracked, succeeded, not overdue and not stale; alerts,
   issues and paused accounts are empty; reconciliation reports a successful
   run; both accounts reconcile cleanly and have equity snapshots.
2. **Worker restart mid-catch-up.** Only catch-up has run when a worker
   claims the next bar for one link and dies: the bar claim is left stale
   and a `running` job row carries an expired lease. Five minutes later the
   status is `halted` with `job_overdue` (critical), `job_stale` and
   `link_processing_stale`. `maintain_scheduled_jobs` reaps the lease
   (abandoned, error recorded) and the status downgrades to `degraded` with
   only the stale claim. The restarted catch-up run records attempt 2,
   reclaims the stale claim and processes the bar for both links exactly
   once; after the rest of the tick's jobs run the status is `ok`, and
   re-running catch-up adds no orders or fills.
3. **Reconciliation halt and repair.** Stored cash is reduced by 100; the
   reconciliation job pauses that account before the next catch-up, so its
   link skips the bar while the other account trades. The status is
   `halted` with `account_reconciliation_paused` (with the pause reason),
   `open_critical_alerts`, the paused account listed under
   `reconciliation.paused_accounts` and a successful reconciliation job.
   A further bar is traded only by the healthy account. Restoring the cash
   lets the next reconciliation run resume the account, resolve the alert,
   audit the resume, move the link to the newest stored candle and return
   the status to `ok`; the halted bars are never traded and the account
   trades again on the next bar.
4. **Stalled catch-up.** Five bars arrive with no catch-up processing. Three
   lag checks escalate from `link_lagging` warnings (status `degraded`) to
   auto-pausing both links with `link_auto_paused` and no open alerts. An
   operator resumes both links; they restart from the newest stored bar and
   still report `link_lagging` until the next healthy cycle trades and
   resets the lag counter, returning the status to `ok`. The missed bars are
   never traded.
5. **Workspace kill switch.** Pulling the switch makes the status
   `degraded` with `workspace_auto_trading_paused`; a bar arriving while
   paused is not processed. Releasing it returns the status to `ok`, skips
   the paused bar and trades the next bar normally.

The suite also covers the operations-status fallback that reports a
worker-lag link pause's reason from `last_error` (where the lag check stores
it) when `auto_pause_reason` is empty; a unit test was added to
`backend/tests/test_paper_operations_status.py`.

## Consequences

- The autonomous loop is proven through the same scheduled entry points,
  ledger and read-only status that production operators rely on, including
  the recovery paths for a dead worker, a tampered account and a stalled
  catch-up worker.
- The scenario tests run in about 15 seconds with no broker, worker or
  Docker dependency, so they can run on every change.
- They complement, not replace, `test_platform_acceptance.py` (service-level
  workflow) and `test_fault_injection_endurance.py` (injected failures and
  bar-for-bar endurance).