# Changelog

All notable changes to Project Aegis are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Paper trading price chart and stop orders. `/paper` gains a candlestick
  chart card (volume, zoom, pan, crosshair, light and dark themes) for the
  selected instrument and timeframe. It draws the position entry, the last
  price and every resting order on that instrument; take-profit and stop-loss
  lines are derived from those orders (for a long, a sell limit above entry is
  TP and a sell stop below it is SL; buy orders are reversed for shorts) and
  listed as chips with their distance from the last close. The order form adds
  a `Stop` order type with a stop price. `GET
  /api/v1/instruments/{id}/candles/` accepts `latest=true` to return the
  newest `limit` candles, still oldest first.
- Backtest candle coverage endpoint. `GET
  /api/v1/workspaces/{id}/backtests/candle-range/?instrument_id=&timeframe=`
  reports the stored candle count and first/last timestamp for one instrument
  and timeframe, and strategy payloads now include `version_count`.
- Read-only live-trading readiness preflight (ADR 0092).
  `python manage.py live_trading_preflight [--json] [--strict]` checks the
  server live-trading gates, encryption-key presence, approval settings,
  warnings and the promotion checklist for every live broker connection,
  including whether stored credentials decrypt with the active key. It makes
  no writes, contacts no broker and prints no credential values; the default
  paper-only server reports not ready. The README, deployment guide and
  compliance checklist require archiving its output before enabling live
  trading.
- Yahoo Finance equities adapter and default provider (ADR 0091).
  `YahooFinanceAdapter` reads the public Yahoo Finance chart API for
  equities, ETFs and indices on daily, weekly and monthly timeframes, floors
  market-open timestamps to the UTC bar grid and raises
  `MarketDataProviderError` for HTTP/JSON/chart errors or HTML challenge
  pages. It is registered as `yahoo` (priority 10, failover enabled) and is
  now the default `MARKET_DATA_EQUITIES_PROVIDER`; Stooq stays registered
  as a failover at priority 20. The adapter contract, registry, drift check
  and opt-in live smoke suites cover it.
- Opt-in live market data provider smoke tests (Phase 12 follow-up, ADR
  0090). `backend/tests/test_live_provider_smoke.py` calls the real public
  endpoints of every registered provider through `probe_provider` and the
  adapter contract, skipped unless `AEGIS_TEST_LIVE_PROVIDERS` is set to `1`
  or a comma-separated provider list; `probe_provider`/`probe_window` accept
  an optional `window_bars` override so daily probes cover weekends. The
  Stooq adapter now reports an HTML browser-verification page as a provider
  error instead of "no data rows", with an offline contract test. A live run
  passed for Binance and Kraken; Stooq failed with the HTML challenge.
- Experiment reproducibility UI and stored verification history (Phase 12
  follow-up, ADR 0089). Every `verify_experiment` call now stores an
  `ExperimentVerification` row (migration
  `0014_experimentverification`) with the reproducibility flags, changed
  fields, full report, verifier and timestamp; `GET
  .../experiments/{id}/verifications/` lists the history newest first and
  experiment payloads include `last_verification`. The backtests page gains a
  Research experiments panel with a reproducibility badge, experiment
  details, `Rerun and verify`, JSON bundle and runs CSV downloads, and the
  stored verification history table. Tests:
  `backend/tests/test_experiment_verification_history.py`.
- Experiment export bundles and retention policy (Phase 12 follow-up,
  ADR 0088). `GET .../backtests/experiments/{id}/export/` downloads a
  self-contained JSON bundle (definition, fingerprint, data hash, metrics,
  per-run snapshots and latest verification report) or its runs as CSV
  (`?format=csv`), with an `X-Aegis-Bundle-Checksum` header whose SHA-256
  checksum detects edits; every export is audited as `experiment.exported`.
  `python manage.py export_experiment <id> [--format json|csv] [--output PATH]
  [--verify]` does the same from the command line. `BACKTEST_RUN_RETENTION_DAYS`
  and `EXPERIMENT_RETENTION_DAYS` (default `0`, off) drive pruning in the
  scheduled retention pass: only terminal runs are deleted, runs pinned by an
  experiment (or in a pinned batch) are protected, and pruning is audited per
  workspace (`backtest.runs_pruned`, `experiment.pruned`). Tests:
  `backend/tests/test_experiment_export_retention.py`.
- Pre-registered and batch-level research experiments (Phase 12 follow-up,
  ADR 0087). `pre_register_experiment` pins a planned backtest (definition,
  engine version, current candle data hash, hypothesis) before any run exists
  and `POST .../experiments/pre-register/` exposes it; a completed run
  attaches to the pre-registered experiment through `attach_experiment_run`
  (or `register_experiment`) only when its fingerprint matches, audited as
  `experiment.run_attached`. Every parameter sweep and walk-forward study now
  pins the whole batch as one experiment (new `Experiment.kind` and nullable
  `batch` foreign key, migration `0013_experiment_batch_experiment_kind`)
  with the batch parameters and every planned run in its definition; the
  summary snapshot follows the batch when it completes, and verification
  reruns every completed run and compares the rebuilt batch summary.
  `POST .../experiments/` accepts `batch_id`, and
  `POST .../experiments/{id}/attach/` attaches a run explicitly. Tests:
  `backend/tests/test_experiment_preregistration.py`.
- Scheduled market-data provider drift self-check (Phase 12 follow-up,
  ADR 0086). `apps.markets.provider_health` fetches a tiny recent window
  from every registered provider without writing to the database and
  validates it against the adapter contract (list, non-empty,
  `CandleRecord`, UTC timestamps aligned to the timeframe and inside the
  window, strictly ascending, valid OHLCV, matching `provider_name`).
  `check_market_providers` runs every six hours from Beat (maintenance
  queue, `MARKET_DATA_PROVIDER_CHECK_ENABLED`), raises a `service_health`
  alert in every active workspace with source type
  `market_data_provider` and the provider name as source id on failure, and
  resolves it on the next clean check. Tests:
  `backend/tests/test_provider_drift_check.py`.
- Market-data provider registry with capability-driven failover (Phase 12
  follow-up, ADR 0085). Shipped adapters declare `ProviderCapabilities`
  (markets, timeframes, exchanges) and register under their `provider_name`
  in `apps.markets.adapters.registry` with a priority and failover opt-in.
  `sync_binance_candles` and `sync_equities_candles` use
  `MARKET_DATA_CRYPTO_PROVIDER` / `MARKET_DATA_EQUITIES_PROVIDER` as the
  primary and try every capable registered failover provider per instrument
  and timeframe (a provider that cannot serve the timeframe is skipped, not
  called); `sync_tracked_equities_candles` gains fallback support. Quality
  repair and the provider cross-check pick adapters from the same registry,
  and `register_provider` adds a new provider without touching the tasks.
  Tests: `backend/tests/test_market_provider_registry.py`.
- Provider-independent market-data adapter contract (Phase 12 follow-up).
  `MarketDataAdapter` and `ProviderNotSupportedError` are now defined once
  in `apps.markets.ingestion` (runtime-checkable, requiring
  `provider_name`) and re-exported from `apps.markets.adapters`, with the
  contract written down: validated, timezone-aware UTC `CandleRecord` rows
  oldest first inside the inclusive window, one per timestamp, no database
  writes, `ValueError` for unsupported instruments or timeframes and
  `MarketDataProviderError` for provider failures (ADR 0084). Binance now
  drops out-of-window rows and sorts records; the CSV reader validates the
  timeframe and reversed window, converts timestamps to UTC, collapses
  repeated timestamps and sorts rows. A shared conformance suite
  (`backend/tests/test_market_data_adapter_contract.py`) runs the same
  checks against Binance, Kraken, Stooq and the CSV reader with in-memory
  payloads.
