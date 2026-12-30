# 0088 - Experiment export bundles and retention policy

## Status

Accepted (Phase 12 follow-up - research reproducibility).

## Context

ADR 0083 and ADR 0087 pin experiments, their definitions, fingerprints and
result snapshots in the database. Two operational gaps remain:

- A workspace may need to archive a registered experiment or hand its evidence
  to someone who cannot query the database. The readable definition, data
  hashes, per-run snapshots and latest verification report are spread across
  several tables and audit entries, and nothing detects later edits to an
  exported file.
- Backtest runs and experiments accumulate indefinitely. Deleting old runs
  must never break a pinned experiment, and deletion should be auditable and
  off until an operator opts in.

## Decision

- **Export bundle.** `build_experiment_bundle` in
  `apps/backtesting/experiment_export.py` builds a versioned JSON document
  (`bundle_version = 1`) with the workspace and experiment identity, name,
  hypothesis, kind, fingerprint, definition, data hash, engine version,
  pinned `run_id` or `batch_id`, metrics snapshot, a readable snapshot of
  every pinned run (definition, fingerprint, status, data hash, engine
  version, metrics) and the latest `experiment.verified` report read from the
  audit log. A SHA-256 `checksum` covers the whole bundle except the checksum
  field itself; `verify_bundle_checksum` recomputes it to detect edits. A
  missing pinned run or batch exports no run snapshots but keeps the stored
  experiment snapshot. `bundle_runs_csv` renders one row per pinned run with
  stable columns for spreadsheets.
- **Export surfaces.** `GET .../experiments/{id}/export/` returns the bundle
  (`format=json`, default) or the runs CSV (`format=csv`) as an attachment
  with an `X-Aegis-Bundle-Checksum` header; other formats return 400. Viewers
  may export (read-only) and non-members get 404. Each export appends an
  `experiment.exported` audit event with fingerprint, kind, checksum and run
  count. `python manage.py export_experiment <experiment_id> [--format json|csv]
  [--output PATH] [--verify]` does the same from the command line; `--verify`
  reruns the pinned backtest(s) and embeds the fresh report.
- **Retention.** `apps/backtesting/retention.py` provides
  `prune_old_backtest_runs` and `prune_old_experiments`, exposed as
  `apps.backtesting.tasks` wrappers and called by `run_data_retention` after
  market data and paper snapshots and before audit cleanup (experiments
  first, so runs they pin become eligible in the same pass).
  `BACKTEST_RUN_RETENTION_DAYS` and `EXPERIMENT_RETENTION_DAYS` default to
  `0` (forever); invalid or non-positive values keep retention off.
  `prune_old_backtest_runs` deletes only terminal (`completed`/`failed`) runs
  older than the window and never deletes a run pinned by a single-run
  experiment or a run in a batch pinned by a batch experiment. Pruning
  experiments deletes only the experiment record; pinned runs are left to
  normal run retention. Both functions audit one event per affected
  workspace (`backtest.runs_pruned`, `experiment.pruned`) with the count and
  window, and support `dry_run`. Deleting a pinned run or batch elsewhere
  still leaves the experiment snapshot intact through `SET_NULL`; it stays
  listable and exportable and verification reports the pinned result as
  missing.
- **No migration.** Export reads existing rows and audit events; retention
  deletes existing rows.

## Consequences

- An exported bundle is self-contained and tamper-evident: a changed metric,
  definition or run snapshot changes its checksum and header.
- Operators can cap run storage without breaking registered research, and
  can set an experiment window when archival copies are kept outside the
  database. Defaults never delete anything.
- `backend/tests/test_experiment_export_retention.py` covers run and batch
  bundles, pre-registered and orphaned experiments, checksum tampering, CSV
  output, the export API and permissions, the management command, default-off
  retention, protection of pinned runs and batches, per-workspace audit
  events, invalid windows and the combined retention pass.