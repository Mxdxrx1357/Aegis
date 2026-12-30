# 0089 - Experiment reproducibility UI and stored verification history

## Status

Accepted (Phase 12 follow-up - research reproducibility).

## Context

ADR 0087 added pre-registered and batch experiments and ADR 0088 added export
bundles, but verification reports existed only as audit metadata and the
backtests page had no experiment view. A researcher could not see whether a
registered experiment still reproduces without reading the audit log or
calling the API by hand, and changing runs, candle data or the engine left no
browsable history.

## Decision

- **Stored verification history.** New model `ExperimentVerification`
  (`apps/backtesting/models.py`, migration
  `0014_experimentverification`) stores one row per `verify_experiment` call:
  kind, `reproducible`, `run_available`, `definition_changed`, `matched`,
  `data_changed`, `engine_changed`, `changed_fields`, the full report JSON,
  `verified_by` (`SET_NULL`) and `created_at`, ordered newest first and
  indexed by `(experiment, -created_at)`. Rows cascade with the experiment.
  `verify_experiment` gains an optional `actor`, stores the row, audits
  `experiment.verified` with the caller and `verification_id` in metadata,
  and returns `verification_id` in the result.
- **API.** `GET .../experiments/{id}/verifications/` lists stored reports
  newest first; viewers may read, non-members and unknown experiments get
  404. `ExperimentSerializer` adds `last_verification` (the newest stored
  report or `null`); the list view prefetches verifications to avoid per-row
  queries. `POST .../experiments/{id}/verify/` now records the caller as
  `verified_by`.
- **UI.** `ExperimentsPanel` on the backtests page lists workspace experiments
  with a reproducibility badge (`Not verified`, `Reproducible`, `Drift
  detected`), shows the selected experiment's hypothesis, kind, state,
  engine version, data hash, fingerprint and metrics snapshot, offers
  `Rerun and verify` plus JSON bundle / runs CSV export links, and renders the
  stored verification history table (time, result, changed fields, data and
  engine flags, verifier and reason). It reloads experiments and history after
  a verification so the badge always reflects the newest stored report.
- **Desktop migrations.** `EXPECTED_DESKTOP_MIGRATIONS` for backtesting
  advances to `0014_experimentverification.py`.

## Consequences

- Reproducibility is visible at a glance on every listed experiment and the
  full history survives page reloads; a later drift does not erase an earlier
  clean report.
- Export bundles still read the latest verification from the audit log,
  which remains the append-only canonical record; the model is the queryable
  projection for the API and UI.
- `backend/tests/test_experiment_verification_history.py` covers stored
  reports per call, system versus user actors, drift and missing-result
  flags, the history API and permissions, `last_verification` in list/detail,
  batch reports, and cascade deletion. The frontend is checked with
  `tsc --noEmit` and `next build`; no browser test was added for this panel.