- Research experiment registry (Phase 12 follow-up). A workspace-scoped
  `Experiment` model (migration 0012) and `apps.backtesting.experiments`
  (ADR 0083) pin a completed backtest run by a deterministic fingerprint of
  its definition (strategy version, instrument, window, execution settings,
  parameters, engine version and candle data hash). Registering the same run
  or an equivalent rerun returns the existing experiment without a duplicate;
  verification reruns the pinned backtest and reports whether the result
  reproduces or the data, engine version, definition or stored result
  changed. API: `GET/POST .../backtests/experiments/`,
  `GET .../experiments/{id}/` and `POST .../experiments/{id}/verify/`
  (viewers read; writes need a write role);
  `backend/tests/test_experiment_registry.py`.
- Autonomous paper acceptance suite (Phase 12 follow-up).
  `backend/tests/test_paper_autonomous_acceptance.py` (ADR 0082) drives the
  full autonomous loop only through the nine scheduled paper tasks and the
  job ledger while one-minute bars arrive, asserting on
  `paper_operations_status` after every stage: a healthy six-bar loop with a
  resting limit filled by the pending-order sweep; a worker that dies
  mid-catch-up (overdue and stale job plus stale bar claim, reaped by
  maintenance, recovered by attempt 2 with no duplicate orders or fills);
  tampered cash that halts the account on reconciliation, blocks its link
  and resumes cleanly after repair without trading the halted bars; a
  stalled catch-up worker that degrades links to auto-pause until an
  operator resume; and the workspace kill switch skipping the paused window.
- Read-only autonomous paper-operation status (Phase 12 follow-up).
  `apps.paper_trading.operations_status.paper_operations_status(workspace,
  now=None)` (ADR 0081) aggregates the workspace kill switch, account pause
  kinds and reasons (manual, reconciliation or other automatic safety
  pause), active link auto-pauses, errors, lag and stale processing claims,
  open orders, open alerts by severity, the nine tracked paper scheduled
  jobs (overdue, dead-letter, stale) and reconciliation state into one
  snapshot with `status` `ok`, `degraded` or `halted` and a coded `issues`
  list. It never writes, raises alerts or runs reconciliation. Exposed as
  `GET /api/v1/workspaces/{workspace_id}/paper/operations/status/`
  (`paper_trading:operations-status`). To share the overdue rule,
  `overdue_scheduled_jobs(now)` was extracted from
  `check_scheduled_job_liveness` as a read-only query with unchanged
  behaviour. Proof tests are in
  `backend/tests/test_paper_operations_status.py`.
- Scheduled-job liveness alerting (Phase 12 follow-up, autonomous paper
  operation). `check_scheduled_job_liveness` in `apps/workspaces/jobs.py`
  (ADR 0080) compares each Beat-scheduled task that has run at least once
  against its interval from `CELERY_BEAT_SCHEDULE` and raises one
  `service_health` alert per active workspace when the job's last recorded
  activity is older than three intervals (configurable with
  `SCHEDULED_JOB_OVERDUE_FACTOR`), skipping runs that are still live and
  dead-lettered jobs. Alerts live under their own
  `scheduled_job_overdue` source type and resolve automatically when the job
  runs again. `maintain_scheduled_jobs` now returns
  `{"recovered", "dead_letter", "overdue"}`. Proof tests are in
  `backend/tests/test_scheduled_job_liveness.py`.
- Independent paper risk engine (Phase 12 follow-up, autonomous paper
  operation). The paper order risk gate (account, strategy-link and workspace
  portfolio limits, order and fill enforcement) now lives in
  `apps/paper_trading/risk_engine.py`, which imports no paper-trading
  service, OMS, ledger, strategy, backtesting, broker or analytics code
  (ADR 0079). Account metrics (held quantity, daily loss, drawdown) are
  injected through a `metrics` adapter; `apps/paper_trading/services.py`
  supplies the live adapter and keeps the historical private names as thin
  wrappers and aliases, so behaviour, patch points and imports are unchanged.
  Proof tests are in `backend/tests/test_risk_engine_independence.py`
  (static import boundary, stub-metrics unit tests, decision-recording tests
  and live-adapter delegation).
- OMS state ownership and database integrity (Phase 12 follow-up).
  `PaperOrder.save()` now refuses to update an existing order unless the
  write comes from `transition_order`, which is limited to the OMS state
  columns `status`, `reject_reason`, `filled_at` and `updated_at`;
  `PaperFill` rows are append-only (ADR 0078). `place_order` treats
  `client_order_id` as a true idempotency key: an identical retry still
  returns the original order (HTTP 200, `idempotent_replay`), but reusing
  the key with a different instrument, side, order type, quantity, limit or
  stop price, or expiry returns a validation error (HTTP 400) in both the
  early lookup and the locked re-check instead of silently returning an
  unrelated order. Two new database check constraints,
  `paper_order_filled_at_required` and
  `paper_ledger_non_negative_balance`, are added by migration
  `0019_paper_trading_integrity_constraints` (legacy filled orders are
  backfilled with a fill time first), and `transition_order` stamps
  `filled_at` on the first fill-phase transition. Proof tests are in
  `backend/tests/test_paper_oms_ownership.py` and
  `backend/tests/test_paper_db_integrity.py` (the latter also runs on
  PostgreSQL 16 in CI).
- Fault-injection matrix and endurance recovery-equivalence suite (Phase 12
  follow-up, tests only). `backend/tests/test_fault_injection_endurance.py`
  breaks the journal write of each order-chain event in turn and proves the
  order transaction rolls back completely, one retry succeeds and replay,
  journal comparison and reconciliation stay clean; runs a 36-bar endurance
  comparison between a reference environment and a fault-injected one
  (separate workspaces, accounts and instruments) that injects a sandbox
  error, a signal-journal failure, a crash around `place_order`, a crash
  after the order committed and a fill-journal failure, and requires the two
  environments to match bar for bar in orders, fills, ledger, cash, risk
  decisions and journal event counts; and proves a scheduled catch-up job
  that fails halfway backs off, skips an early rerun and completes only the
  remaining account without duplicates (ADR 0077).
- Scheduled paper reconciliation guard (Phase 12 follow-up). A new Celery
  Beat task `reconcile_paper_accounts` runs every five minutes on the
  trading queue and checks every active paper account with
  `reconcile_paper_account` and (once the account has journal history) with
  `compare_journal_to_database`. A mismatch auto-pauses the account through
  the regular safety-pause path with the reason `Paused by reconciliation
  mismatch: <issue codes>`, writing `paper_account.auto_paused` to the audit
  log and opening a `safety_pause` alert; new risk orders are blocked while
  the account is halted. When the account reconciles cleanly again the pause
  is cleared with `paper_account.auto_resumed`, the alert resolves, active
  links move to the newest candle, and daily-loss or drawdown safety pauses
  are re-evaluated immediately. Manual kill switches and other auto-pause
  reasons are never replaced (ADR 0076).
- Unified event journal and deterministic replay (Phase 12 follow-up). The new
  `apps.journal` app stores an append-only, ordered stream of market-data
  ingestion batches, strategy signals, risk decisions, order lifecycle
  events, fills, ledger entries and account resets. Each event has a stable
  public id (deterministic when a writer supplies an idempotency key) and a
  correlation id that ties a strategy signal to the risk decisions, orders,
  fills and ledger entries it caused; `PaperOrder` gains `correlation_id`.
  `python manage.py replay_journal` replays events in insertion order into a
  canonical SHA-256 digest and derived order/account state and, with
  `--verify`, reports any difference against the stored paper tables and
  exits non-zero (ADR 0075).
