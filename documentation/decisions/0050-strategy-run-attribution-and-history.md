# 0050 - Strategy run attribution and execution history

## Status

Accepted (M2 · Complete strategy runtime).

## Context

The dedicated runner service records one `SandboxRunRecord` per run for
quotas and auditing (ADR 0032), but a record did not say which strategy
version ran or what started it. The synchronous "Run version" endpoint,
paper strategy links, broker strategy links and backtests all reached the
runner with the same unattributed request. There was no API to read a
version's run history, and `/metrics/` said nothing about sandbox work even
though Phase 3 asks for execution logs and metrics and Phase 10 asks for
strategy execution metrics.

## Decision

1. **Attribution is metadata, not sandbox input.**
   `StrategyRunRequest` gains two optional fields: `strategy_version_id`
   (a UUID string) and `trigger`. `to_payload()` still returns only
   `code`, `prices` and `parameters`, so strategy code and the Docker
   sandbox never see routing or tenant information.
   Allowed triggers come from `SandboxRunRecord.Trigger`: `api`, `paper`,
   `broker`, `backtest` and `schedule`. An empty trigger means the caller
   did not say. `validate_trigger` rejects anything else, and
   `build_request` normalises the version id and rejects malformed UUIDs.

2. **Callers name the version and trigger.**
   `run_strategy_version` fills `strategy_version_id` from the version it
   is given and accepts `trigger` (default `api`). Paper strategy links
   pass `paper`, broker strategy links pass `broker`, backtests pass
   `backtest` and the run endpoint passes `api`. A scheduled runner added
   later will pass `schedule`.

3. **The runner service HTTP contract only adds optional fields.**
   `POST /v1/runs` accepts `strategy_version_id` and `trigger` beside
   `workspace_id` and `request`. `RunnerServiceSandboxRunner` sends them
   only when set, and the `request` object keeps its old shape. Older
   clients that omit both still work and produce unattributed records.
   Malformed attribution is an input error and returns HTTP 400.

4. **Run records carry attribution and stay workspace scoped.**
   `SandboxRunRecord` gains a nullable `strategy_version` foreign key
   (`SET_NULL`, so deleting a strategy keeps the audit trail) and a
   `trigger` field with a check constraint. The runner service resolves
   `strategy_version_id` only inside the workspace that owns the run; an
   unknown version, a version from another workspace or an invalid id raises
   `StrategyInputError` before any quota slot, record or audit event is
   created. Accepted and denied runs both store the attribution, and
   `sandbox_run.*` audit metadata includes it when set.

5. **Run history API.**
   `GET /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/runs/`
   lists that version's most recent runs, newest first. Any workspace member,
   viewers included, can read it; a non-member or a version outside the
   workspace gets 404. Each item has `id`, `strategy_version_id`,
   `trigger`, `status`, `error`, `started_at`, `finished_at` and
   `duration_ms` (null while running or expired without a finish). The
   optional `limit` query parameter defaults to 25 and is capped at 100.

6. **Execution metrics.**
   `/metrics/` adds `aegis_sandbox_runs_running` (runs active at scrape
   time) and `aegis_sandbox_runs_24h{status="succeeded|failed|denied"}`
   (runs started in the last 24 hours by final status). Both are database
   gauges read at scrape time, like the existing backtest and alert gauges.
   There is no per-workspace label, which keeps metric cardinality bounded.

## Consequences

- Every runner-service run can be traced to a strategy version and to the
  feature that started it, through the run history API, audit log and admin.
- Run history is operational metadata (status, error, timing), not captured
  strategy stdout; strategy code still cannot write arbitrary text back.
- The web and worker processes in the Compose stack use the runner service,
  so their runs are recorded. Direct and local sandbox modes still call the
  runner without writing a `SandboxRunRecord`; extending record keeping to
  those modes is a separate follow-up.
