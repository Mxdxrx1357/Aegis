# 0051 - Strategy state persistence across runs

## Status

Accepted (M2 · Complete strategy runtime).

## Context

Strategy code runs as a stateless function inside a fresh sandbox container
(or child process) on every run. That keeps runs safe and reproducible, but a
strategy that wants to remember something between live runs (a trailing high,
a cooldown counter, the last position it acted on) has nowhere to keep it.
The runner service already records each run (ADR 0032, ADR 0050), so the
missing piece is a small, bounded store per strategy version that the run
machinery reads before a run and writes after it, while strategy code still
never touches Django or the database.

## Decision

1. **The sandbox contract gains an optional state object.**
   `StrategyRunRequest` gains `state` (a dict, empty by default).
   `to_payload()` adds `"state"` only when it is non-empty, so requests
   without state, and older sandbox images, keep the old three-key payload.
   `validate_output` accepts an optional `"state"` beside `"signals"` and
   returns it on `StrategyRunResult.state`; when the strategy returns no
   state, `state` is `None` and the stored state is left unchanged.

2. **Harness: explicit third parameter and either return shape.**
   The harness passes `state` only when `generate_signals` explicitly
   declares a `state` parameter (positional-or-keyword or keyword-only; a
   bare `**kwargs` does not count, so strategies written for the old
   two-argument contract keep receiving two arguments). The strategy may
   return its old signal list or an object
   `{"signals": [...], "state": {...}}`; unknown keys, a missing
   `signals` key, or a bad state fail the run.

3. **State is bounded, plain JSON.**
   A state must be a JSON object with string keys, plain JSON values and
   finite numbers, and at most 4096 bytes as canonical compact sorted JSON.
   Bad input state is a 400 (`StrategyInputError`); bad output state fails
   the run (`StrategyOutputError`). These checks run in both Django and the
   harness.

4. **One row per version, optimistic locking.**
   `StrategyState` (`strategies`) has a `strategy_version` one-to-one
   primary key (`CASCADE`, related name `state`), `data` (JSON object,
   default `{}`), `revision` (positive integer, default 0) and
   `updated_at`. `apps.strategies.state.save_state(version_id, state,
   expected_revision=...)` validates the state, locks the row, and writes
   only when the stored revision equals `expected_revision`, then
   increments it. The first accepted write creates revision 1. A stale write
   returns False and is logged as a warning by the run service; the newer
   state is kept and the run still succeeds.

5. **Read/write policy depends on the trigger.**
   `run_strategy_version` accepts `state_mode` (`isolated` or
   `read_write`) and defaults by trigger: `paper`, `broker` and
   `schedule` are `read_write` (load the version's state before the run;
   save returned state after it), while `api` and `backtest` are
   `isolated` (run with empty state and ignore any returned state). Manual
   runs and simulations therefore cannot change or depend on what live
   links have saved. `state_mode` is an internal override for tests and
   callers that need a different policy.

6. **Runner service HTTP carries state unchanged in shape.**
   `POST /v1/runs` receives state in the existing `request` object (it is
   validated with the rest of the run request) and returns `"state"` beside
   `"signals"` only when the strategy returned state. The attribution
   fields added by ADR 0050 are unchanged.

7. **State API.**
   `GET /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/state/`
   (name `strategies:version-state`) is readable by any workspace member,
   viewers included, and returns `strategy_version_id`, `state`,
   `revision`, `updated_at` and `max_bytes`. A version with no saved
   state returns `{}`, revision 0 and `updated_at: null`.
   `DELETE` on the same URL requires a write role, clears state in a new
   revision (so an overlapping run holding the old revision cannot write
   into it), records a `strategy_state.reset` workspace audit event and
   returns 204. Resetting a version with no row is still 204 and creates no
   row. Non-members and versions outside the workspace get 404.

8. **Admin is read-only.**
   `StrategyState` is registered read-only in admin; state is changed by
   runs or reset through the audited API.

## Consequences

- Stateful strategies work in the Docker and local process runners once the
  sandbox image is rebuilt. The image must be rebuilt on the host or with
  Compose; an old image ignores the `state` input and never returns state,
  so state simply stays empty.
- Stateless strategies are unaffected: no state in the payload, no state in
  the output, no row created.
- State is per version. A new version starts empty, and deleting a version
  (or workspace) deletes its state by cascade.
- The state is untrusted JSON capped at 4 KiB in the database. It never
  stores code and cannot be used to reach files or the network.
- Dropping a stale write means two overlapping live runs of the same version
  do not overwrite each other; the second finisher sees a warning in the run
  logs and the state from the first finisher stays current.
- Manual API runs and backtests remain side-effect free with respect to live
  state, so trying a version by hand does not disturb a paper or broker link.