- Reproducible local production Compose check (Phase 12 follow-up).
  `docker-compose.verify.yml` overlays `docker-compose.prod.yml` with the
  project name `aegis-verify`, isolated image tags (`aegis-verify-backend`,
  `aegis-verify-runner`, `aegis-verify-frontend`) and dashboard host port
  `AEGIS_VERIFY_FRONTEND_PORT` (default `3199`), so the worker-to-sandbox
  check can run from a temporary git worktree without touching the
  development stack. `documentation/deployment.md` documents the steps and
  how to diagnose `permission denied` on `/var/run/docker.sock`
  (`DOCKER_GID` must equal the socket's group id; `DOCKER_GID=0` is only
  right on Docker Desktop).
- Workflow lint in CI (Phase 12 follow-up). A `workflow-lint` job in CI
  runs `actionlint` (`1.7.12`, downloaded from the official release and
  verified against its sha256 checksum) on every push and pull request, so
  syntax errors and invalid expressions in `.github/workflows/*.yml` fail
  before merge.
- Automated dependency and pin maintenance (Phase 12 follow-up).
  `.github/dependabot.yml` opens weekly update pull requests for the root
  `requirements.txt` (the pip entry previously pointed at a non-existent
  `/backend`), the frontend and desktop Bun lockfiles (`bun` ecosystem,
  previously `npm`), the Dockerfiles in `infrastructure/docker` including
  digest-pinned base images, the Compose base images in `docker-compose.yml`
  and `docker-compose.prod.yml`, and GitHub Actions.
- Nightly security scan (Phase 12 follow-up). The new
  `.github/workflows/security-scan.yml` runs `pip-audit`, `bun audit` and
  the Trivy scan of the backend, runner and frontend images every day at 04:23
  UTC so advisories published against unchanged dependencies or base images
  are caught within a day. A `report-failure` job opens or updates a GitHub
  issue labeled `security-scan` when any check fails (ADR 0074).
- Blocking dependency audit and container image scanning in CI (Phase 12).
  The advisory `security` job is split into a blocking `dependency-audit`
  job (`pip-audit -r ../requirements.txt`, clean against the current
  requirements), a blocking `frontend-audit` job (`bun audit
  --audit-level=high`, clean against the current `bun.lock`; the audit
  reads the manifest and lockfile, so it does not install dependencies), and
  a `container-scan` job that builds the
  backend, runner and frontend images and scans them with Trivy
  (`aquasecurity/trivy-action` pinned to the v0.36.0 commit) for fixable
  HIGH/CRITICAL OS and library vulnerabilities.
- Hardened the backend/runner/frontend images for the image scan (Phase 12).
  A local Trivy run with the same flags as CI found fixable HIGH/CRITICAL
  findings in the frontend runtime's Debian packages (`oven/bun:1-slim`)
  and in the Go standard library of the `docker:27-cli` binary copied into
  the runner; the backend image scanned clean. The frontend runtime stage
  now applies Debian security updates, the runner copies `docker:29.10-cli`
  pinned by digest, and the rebuilt images scan clean.
- Visible production verification failures (Phase 12 follow-up). The
  scheduled workflow now also runs on pushes to `main` and pull requests that
  touch the production Compose stack, Dockerfiles, sandbox/runner code or the
  workflow itself, and a `report-failure` job opens or updates a GitHub issue
  labeled `production-verification` when any check fails.
- Provider fallback and network-interruption tests (Phase 12).
  `backend/tests/test_markets_tasks.py` now covers the scheduled Binance
  sync falling back to Kraken when the primary provider errors (same window,
  candles stored with the fallback source), both providers failing together,
  a malformed fallback payload and the `MARKET_DATA_FALLBACK_ENABLED=false`
  switch. Real-time stream reconnect behaviour was already covered in
  `backend/tests/test_realtime.py`.
- Resource-limit tests for backtests (Phase 12).
  `backend/tests/test_resource_limits.py` covers the 5000-candle range cap
  when a run is created, through the API, and when the worker loads candles
  for a queued run whose range has grown past the limit (the run fails
  without calling the strategy runner). It also checks the engine's own cap
  and the signal-timeframe cap.
- Documented shared proxy limits for multi-worker deployments (Phase 12).
  The deployment guide's HTTPS reverse proxy section now shows per-IP Nginx
  rate limits for the auth and API paths, connection caps, request-body caps
  and proxy timeouts, notes that standard Caddy needs the `rate_limit`
  module, and explains keeping `X-Forwarded-For` trusted and the frontend
  port private. The threat model points T-01 and T-18 at it.
- End-to-end platform acceptance test (Phase 12).
  `backend/tests/test_platform_acceptance.py` drives one clean deployment
  through the central workflow: adapter ingestion with invalid rows rejected,
  two independent strategy links on separate accounts, a risk-limit block and
  limit increase, fills and exits, a resting limit order with idempotent
  replay and cancellation, equity snapshots and portfolio exposure,
  health, metrics, job and service monitoring, a stale bar claim plus expired
  job lease recovered without duplicate orders, idempotent redelivery, and
  reconstruction from order events, the cash ledger, account reconciliation
  and the audit hash chain, plus a repeated multi-cycle run.
- Secrets management runbook and rotation tests (Phase 11). The deployment
  guide now has a "Secrets management" section covering what each key
  protects, the step-by-step encryption-key rotation procedure, the daily
  rotation alerts and keeping backups separate from key material. Tests cover
  `rotate_secrets`, `rotate_broker_credentials`, legacy plaintext SSO
  secrets and the stale-credential alert evaluators.
- Long-duration soak script (Phase 11). `scripts/soak.py` polls
  `/healthz/`, `/readyz/` and `/metrics/` for a configurable duration,
  reports failed checks and memory, thread and CPU drift from the process
  metrics, and exits with status 1 when checks fail or memory/thread growth
  exceeds the limits (`--max-memory-growth-mb`, `--max-thread-growth`).
  Documented in README and the deployment guide.
- Tamper-evident audit log hash chain (Phase 11). New audit entries are
  chained per workspace with a sequence, previous hash and SHA-256 entry hash,
  and the chain head is kept in ``AuditChainState``. Existing rows are
  backfilled by migration ``0030_audit_log_hash_chain``.
  ``python manage.py verify_audit_chain`` checks every chain, reports
  modified, missing, unlinked or truncated entries and exits with status 1 on
  any issue; retention pruning records the pruned boundary. See ADR 0072.
- Global paper-trading data integrity check (Phase 11).
  `python manage.py verify_integrity` reconciles every paper account with
  `reconcile_paper_account` and reports accounts whose stored cash, orders,
  fills or ledger disagree. It exits with status 1 on any issue and accepts
  `--workspace`, `--account` and `--json`. See ADR 0071.
- Threat model document (Phase 11). `documentation/threat-model.md` lists
  assets, actors, trust boundaries and a STRIDE-style threat register with the
  existing controls and residual risks, linked from the architecture doc and
  README.
- Process resource gauges (M7). `/metrics/` reports
  `aegis_process_cpu_seconds_total`, `aegis_process_threads` and, when the
  platform provides one, `aegis_process_resident_memory_bytes` for the web
  process answering the scrape. See ADR 0070.
- Structured JSON logging option (M7). Set `AEGIS_LOG_FORMAT=json` to emit
  one JSON object per log line with `timestamp`, `level`, `logger`,
  `message`, `request_id`, plus `exception` and `stack_info` when present;
  the default remains `plain`. See ADR 0069.
- Paper order lifecycle and risk-decision metrics (M7). `/metrics/` now
  reports `aegis_paper_orders{status}`, `aegis_paper_risk_decisions_24h{stage,outcome}`,
  `aegis_paper_order_fills_24h`, `aegis_paper_order_fill_latency_seconds_avg`
  and `aegis_paper_execution_anomalies_24h`. See ADR 0068.
