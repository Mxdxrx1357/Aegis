# 0087 - Pre-registered and batch-level experiments

## Status

Accepted (Phase 12 follow-up - research reproducibility).

## Context

ADR 0083 pins a completed backtest run in an experiment registry, so a result
can be reproduced and audited after the fact. Two gaps remain for honest
research:

- A hypothesis can only be recorded once a run has completed. Nothing stops a
  researcher from choosing the hypothesis after seeing the metrics, and a
  planned backtest cannot be pinned before it consumes compute.
- A parameter sweep or walk-forward study creates many runs. Registering each
  run separately does not pin the study as one unit (its grid, window layout
  and every planned run), so the selection rule behind the "best"
  configuration is not captured by a single fingerprint.

## Decision

- **Pre-registration from a request.** `pre_register_experiment` validates a
  backtest request with the same rules as `create_backtest_run`
  (`_validate_inputs`), hashes the candle rows in the requested window and
  builds the definition and fingerprint from an unsaved `BacktestRun` with the
  same fields. The planned definition, data hash, engine version, name and
  hypothesis are stored with no run attached
  (`Experiment.kind = run`, `run = None`, `metrics = {}`) and an
  `experiment.pre_registered` audit event. No run or usage record is created.
  Repeating the same request returns the existing record without changing its
  name or hypothesis; a different request or changed candle data produces a
  different fingerprint.
- **Attachment only on an exact match.** `attach_experiment_run` attaches a
  completed run to a pre-registered experiment only when the run belongs to
  the same workspace, has a data hash and engine version, and hashes to the
  registered fingerprint. A mismatched run is rejected, so a pre-registered
  experiment cannot silently drift to a different window, parameter set,
  engine or data snapshot. `register_experiment` attaches a matching run
  automatically the first time it is registered and audits
  `experiment.run_attached`; once a run is pinned, equivalent reruns leave it
  untouched.
- **Batch experiments.** Every `create_parameter_sweep` and
  `create_walk_forward` call pins the whole study as one experiment
  (`Experiment.kind = batch`, new nullable `batch` foreign key,
  `SET_NULL`) in the same transaction, while every run is still pending;
  callers may pass `experiment_name` and `hypothesis` (accepted by the sweeps
  API). `batch_definition` records the batch kind, normalized batch
  parameters and, for each planned run in creation order, its definition and
  fingerprint; `batch_fingerprint` hashes that plan. Registering the same plan
  twice (a second identical sweep, or `POST experiments/` with `batch_id`)
  returns the same experiment. `experiment.pre_registered` is audited while
  pending and `experiment.registered` when an already completed batch is
  pinned. `sync_batch_experiment`, called when a batch completes, copies the
  batch summary metrics into the experiment snapshot and audits
  `experiment.results_recorded`.
- **Verification.** `verify_experiment` reloads the experiment from the
  database and dispatches on kind. A single-run experiment keeps the ADR 0083
  checks. A batch experiment verifies every completed run with
  `verify_backtest_run`, rebuilds the batch summary with `_summarize_batch`
  and compares it with the registered snapshot, and fails when any run or the
  summary differs, when the batch definition no longer hashes to the
  fingerprint, or when candle data or engine versions changed. A pending batch
  reports that there are no completed runs yet; a deleted batch reports
  `run_available: false` and keeps the registered snapshot for audit.
- **API and migration.** `POST experiments/pre-register/` pins a planned
  single backtest; `POST experiments/` accepts exactly one of `run_id` or
  `batch_id`; `POST experiments/{id}/attach/` attaches a completed run to a
  pre-registered experiment. Serializers expose `kind`, `batch_id` and a
  computed `state` (`pre_registered` until a result snapshot exists, then
  `registered`). Writes require the workspace write role; viewers can read
  and non-members get 404. Migration `0013_experiment_batch_experiment_kind`
  adds `kind` and `batch` to `Experiment` and is added to the desktop
  required migration list.

## Consequences

- Hypotheses, names, data hashes and the full plan are pinned before results
  exist, and a run or batch only enters a pre-registered record when its
  definition matches exactly.
- Sweep and walk-forward studies are reproducible and auditable as one unit:
  the grid, train/test layout, every run's inputs and the aggregate summary
  sit behind one fingerprint and one verification report.
- Pre-registering a single run uses the current candle data hash; if candles
  are repaired before the run executes, the run's fingerprint differs and it
  registers as a new experiment instead of attaching to the stale
  pre-registration.
- `backend/tests/test_experiment_preregistration.py` covers pre-registration
  and validation, idempotency, attachment and mismatches, data pinning,
  sweep/walk-forward pinning and deduplication, summary sync, batch
  verification drift, missing batches and API permissions.