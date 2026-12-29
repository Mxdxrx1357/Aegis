# 0081 - Read-only operator status for autonomous paper operation

## Status

Accepted (Phase 12 follow-up - autonomous paper operation).

## Context

Automatic paper trading is driven by scheduled tasks (catch-up, pending
orders, safety pauses, reconciliation, link lag, drift, risk alerts,
execution anomalies, equity snapshots). The pieces exist to halt and alert
when something goes wrong: the workspace kill switch and account kill switch
pause trading, safety rules auto-pause accounts, the reconciliation guard
pauses on mismatches, links record lag and errors, the job ledger records
dead letters, and liveness alerting (ADR 0080) reports overdue jobs. An
operator, however, had to assemble the picture from the account control
endpoint, the incident timeline, the job health list and the kill-switch
endpoint. There was no single answer to "is autonomous paper trading healthy
right now, and if not, why?".

## Decision

- **One aggregate, read-only service.**
  `apps.paper_trading.operations_status.paper_operations_status(workspace,
  now=None)` returns a dictionary summarising autonomous paper operation for
  one workspace. The optional `now` makes overdue, lag and stale-claim checks
  deterministic in tests. It performs no writes: no alerts are raised or
  resolved, no reconciliation runs, no pauses are applied or cleared.
- **What is reported.**
  - `status`: `ok` with no issue, `degraded` with warnings only, `halted`
    with at least one critical issue.
  - `auto_trading_paused`: the workspace kill switch state.
  - `issues`: objects `{code, severity, message}` plus the relevant id or
    job name, critical first. Codes and severities:
    - `workspace_auto_trading_paused` (warning), `account_manually_paused`
      (warning) - intentional operator pauses;
    - `account_auto_paused` (critical) and `account_reconciliation_paused`
      (critical, distinguished by the reconciliation pause reason prefix) -
      protective halts on active accounts;
    - `link_auto_paused`, `link_error`, `link_lagging`,
      `link_processing_stale` (warnings) for active strategy links only;
    - `job_dead_letter`, `job_overdue` (critical) and `job_stale` (warning)
      for the nine paper scheduled tasks when they have recorded runs;
    - `open_critical_alerts` (critical) and `open_warning_alerts` (warning).
  - `summary`: counts per area (accounts active/paused/auto-paused/
    manually-paused/reconciliation-paused, links active/auto-paused/with
    errors/lagging, open orders in `pending` or `partially_filled`, open
    alerts by severity, tracked/overdue/dead-letter/stale jobs).
  - `accounts`, `links`: per-row state including pause kind and reason
    (`manual`, `reconciliation`, `auto`), lag count, last error and stale
    processing claim.
  - `alerts`: up to 50 newest unresolved workspace alerts with kind,
    severity, summary and source.
  - `jobs`: the tracked paper job rows and the overdue, dead-letter and
    stale job names.
  - `reconciliation`: the latest reconciliation job run, the timestamp of
    the latest successful run, and active accounts paused by reconciliation.
- **Reuses the existing rules.** Link claim staleness uses
  `PROCESSING_STALE_AFTER`; job overdue and stale use the same ledger rules
  as ADR 0080; the reconciliation reason prefix is the one written by the
  reconciliation guard; alert severities come from `Alert.severity`. To
  share the overdue rule, `apps.workspaces.jobs.overdue_scheduled_jobs(now)`
  was extracted from `check_scheduled_job_liveness` as a read-only query and
  `check_scheduled_job_liveness` now raises alerts from it. Its behaviour
  and tests are unchanged.
- **Endpoint.** `GET /api/v1/workspaces/{workspace_id}/paper/operations/status/`
  (`paper_trading:operations-status`) returns the aggregate for workspace
  members (any role, like other read endpoints); outsiders get 404 and other
  methods 405.

Proof tests are in `backend/tests/test_paper_operations_status.py`: a fresh
workspace is `ok` with empty summaries; the workspace kill switch and manual
account pause are warnings; auto-paused and reconciliation-paused accounts
are critical with their reasons; inactive or archived accounts raise no
issue; link auto-pause, error, lag and stale processing claims are warnings
and inactive links are ignored; overdue jobs halt status with threshold
details and clear when a fresh run arrives; a dead-lettered reconciliation
job is reported; a stale running job is a warning until overdue; the
reconciliation summary reports the latest run and last success; open alerts
are counted by severity and resolving a critical alert downgrades status;
open orders count only pending and partially-filled orders; the service is
read-only (no alerts, audits, decisions or job runs created); other
workspaces' state is excluded; and the endpoint is readable by owners and
viewers, hidden from outsiders and rejects writes.

## Consequences

- An operator or dashboard has one call that says whether autonomous paper
  trading is healthy, degraded or halted and which account, link, job or
  alert causes it, without duplicating the rules in clients.
- The status is a snapshot computed from current rows; it is not a stored
  health record and does not replace alerts, the audit log or the incident
  timeline.
- Adding a new paper scheduled task requires adding its task name to
  `PAPER_JOBS` for it to appear in the job and overdue lists.