- Market-data feed health and latency metrics (M7). `/metrics/` now reports
  `aegis_market_feed_lag_seconds{exchange,timeframe}` (seconds since the
  latest stored bar closed), `aegis_market_quality_incidents_open{reason}`,
  `aegis_service_heartbeat_age_seconds{service}` (NaN when a service never
  reported) and the real-time stream worker's streams, connection attempts and
  late/duplicate/delayed event counters from its heartbeat. See ADR 0067.
- Exhaustive workspace access-control matrix (M7). A resolver-walking test
  checks every `/api/v1/workspaces/{workspace_id}/` route and method: a
  non-member gets 404 everywhere, a viewer gets 403 on every state-changing
  write except compute-only POSTs, per-user alert read markers and
  author-owned comment deletion, which are covered by targeted tests. See
  ADR 0066.
- Graceful shutdown and restart safety (M6). The real-time paper stream
  cancels its supervisor and closes the websocket on SIGTERM/SIGINT; the
  sandbox runner stops accepting requests and waits for in-flight runs to
  finish before exiting; Celery workers use warm shutdown with
  `CELERY_WORKER_PREFETCH_MULTIPLIER=1` so a stopping worker leaves queued
  work for others. Production Compose grants 45s to the runner, 20s to the
  real-time stream and 60s to each worker before SIGKILL. Existing idempotent
  ingestion, per-bar link claims and unique per-candle orders keep replays
  and restarts duplicate-free. See ADR 0065.
- Task queue isolation and prioritisation (M6). Celery tasks are routed to
  three queues: `default` for the paper trading loop, order sync, alert
  delivery and safety scans; `backtests` for single, batch and portfolio
  backtest runs; and `maintenance` for market data sync and repair, drift,
  retention, reports, rotation checks and housekeeping. The production
  Compose stack runs one worker per queue (`worker`, `worker-backtests`,
  `worker-maintenance` with concurrency 2) so heavy jobs cannot delay order
  processing, and a single development worker consumes all three with
  `-Q default,backtests,maintenance`. See ADR 0064.
- Scheduled job ledger with leases, retries and dead letters (M6).
  `ScheduledJobRun` records every attempt of the periodic Celery tasks
  (paper scans and order processing, broker sync, market data sync and
  repair, alert delivery, reports and maintenance) with status, attempt,
  worker, lease expiry, error and result. A partial unique constraint allows
  one running attempt per job. Ticks skip while a lease is live, retry with
  exponential backoff after failures, and dead-letter the job after
  `SCHEDULED_JOB_MAX_ATTEMPTS` consecutive failures. A per-minute
  `maintain_scheduled_jobs` task abandons leases left by crashed workers and
  raises service-health alerts for dead-lettered jobs; owners and admins can
  clear a dead letter with `POST
  .../scheduled-jobs/{job_name}/acknowledge/`. `GET .../system-health/`
  now includes per-job status and recent runs. See ADR 0063.
- Paper incident timeline covers risk and execution alerts (M5).
  `GET .../paper/incidents/` now merges `risk_limit` alerts raised for
  rejected orders, stress-loss alerts and the new `execution_anomaly`
  alerts with the existing safety-pause, data-quality, link-failure,
  backtest-drift and audit events. Alerts and audits sourced from
  `paper_order` are matched to their order's account and strategy link, and
  filtering by `account_id` is now limited to that account's own links
  instead of all workspace links. Invalid UUID filters return an empty
  timeline. See ADR 0062.
- Paper execution anomaly detection (M5). A new scheduled scan
  (`evaluate_paper_execution_anomalies`, every five minutes) checks recent
  paper fills and orders for future-dated fills, fills before their order
  existed, fills after the order closed, wrong limit fill prices, fees that
  differ from the account fee rate, non-positive amounts, overfills and
  filled orders whose fills do not cover the order quantity. Each defect is
  recorded once in the append-only `PaperExecutionAnomaly` log, new defects
  raise a critical `execution_anomaly` alert and an audit event per account,
  and offending strategy links are auto-paused for manual resume. New
  read-only `GET .../paper/execution-anomalies/` supports `account_id`,
  `link_id`, `code` and `limit` filters. See ADR 0061.
- Paper drawdown monitoring and safety pauses (M5). Paper accounts gain an
  optional `max_drawdown_pct` limit (greater than 0 and at most 100, empty
  means no limit) measured from a flow-adjusted equity high-water mark that
  is persisted on the account, seeded from the initial cash and advanced
  from daily snapshots and live equity while excluding manual cash
  adjustments. When the limit is reached, new-risk orders are blocked with
  the account reason `drawdown` (risk-reducing orders still pass), and
  `evaluate_paper_safety_pauses` auto-pauses the account, its strategy
  links and raises a safety-pause alert; the pause resumes when the
  drawdown recovers or the limit is raised or cleared. Switching between
  daily-loss and drawdown pause reasons updates the reason, audit event and
  alert. Account detail now returns `peak_equity`, `drawdown_pct` and
  `drawdown_limit_reached`, and risk-decision context includes the peak,
  drawdown and limit. See ADR 0060.
- Paper risk-decision audit trail (M5). New append-only
  `PaperRiskDecision` rows record every paper-order limit evaluation at
  placement and fill (`allowed` or `blocked`) with the side, order type,
  quantity, price, structured `reasons` naming the scope and limit code, and
  a `context` snapshot of the limits and exposures checked. A single risk
  gate now evaluates account, strategy-link and workspace portfolio limits
  together for manual and strategy-runtime orders alike, and pending fills
  re-check the order's strategy-link limits as well as account and portfolio
  limits. Blocked placements and rejected fills record their row even when
  the order transaction rolls back, while a fill that fails for a non-risk
  reason leaves no fill-stage row. New read-only
  `GET .../paper/risk-decisions/` supports `account_id`, `link_id`,
  `outcome`, `stage` and `limit` filters. See ADR 0059.
- Append-only paper cash ledger (M5). New `PaperLedgerEntry` rows record
  every cash movement on a simulated account (`initial_deposit`, `trade`
  or `adjustment`) with a per-account sequence, signed amount, fee, balance
  after the entry and optional order, fill and reason. Fills, manual cash
  adjustments, account creation, cloning and reset all write ledger entries
  in the same transaction as the cash change, and entries cannot be updated.
  Reconciliation now derives cash from the ledger, adds `ledger_entry_count`,
  `net_adjustments` and per-entry `ledger_issues`, and reports
  `missing_ledger` and `ledger_mismatch` categories; migration
  `paper_trading.0014` reconstructs the ledger for existing accounts. New
  `GET .../paper/accounts/{account_id}/ledger/` lists entries in order. See
  ADR 0058.
- Paper account reconciliation and order recovery (M4). `reconcile_paper_account`
  now checks every order's fills and status against its lifecycle event log
  as well as stored cash versus fills, reports per-order `order_issues`
  with defect categories in `issues`, and counts healthy open and terminal
  orders instead of flagging them. Migration `paper_trading.0013` backfills
  events for pre-0012 orders from their fills and status. Fault-injection
  tests confirm failed placement, fills, cancellation and expiry roll back
  and retry without duplicate orders, fills or events. See ADR 0057.
- Simulated order-management lifecycle for paper trading (M4). New
  append-only `PaperOrderEvent` rows record every order step
  (`created`, `validated`, `submitted`, `acknowledged`,
  `partially_filled`, `filled`, `rejected`, `cancelled`,
  `expired`) with sequence, status transition, reason and fill details.
  `apps.paper_trading.oms` validates transitions, terminal statuses are
  immutable, partial-fill remainders can be cancelled, and orders accept an
  optional `expires_at` after which the worker expires them with an audit
  entry. Order responses include `events`, and new
  `GET .../orders/{order_id}/` returns one order with fills and lifecycle
  history. Replays and retries do not duplicate events or fills. See
  ADR 0056.
