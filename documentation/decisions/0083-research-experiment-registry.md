# 0083 - Research experiment registry

## Status

Accepted (Phase 12 follow-up - research reproducibility).

## Context

Backtest runs already store everything needed to reproduce them: the strategy
version, instrument, window, execution settings, parameters, engine version
and a hash of the candles used (`data_hash`). `create_backtest_run` reuses an
identical completed run through a cache key and `verify_backtest_run` reruns a
stored run and compares the results. What was missing is a research record: a
named experiment with a hypothesis, pinned to one run and its result, that
stays recognisable after the cache is cleared, the run list scrolls on, or the
candles and engine change underneath it.

## Decision

Add a workspace-scoped experiment registry in the backtesting app:
`Experiment` (`apps/backtesting/models.py`, migration 0012) and the service
module `apps/backtesting/experiments.py`.

- **Definition and fingerprint.** `experiment_definition(run)` returns a
  readable snapshot of the run (strategy and version, instrument symbol and
  exchange, window, capital, costs, engine and TTL, parameters, engine version
  and data hash). `experiment_fingerprint(run)` is the SHA-256 of the
  canonical subset that decides the result - every definition field except
  the display-only ones and the batch id. Two runs of the same experiment
  therefore share a fingerprint even when they were queued as separate
  batches.
- **Registration.** `register_experiment(workspace, run, name, hypothesis,
  created_by)` pins a completed run that has a data hash and engine version.
  The registry is keyed by `(workspace, fingerprint)` with a unique
  constraint, so registering the same run again, or an equivalent rerun,
  returns the existing experiment with `created=False` and leaves its pinned
  run, metrics snapshot, name and hypothesis untouched. Registration is
  audited as `experiment.registered`.
- **Verification.** `verify_experiment(experiment, runner=...)` loads the
  pinned run from the database, reruns it through `verify_backtest_run`,
  recomputes the fingerprint and reports `reproducible` only when the pinned
  run still exists, its definition still hashes to the registered
  fingerprint, the rerun matches the stored metrics, equity curve, trades and
  order events, and neither the candle data hash nor the engine version
  changed since registration. A non-empty `reason` lists what differed.
  Results are audited as `experiment.verified`. When the pinned run was
  deleted (`run` is `SET_NULL`), the experiment keeps its definition, hashes
  and metrics snapshot and verification reports `run_available: false`
  instead of failing.
- **API.** `GET/POST .../backtests/experiments/` lists and registers
  (`run_id`, optional `name`, `hypothesis`; `201` when created, `200` with
  `created: false` when the fingerprint already exists);
  `GET .../experiments/{experiment_id}/` returns one experiment;
  `POST .../experiments/{experiment_id}/verify/` runs the reproducibility
  check. Viewers can read; registering and verifying require a write role;
  non-members get 404.

## Consequences

- A researcher can name and annotate an experiment, and later prove (or
  disprove) that the stored result still reproduces from the same inputs.
- Data repairs, engine upgrades and result drift are reported separately, so
  a failed verification says which part of reproducibility broke.
- The fingerprint is derived only from stored run fields; it is not a new
  source of truth. Two workspaces with identical strategies, instruments and
  data would produce the same fingerprint, but the registry entry and its
  uniqueness are always scoped to one workspace.
- `backend/tests/test_experiment_registry.py` covers fingerprint stability,
  idempotent registration, validation, unique constraint, every verification
  outcome (stable, changed data, changed engine, result drift, different
  runner, missing run) and the API roles.