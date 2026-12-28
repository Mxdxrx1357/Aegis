# 0052 - Sandbox run lifecycle recovery and scheduled reaper

## Status

Accepted (M2 · Complete strategy runtime).

## Context

The runner service creates a `SandboxRunRecord` with status `running`
before it starts a container and finishes the record when the run ends
(ADR 0032). If the runner process crashes or is killed mid-run, the record
stays `running` forever.

Stale `running` records were already ignored for quota checks and failed
opportunistically when the next run started in the same workspace. That left
three gaps:

- A workspace with no further runs kept phantom `running` records in run
  history, runner health and `/metrics/` (`aegis_sandbox_runs_running`).
- Runs in one workspace were only expired when that workspace ran again, so a
  crash in a quiet workspace stayed invisible in the numbers.
- Expired `SandboxSlot` rows (app-level concurrency, ADR 0017) were only
  deleted for the workspace taking a new slot, so rows for idle or deleted
  work accumulated forever.

The run lifecycle logic was also split between the runner service and the
models, which made a scheduled sweep harder to add safely.

## Decision

1. **One lifecycle module.**
   `apps.strategies.lifecycle` owns the run lifecycle helpers:
   `stale_run_cutoff(now)`, `expire_stale_runs(now=None, workspace=None)`,
   `clear_expired_slots(now=None)` and
   `reap_stale_sandbox_runs(now=None)`. The audit helper
   `audit_sandbox_run` moved there from `runner_service` so the runner
   service and the reaper write identical `sandbox_run.*` events.

2. **Expiring a stale run is idempotent and lock-safe.**
   `expire_stale_runs` selects `running` records started before
   `now - SANDBOX_RUNNER_STALE_AFTER_SECONDS`, optionally limited to one
   workspace. For each record it re-checks the same condition under a row
   lock, sets status `failed`, error `Sandbox run expired before it
   finished.`, `finished_at = now`, and writes a `sandbox_run.failed`
   audit event whose metadata carries `expired: true` beside the usual
   status, trigger, version and duration fields. A run that finished in the
   meantime is skipped, and a second pass changes nothing.

3. **The runner service reuses the helper.**
   `execute_sandbox_run` still expires stale runs for its workspace inside
   the workspace lock before counting active runs. The behaviour and quota
   checks are unchanged; only the implementation moved and the audit now
   includes `expired: true`. Stale records were already excluded from active
   counts by `started_at`; now their status catches up too.

4. **Scheduled reaper.**
   `reap_stale_sandbox_runs()` runs both expiry steps, logs one INFO line
   when anything was changed, and returns
   `{"expired_runs": ..., "expired_slots": ...}`. The Celery task
   `apps.strategies.tasks.reap_stale_sandbox_runs` calls it every 60 seconds
   under the beat entry `reap-stale-sandbox-runs`. Because the desktop app
   runs the same `CELERY_BEAT_SCHEDULE` in its in-process scheduler, the
   reaper runs there too.

5. **No new table or setting.**
   The reaper uses the existing `SANDBOX_RUNNER_STALE_AFTER_SECONDS`
   (default 120) and existing indexes on `SandboxRunRecord.status` and
   `SandboxRunRecord.started_at` and `SandboxSlot.expires_at`.

## Consequences

- A crashed runner no longer leaves phantom running runs for more than the
  stale threshold plus one scheduler interval; run history, runner health and
  `aegis_sandbox_runs_running` catch up within about a minute.
- Expired slot rows are cleaned up for idle workspaces too, so the slot table
  stays small.
- A run that is still legitimately executing within the stale window is never
  touched, and a run that completes while the reaper is looking at it wins
  the row lock race and keeps its real outcome.
- The reaper is safe to run from more than one worker at once: conditional
  updates under row locks mean only one of them expires each record and
  writes its audit event.
- Scripts and tests can call `reap_stale_sandbox_runs(now=...)` directly
  with an explicit clock, without Celery.