- Engine selection for stored backtest runs (M3). `BacktestRun` now has an
  `engine` field (`bar`, the default, or `event`) and
  `order_time_to_live_bars`; the backtest API and parameter sweeps /
  walk-forward studies accept both. Event runs persist fills with order ids,
  the sequence-numbered `order_events` log and per-bar `portfolio`
  snapshots, record `aegis-event-v1` as their engine version and are
  replayed on verification with the same engine; cache keys separate engines
  and TTL settings. See ADR 0055.
- Event-driven simulation engine for the quantitative engine (M3).
  `apps.backtesting.event_engine.simulate_events` runs signals as explicit
  orders through a `created -> validated -> submitted -> acknowledged ->
  partially_filled -> filled` lifecycle with `rejected`, `cancelled` and
  `expired` terminal states, partial fills under a participation cap, limit
  orders offset from the bar open with a time-to-live, market impact, fees
  and slippage from the shared `ExecutionAssumptions`, portfolio snapshots
  (cash, position, equity, realized PnL), and a sequence-numbered event log.
  Identical inputs always produce identical logs and fills
  (`replay_fills` reproduces the final balances), and baseline market orders
  match the bar engine and vectorized engine. See ADR 0054.
- Shared execution model and vectorized research engine for the
  quantitative engine (M3). `apps.analytics.execution` now holds
  `ExecutionAssumptions` (capital, fee rate, slippage) and the
  `periods_per_year_for` calendar shared with the backtest engine. New
  `apps.analytics.vectorized` simulates target-position signals on
  open/close arrays in float64 and matches the Decimal bar engine
  (`simulate_positions`), evaluates many parameter combinations in one pass
  (`explore_parameters`), and builds deterministic grids
  (`parameter_combinations`). Also fixes an `UnboundLocalError` in the
  backtest engine's `compute_metrics` for wiped-out accounts. See ADR 0053.
- Scheduled sandbox run recovery. `apps.strategies.lifecycle` now owns
  stale-run expiry and expired slot cleanup; the runner service keeps
  expiring stale runs for its workspace before quotas, now with
  `expired: true` in the `sandbox_run.failed` audit metadata. New Celery Beat
  task `apps.strategies.tasks.reap_stale_sandbox_runs` runs every minute (and
  in the desktop scheduler): it fails `running` run records older than
  `SANDBOX_RUNNER_STALE_AFTER_SECONDS`, audits them and deletes expired
  `SandboxSlot` rows. See ADR 0052.
- Strategy state persistence across live runs. Strategies may declare
  `generate_signals(prices, parameters, state)` and return
  `{"signals": [...], "state": {...}}`; the state is a JSON object of at
  most 4096 bytes kept per strategy version in `StrategyState` with a
  `revision` optimistic lock. Paper, broker and scheduled runs read and save
  it, while the run endpoint and backtests stay isolated. New
  `GET/DELETE .../strategies/{id}/versions/{id}/state/` reads or resets state
  (reset is audited as `strategy_state.reset`). Rebuild the sandbox image to
  pick up the harness change. See ADR 0051.
- Strategy run attribution, history and execution metrics. `SandboxRunRecord`
  now records the `strategy_version` that ran and a `trigger` (`api`,
  `paper`, `broker`, `backtest`, `schedule`); the run endpoint, paper links,
  broker links and backtests pass them through `run_strategy_version` and the
  runner service. The sandbox payload is unchanged. New
  `GET .../strategies/{id}/versions/{id}/runs/` lists a version's recent runs
  for any workspace member, and `/metrics/` adds `aegis_sandbox_runs_running`
  and `aegis_sandbox_runs_24h{status=...}`. See ADR 0050.
- Market-data provenance and revision history. `Candle` now stores the
  writing `source` (for example `binance`, `kraken`, `stooq`, `csv` or
  `binance:stream`) and a `revision` number. When a later delivery changes
  OHLCV values, the superseded values are kept in `CandleRevision` with their
  source and the replacement source; identical redelivery creates no history
  row. Adapters publish `provider_name`, `ingest_candles` and
  `ingest_from_adapter` accept a source, and the candle API returns
  `source` and `revision` on each bar. See ADR 0048.
- Deterministic historical market-data replay.
  `apps.markets.replay.replay_candles` returns ordered, canonical bars
  (UTC `Z` timestamps, plain decimals without trailing zeros, current
  `source` and `revision`), a summary with missing-bar/gap counts for fixed
  timeframes, `1w` and `1mo`, and a SHA-256 digest over the canonical JSONL
  lines. New `python manage.py replay_market_data` command supports summary or
  JSONL output, UUID or `EXCHANGE:SYMBOL` instruments, inclusive start/end
  and source filters, and `--fail-on-gaps`. See ADR 0049.
- Legacy candle source backfill. Migration `markets.0006` labels blank
  sources on rows stored before provenance existed when the instrument
  exchange maps to one known writer (`binance`, `kraken`, `stooq`, `aegis`);
  other exchanges stay blank and revisions are unchanged. New
  `python manage.py backfill_candle_sources` command repeats the backfill on
  demand (`--dry-run`, `--exchange`). `seed_demo` labels its generated candles
  `seed`, and the Compose verification link labels its synthetic candles
  `aegis`.
- Real-time stream event anomaly detection. Closed kline events are classified
  as out-of-order (bar older than the newest stored bar), duplicate (identical
  redelivery, no new revision) or delayed (arriving more than two bar lengths
  after the bar start). Counts are exposed through `stream_event_counts()` and
  included in the `realtime_stream` service heartbeat detail.
- Catch-up recovery regression tests in `backend/tests/test_catch_up_recovery.py`.
  They cover the `MAX_CATCH_UP_CANDLES` limit resuming on the next run, a
  failing link not blocking other links (and auto-pausing only itself), earlier
  missed bars being caught up up to the newest passed timestamp, stopping at
  the first pending bar, and the broker strategy link catch-up path with its
  processing claim, stale-claim recovery and order idempotency on rerun.
- Environment template test in `backend/tests/test_env_templates.py` and
  refreshed `.env.example` / `.env.production.example` templates. Both list
  every variable `backend/config/settings.py` reads; the production template
  ships `change-me` placeholders for secrets and keeps every non-optional
  setting non-empty. The test also checks that the production verification
  workflow's `sed` anchors exist in the template.
- Real-time stream service heartbeat. `run_realtime_paper_stream` now records
  a `realtime_stream` `ServiceHeartbeat` at most every
  `REALTIME_STREAM_HEARTBEAT_SECONDS` (default 30). The heartbeat is sent even
  when no links are active or the provider is unreachable; it carries the
  stream count, connection attempts and last error. Service health reports
  `realtime_stream` as ok while it is fresh and clears the previously
  permanent `service_health` alert. `run_stream_supervisor` accepts
  `on_heartbeat` and `heartbeat_seconds`; a failing heartbeat callback is
  logged and does not stop the stream.

- Shared event wakes for server-sent event streams. `apps.events.notify` now
  publishes the topic to Redis pub/sub, and each streaming process listens on
  the wildcard channel. A change made by a Celery worker or another web
  process wakes streams at once. Without Redis the notifier stays in-process
  and streams keep their fallback poll.
- Desktop database backup and restore. The File menu now has **Back Up
  Database...** and **Restore Database...**. Backups use SQLite's online
  backup API; restore validates the file, keeps a `.pre-restore` copy and
  restarts the local server.
- Active session and device management. `GET /api/v1/auth/sessions/`,
  `DELETE /api/v1/auth/sessions/{id}/` and
  `POST /api/v1/auth/sessions/revoke-others/` list and end sessions. Browser
  sessions end after `AEGIS_SESSION_IDLE_TIMEOUT_MINUTES` minutes of
  inactivity. The Account security page shows active devices.
- Strategy version diff and approval before live deployment.
  `GET .../strategies/{id}/versions/{id}/diff/` returns a unified diff,
  and request/approve/reject endpoints record second-person approval. A live
  broker link or live paper route needs an approved strategy version.
- Audit log filters and search. The audit endpoint and CSV export accept
  `q`, `actor`, `target_type`, `start`, `end`, `action` and `limit`.

- Broker open order sync. `POST /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/sync/`
  and the **Sync open orders** button on `/brokers` refresh pending and
  submitted orders from the provider, store fills, cancellations and status
  changes, and write `broker.order_synced` audit events. A Celery Beat task
  runs every 60 seconds, and reconciliation syncs open orders before it
  compares positions.
- Transactional email outbox (`apps.mailer`). Verification, password reset
  and workspace invitation emails use `QueuedEmail`, send immediately, and
  retry failed SMTP sends with exponential backoff through a Celery Beat task.
  Configuration uses `EMAIL_TIMEOUT`, `EMAIL_OUTBOX_MAX_ATTEMPTS`,
  `EMAIL_OUTBOX_RETRY_BASE_SECONDS` and `EMAIL_OUTBOX_RETRY_MAX_SECONDS`.
  Invitations stay valid from the queued message when SMTP is down.
- `python manage.py production_preflight` checks production environment
  settings and exits non-zero on unsafe values. It checks debug mode, the
  secret key, allowed hosts, HTTPS origins, PostgreSQL, broker, email backend,
  sender domain, frontend URL and sandbox runner token.
- Read-only load smoke script at `scripts/load_smoke.py`. It signs in once,
  sends concurrent read requests and reports latency percentiles and requests
  per second.
- Browser tests for workspace member invitations, resend and revoke, the
  signed-in password change flow, and the accept-invite missing-token message.
- Fixed the Backtests page when corporate actions load from the paginated API.
- Workspace member management and email invitations. Owner and admin members
  can list members, invite by email with a role, change roles, remove members,
  resend pending invitations and revoke pending invitations. Invitations expire
  after `WORKSPACE_INVITATION_TTL_DAYS` (default 7 days), use hashed tokens,
  and are accepted on `/accept-invite`. The browser keeps the invitation token
  through sign-in or sign-up and returns to the accept page. The last workspace
  owner cannot be removed or demoted. All changes write audit events.
- Signed-in password change at `POST /api/v1/auth/password/change/` with a
  **Change password** form on Account security. The current password is
  checked, the password policy applies, and the session stays signed in.
- Opt-in live external integration tests in
  `tests/test_live_external_integrations.py`
  (`AEGIS_TEST_LIVE_PROVIDERS=1`). They check real Microsoft and Google
  OIDC discovery and JWKS endpoints, real broker public and auth endpoints,
  and verify real broker credentials when the `AEGIS_TEST_*` credential
  variables are set.
- SSO domain discovery: `GET /api/v1/auth/sso/discover/?email=...` (or
  `?domain=...`) returns active workspace SSO providers for the email domain.
  The sign-in page can find the right workspace provider from the email,
  including the Google client ID for Google SSO.
- Scheduled API token expiry reminders. Workspace owners get one email when a
  token expires within `AEGIS_API_TOKEN_EXPIRY_REMINDER_DAYS` (default 7 days).
  Changing the expiry resets the reminder, and sending writes an audit event.
- Live broker kill switch at
  `GET/POST /api/v1/workspaces/{workspace_id}/brokers/kill-switch/`. Pausing
  live trading blocks new live broker orders, cancels all open broker orders
  and reports orders that could not be canceled. Paper connections keep
  working. `/brokers` has pause and resume controls with an optional reason.
- Backtest cache keys now include a fingerprint of the candle rows in the
  requested range. Corrected, deleted or backfilled candles cause a fresh run
  instead of a stale cached result.
- SSO client secrets are encrypted at rest with `AEGIS_SECRET_ENCRYPTION_KEYS`
  (falling back to broker keys or `DJANGO_SECRET_KEY`). A data migration
  encrypts existing values, legacy plain values still decrypt, and SSO
  settings changes write an audit event.
- Broker order idempotency: `POST .../brokers/{connection_id}/orders/` accepts
  an optional `client_order_id` (up to 120 characters). A repeated key on the
  same connection returns the original order with status 200 and
  `replayed: true`. Automatic broker strategy link orders use deterministic
  keys for each link and candle. Orders now include `client_order_id`.
- API token expiry and last-used controls in the operations UI. Operators can
  set an expiry when they create a token, see active, expired or revoked
  status, extend expiry by 30 days, clear expiry and see the last-used time.
  `PATCH /api/v1/workspaces/{workspace_id}/api-tokens/{token_id}/` updates the
  expiry. Past expiry times are rejected and expired tokens stop working.
- Microsoft Entra ID and generic OpenID Connect single sign-on. Workspace SSO
  settings accept an issuer, Microsoft tenant ID and write-only client secret.
  Login supports ID tokens verified with provider discovery and JWKS keys, or
  an authorization code redirect through `/auth/sso/authorize/`,
  `/auth/sso/callback/` and the `/sso/callback` page. The Operations page has a
  **Single sign-on** settings panel.
- Data quality incident triage: close an incident with an optional note, or
  mute it for 1 hour or 24 hours (API accepts 1 to 10080 minutes). Muted
  incidents stay hidden while the problem persists and reopen when the mute
  expires. The Operations page adds **Close**, **Mute 1h** and **Mute 24h**
  buttons.
- Portfolio rebalance simulation at
  `POST /api/v1/workspaces/{workspace_id}/paper/portfolio/simulate/`. It uses
  the existing exposure and limit helpers to compute target trades, simulated
  exposures and workspace limit breaches without placing orders. The
  `/paper` page has a **Rebalance simulation** panel.
- Backtest result caching: repeated requests with identical strategy version,
  instrument, timeframe, range, capital, fees, slippage, participation, impact
  and parameters reuse the latest completed run. The response includes
  `cached: true` and the run is not executed again.
- Route automatic paper strategy links to a broker connection, so the same
  strategy links on `/paper` can trade a live or paper broker account.
- Server-sent event stream for broker account, positions and orders. The
  `/brokers` page updates live instead of polling every 10 seconds.
- Binance Spot, Interactive Brokers (Client Portal Web API) and MT5 bridge
  broker adapters, plus provider options in the broker form.
- Pre-trade order checks: symbol mapping per connection, broker minimum
  quantity and notional, instrument lot and tick size, buying power and
  trading hours.
- Two-person approval for live broker connections and live strategy links,
  with a risk confirmation and audit records.
- Broker credential key rotation (`AEGIS_BROKER_ENCRYPTION_KEYS` and
  `rotate_broker_credentials`) and rejection of withdrawal or transfer
  permissions on credentials.
- Scheduled broker connection monitoring and reconciliation reports with
  workspace alerts, broker incidents with acknowledge and resolve actions,
  and a legal and compliance review checklist.
- Desktop strategy runner: the desktop app runs strategy code for backtests
  and automatic links in a child process of the bundled backend, with a clean
  environment, timeout and output limit. No Docker install is needed. Set
  `SANDBOX_RUNNER_URL` to use an external runner instead.
- Desktop Help menu item "Check for Updates" reads the latest GitHub release
  and opens its page when a newer version exists (`AEGIS_UPDATE_URL` can
  override the feed).
- Desktop app improvements: an in-process scheduler runs background jobs
  without Redis or Celery, eager task mode handles new candles at once, and
  the Electron shell adds a startup screen, single-instance lock, remembered
  window bounds, native menu, backend log file and safer navigation.
- Broker connections for simulated and Alpaca accounts, encrypted broker
  credentials, account snapshots, a broker order ticket and a `/brokers` page.
  Live mode is guarded by `AEGIS_ALLOW_LIVE_TRADING`.
- Automatic broker strategy links. Active links run on new candles and send
  target-position changes as market orders. The `/brokers` page can add,
  pause, resume and remove links.
- Service heartbeats and `service_health` alerts for Celery worker/Beat, the
  real-time stream and old queue backlog, with a `/system-health/` API.
- Backtest-to-paper drift alerts (`backtest_drift`) with per-link drift fields,
  scheduled checks and optional automatic pause.
- Market data quality incidents and quarantine state, repair/cross-check tasks
  and `GET /instruments/quality/incidents/`.
- Second market data provider (Kraken) with Binance failover and cross-check.
- Realistic paper fills: spread, fill delay, volume limits and partial fills,
  plus stop orders.
- Email verification (optional requirement) and TOTP two-factor login with
  recovery codes.
- Parameter sweeps, walk-forward backtests and multi-leg portfolio backtests.
- Alert acknowledge, snooze, assign and escalation, plus Slack/Discord webhook
  formats.
- Paper account reset, clone, archive, cash adjustment, bulk pause/resume and
  an incident timeline.
- Workspace API tokens with `read` and `write` scopes, and scheduled CSV
  reports by email.
- Faster browser tests with `AEGIS_FAST_PASSWORD_HASHER=1` and the
  `prepare_e2e` management command.
- Alert delivery retries with exponential backoff, failed-delivery view,
  test-send action, UTC quiet hours, severity routing and a scheduled
  delivery worker.
- Market data quality monitor for stale candles, gaps, duplicate bars,
  outliers and clock drift, with a per-market API, an Operations card and a
  paper fill gate.
- Automatic paper safety pauses on daily loss breaches, stale data and
  repeated sandbox failures, plus an account kill switch and resume controls.
- Frontend controls for alert settings, alert deliveries, runner health,
  market data quality, portfolio limits and exposures, link performance and
  matching backtest comparison, and account pause/resume.
- Playwright browser tests and backend tests for the new operations and paper
  controls.
- Scheduled Production verification workflow that runs the live Binance stream
  test and the production Compose worker-to-sandbox paper link check, plus the
  `verify_compose_paper_link` management command.
- Per-link paper performance endpoint with fees, slippage cost, drawdown and a
  side-by-side comparison against the matching completed backtest.
- Dedicated sandbox runner service with a narrow token-protected HTTP API,
  workspace and global concurrency quotas, per-minute rate quotas and run
  auditing. Only the runner service mounts the Docker socket.
- Workspace alert email and webhook delivery with per-event deduplication,
  resolve notices, delivery records and a notification settings API.
- Workspace portfolio limits for gross exposure, net exposure, instrument
  exposure, account allocation, link allocation and daily loss, with a
  portfolio limits and exposures API.
- Real-time Binance kline stream worker (`run_realtime_paper_stream`) that
  stores closed candles and triggers automatic paper strategy links, and
  reconnects at once when the active stream list changes.
- Opt-in live Binance stream integration test
  (`AEGIS_TEST_REALTIME=1`, `tests.test_realtime_integration`).
- Workspace alerts for strategy link failures and risk limit blocks, an audit
  log API and an `/operations` dashboard page.
- Full production Compose stack (`docker-compose.prod.yml`), worker image with
  the Docker CLI, production env example and expanded deployment guide.
- Password reset by email with single-use tokens and a `/reset-password` page.
- Demo seeding command `python manage.py seed_demo` with a user, workspace,
  candles, strategy, paper account and strategy link.
- GitHub Actions CI pipeline for backend checks and tests plus frontend
  typecheck and build.
- Fast password hasher while tests run, including under `python -m pytest`.
- Playwright browser tests for signup, workspace and strategy creation, paper
  orders with the kill switch, and viewing a backtest, wired into CI.
- Short positions in paper trading with updated risk limits, position
  snapshots, automatic link targets and UI text.
- Paper account equity history chart and a slippage field on `/paper`.
- UI forms for signup, workspace creation and strategy creation.
- Health endpoint `GET /healthz/`.
- Backend and frontend Dockerfiles, `.env.example` and deployment guide.
- Negative workspace security tests.
- `LICENSE`, `CONTRIBUTING.md`, issue templates and pull request template.
- Paper trading terminal and live price chart (ADR 0093). `/paper` now opens
  on the chart, a compact Buy/Sell order ticket (Market, Limit or Stop, quick
  25/50/100% quantity, estimated total) and Positions/Orders tabs. Every
  advanced panel (account details and equity history, portfolio limits,
  automatic-trading and account kill switches, paper accounts, strategy links,
  link performance, rebalance simulation, cash reconciliation, account tools and
  help) moved into a searchable "Extra options" drawer that opens from the
  terminal bar. The chart polls the newest bars every 15 seconds while the tab
  is visible and shows a Live/Reconnecting status with the last update time.
  `GET /api/v1/instruments/{id}/candles/` accepts `refresh=true` to first pull
  the newest closed bars from the configured market data provider (throttled
  per instrument and timeframe; provider failures never fail the read) and
  reports the outcome in the `X-Aegis-Candle-Status` header (`refreshed`,
  `throttled`, `timeframe`, `unsupported` or `error`).
- Real candle history commands (ADR 0093). `python manage.py sync_candles
  [--instrument SYMBOL] [--timeframe TF] [--bars 500] [--replace]` downloads
  recent closed candles for every (or the chosen) instrument and timeframe
  from the configured providers; `--replace` removes stored rows outside the
  fetched history. `seed_demo` now loads real Binance history for BTCUSDT and
  ETHUSDT first and only falls back to generated `seed` candles when providers
  are unreachable; pass `--synthetic` to force generated candles.

### Changed

- Provider-aware chart timeframes and more demo instruments (ADR 0095). The
  instruments API now returns `available_timeframes`: the timeframes a
  registered market data provider can serve for that instrument's market and
  exchange. On `/paper` the chart picker lists instruments that have at least
  one such timeframe, the timeframe buttons show only the supported ones, and
  switching instrument moves to a supported timeframe - picking a US stock
  like AAPL now lands on `1d` instead of an empty `1h` chart. The order
  ticket still lists every instrument. `seed_demo` now seeds eight crypto
  pairs (BTC, ETH, BNB, SOL, XRP, ADA, DOGE, LTC) with hourly and daily
  candles and nine US stocks and ETFs (AAPL, MSFT, NVDA, TSLA, AMZN, GOOGL,
  META, SPY, QQQ) with daily candles, topping up series that hold only a few
  bars. Generated demo bars and provider bars are never mixed: a generated
  series is replaced as a whole by provider history - on a later
  `seed_demo` run with a reachable provider, or when the chart refreshes it -
  instead of being extended with real bars at a different price level. A
  series whose generated fallback was refreshed with real bars used to show a
  false price jump that blocked paper fills (ADAUSDT 1h). No model, migration
  or environment key changed.
- Plain-language frontend with a shared Extra options drawer (ADR 0094).
  `/` walks through three steps - pick a strategy, choose a version, try it
  with sample prices - and moves creating strategies and versions, code,
  approval requests and comments into the drawer. `/backtests` opens with the
  setup form, the run list and the selected run's metrics, equity curve and
  trades; costs, data quality, sweeps and walk-forward, portfolio backtests,
  experiments, comparison, corporate actions, verification and comments moved
  into the drawer. `/brokers` keeps the account, order ticket and orders on
  screen and moves the kill switch, connections, adding a connection, account
  tools, symbol map, reconciliation, strategy links and readiness into the
  drawer. `/operations` shows open alerts and system status first and moves
  account security, alert settings, alert deliveries, runner health, market
  data quality, audit log, usage, service health, alert actions, incidents,
  members, single sign-on, API tokens and scheduled reports into the drawer.
  The drawer is searchable, lists every section with a one-line summary and
  backs onto the section list; `+ New strategy` and `+ New version` open it on
  the matching form. The sign-in single sign-on form and the manual 2FA setup
  link are collapsed behind plain-language summaries. Browser tests were
  updated for the drawer.
- Next.js dev proxy timeout raised for long requests. `frontend/next.config.ts`
  sets `experimental.proxyTimeout` to 180 seconds so slow inline batch runs
  (sweeps and walk-forward studies with eager Celery) no longer make the local
  dev proxy answer 500 "socket hang up" after its 30-second default. Browser
  test timeouts were widened for the slower dev backend, the account tools flow
  now works on a freshly cloned paper account instead of a fixed seeded one, and
  the walk-forward study picks the widest stored price window.
- Frontend visual refresh and dark mode. The shared stylesheet now uses a warm
  light palette and a matching dark palette through CSS variables, with the
  remaining hard-coded badge and status colours moved to variables too
  (`ExperimentsPanel`, `OperationsPage`). The header is a sticky app bar with
  the Aegis mark, active-page highlighting, a user avatar and a sun/moon theme
  toggle (`frontend/components/ThemeToggle.tsx`) that stores the choice in
  `localStorage` and otherwise follows the system preference; an inline script
  in the layout applies the theme before first paint. Cards, buttons, inputs,
  tables and charts were restyled, and the sign-in, invitation and
  email-verification pages use a centered auth card.
- Repository documentation polish. Added an index of all 91 architecture
  decision records (`documentation/decisions/README.md`) and refreshed the
  README: current project status, documentation links (compliance review and
  follow-up roadmap), key decisions through ADR 0092, and roadmap milestones
  10–12.
- The `signal_timeframe` candle range is now capped at
  `MAX_BACKTEST_CANDLES` (5000 candles) like the main timeframe. A run with a
  coarse main timeframe and a fine signal timeframe could previously load an
  unbounded number of signal candles in the worker. The limit is checked when
  the run is created (`signal_timeframe` field error) and again before the
  worker reads the signal candles.
- `backup_database` now writes to a temporary `.partial` file beside the
  destination and atomically renames it into place after the dump is flushed
  to disk. A failed write (for example a full disk or an unwritable path) raises
  a clear `CommandError`, removes the temporary file and leaves any previous
  backup at the destination intact (Phase 11, ADR 0073).
- Event notifier no longer bumps a topic version twice for one `notify`.
  Redis wake payloads now carry a per-process origin (`{"origin": ..., "topic": ...}`),
  and the listener skips the echo of its own publish because `notify` already
  bumped the local version. Publishes from other processes still wake the
  stream immediately; a bare topic from an older process is treated as remote.

- Paper safety pauses now auto-resume once their cause clears. Accounts
  auto-paused by the daily loss limit resume on the next UTC day or when the
  limit is raised or removed; links auto-paused by bad market data resume when
  candle quality is healthy again; links auto-paused after repeated sandbox
  failures retry after `PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES` (default `60`,
  `0` keeps them manual). Auto-resume mirrors manual resume: it clears the
  pause fields, moves active links to the newest stored candle, resolves the
  alert and audits `paper_account.auto_resumed` or
  `paper_strategy_link.auto_resumed`. Backtest drift pauses and manual kill
  switches are never auto-resumed.
- Binance region blocks (HTTP 451) are reported clearly instead of as a bare
  status code. `BINANCE_API_BASE_URL` (default `https://api.binance.com`) is
  now configurable, so public candle fetches can use Binance's market-data-only
  hosts (`https://data-api.binance.vision` and
  `wss://data-stream.binance.vision`) where Binance refuses its trading hosts.
  Candle syncs still fall back to Kraken. The real-time stream worker logs the
  hint and records it in its `realtime_stream` heartbeat, the Binance broker
  adapter explains the block, and the opt-in live stream test skips on HTTP 451
  while the scheduled CI job uses the market-data-only stream host.
- Frontend navigation is trimmed to Strategies, Backtests and Paper trading;
  Brokers and Operations moved into a "More" menu in the app bar.
- Next.js response compression is turned off (`compress: false` in
  `frontend/next.config.ts`). Next.js buffers proxied responses while
  compressing them, so server-sent events such as the live paper account
  stream never reached the browser; an HTTPS reverse proxy in front of the app
  can still compress ordinary responses.

### Fixed

- The paper page kill switch no longer flips back by itself. The first
  `GET .../paper/control/` read made when the page opened could answer after
  a pause or resume click and put the old state back on the button; a read
  that a newer toggle has superseded is now ignored.
- Paper account live stream freshness. The server-sent event stream
  (`GET .../paper/accounts/{id}/stream/`) built every snapshot from the account
  object loaded when the connection opened, so a pause or resume made while the
  page was open was pushed back to the browser as the previous state and the
  button flipped back. `paper_account_stream_events` now reloads the account
  for each snapshot; `backend/tests/test_paper_stream.py` covers the change.
- Running the same backtest twice no longer creates a duplicate row in the run
  list. When the second request returns a cached run that is already listed,
  the existing row moves to the top instead of being added again under the
  same React key.
- The backtest form no longer starts with a fixed January 2025 date range that
  predates the stored candles. It loads the stored coverage for the selected
  instrument and timeframe, fills Start and End with the first and last
  available candle in local time until the dates are edited, shows the
  coverage with a "Use available range" button, and says so when no candles
  are stored. The Strategy dropdown now defaults to the first strategy that
  has a version instead of the first alphabetically, which could leave the
  form on "No versions" and refuse to submit. The pending-runs note now
  mentions the worker and the inline `AEGIS_CELERY_TASK_ALWAYS_EAGER` option,
  and the README local setup explains running backtests without Redis, Celery
  or Docker.
- Experiment export, pre-registration and registry tests now compare metrics
  the way the active database stores them (refreshing from the database, or
  through `_normalize_metrics` for the verification report), so the suite
  passes on PostgreSQL as well as SQLite. PostgreSQL `jsonb` can normalise an
  integral float metric (for example a very large annualized return) to an
  integer. Verified with the full backend suite against a temporary
  PostgreSQL 19 cluster started from the locally installed PostgreSQL 19
  binaries.
- `tests.test_api_token_rate_limit` no longer flakes when the two requests
  cross a minute boundary. The limiter uses fixed one-minute windows, so the
  test now pins the middleware's clock inside a single window instead of
  relying on both requests landing in the same minute.
- The scheduled Production verification workflow now sets `DOCKER_GID` to the
  host Docker socket's group id instead of `0`. On GitHub's Linux runners the
  socket is owned by the `docker` group, so the non-root Compose runner got
  `permission denied` on `/var/run/docker.sock` and the worker-to-sandbox check
  failed every night.
- The live paper account stream now reaches the browser. `GET
  .../paper/accounts/{id}/stream/` skips DRF content negotiation, so the
  `Accept: text/event-stream` header browsers send no longer returns 406, and
  sends `Content-Encoding: identity`; together with the Next.js compression
  change the "Today P&L" tile and live equity updates on `/paper` refresh from
  the stream again. The page also keeps the stream's intraday P&L when a REST
  detail reload replaces the account object.

## Earlier milestones

- Background backtests through Celery with safe queue failure handling.
- Paper account risk limits and a workspace kill switch.
- Reliable automatic paper trading with retries, catch-up, stale claims and
  idempotent orders.
- Hardened Docker strategy sandbox with per-workspace concurrency slots.
- Market data ingestion, Binance Spot adapter and scheduled sync.
- Backtesting engine, paper trading accounts, orders and fills.
- Next.js dashboard for strategies, backtests and paper trading.
- Workspace tenancy, authentication, roles and audit log.
