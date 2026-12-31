# Architecture decision records

Every architecture decision is a numbered, immutable record. ADRs are written
after the work they describe and stay in place once accepted, so the set is a
history of the platform as well as a reference for how it works today. All
records below are accepted.

New records take the next free number: `documentation/decisions/NNNN-short-title.md`,
starting with `# NNNN - Title`, a `## Status` section and then Context,
Decision and Consequences. See [Development conventions](../conventions.md).

| ADR | Title |
| --- | --- |
| [0001](0001-modular-monolith-and-workers.md) | Modular monolith with scalable workers |
| [0002](0002-market-data-schema.md) | Market data schema |
| [0003](0003-identity-and-workspace-tenancy.md) | Identity and Workspace Tenancy |
| [0004](0004-market-data-ingestion.md) | Market Data Ingestion |
| [0005](0005-binance-spot-adapter.md) | Binance Spot Adapter |
| [0006](0006-scheduled-market-data-sync.md) | Scheduled Market Data Sync |
| [0007](0007-strategy-execution-isolation.md) | Strategy Execution Isolation |
| [0008](0008-strategy-definitions-and-immutable-versions.md) | Strategy Definitions and Immutable Versions |
| [0009](0009-workspace-scoped-strategy-api.md) | Workspace-Scoped Strategy API |
| [0010](0010-strategy-runner-contract.md) | Strategy Runner Contract and Input/Output Checks |
| [0011](0011-strategy-run-endpoint.md) | Strategy Run Endpoint |
| [0012](0012-nextjs-frontend-and-api-proxy.md) | Next.js Frontend and API Proxy |
| [0013](0013-backtesting-engine.md) | Backtesting Engine, Costs and Results |
| [0014](0014-paper-trading-engine.md) | Paper Trading Engine |
| [0015](0015-dashboard-pages-and-analytics.md) | Dashboard Pages and Analytics Display |
| [0016](0016-automatic-paper-trading.md) | Automatic Paper Trading for Strategy Links |
| [0017](0017-sandbox-hardening.md) | Strategy Sandbox Hardening |
| [0018](0018-background-backtests.md) | Background Backtests |
| [0019](0019-paper-risk-limits-and-kill-switch.md) | Paper Risk Limits and Kill Switch |
| [0020](0020-reliable-automatic-paper-trading.md) | Reliable Automatic Paper Trading |
| [0021](0021-continuous-integration.md) | Continuous integration |
| [0022](0022-paper-parity-slippage-and-equity-history.md) | Paper parity: slippage and daily equity history |
| [0023](0023-backtest-analysis-and-export.md) | Extended backtest analysis and trade export |
| [0024](0024-candle-quality-checks.md) | Candle quality checks |
| [0025](0025-paper-short-positions.md) | Short positions in paper trading |
| [0026](0026-browser-tests-and-paper-ui.md) | Browser tests and paper UI updates |
| [0027](0027-real-time-paper-stream.md) | Real-Time Binance Stream for Automatic Paper Trading |
| [0028](0028-operations-alerts-and-audit-api.md) | Operations Alerts and Audit Log API |
| [0029](0029-production-stack-and-password-reset.md) | Production Compose Stack and Password Reset |
| [0030](0030-scheduled-production-verification.md) | Scheduled production verification |
| [0031](0031-link-performance-and-backtest-comparison.md) | Per-link performance and backtest comparison |
| [0032](0032-dedicated-sandbox-runner-service.md) | Dedicated sandbox runner service |
| [0033](0033-alert-email-and-webhook-delivery.md) | Alert email and webhook delivery |
| [0034](0034-workspace-portfolio-limits.md) | Workspace portfolio limits |
| [0035](0035-alert-delivery-retries-quiet-hours-and-routing.md) | Alert delivery retries, quiet hours and severity routing |
| [0036](0036-market-data-quality-monitor-and-fill-gate.md) | Market data quality monitor and paper fill gate |
| [0037](0037-paper-safety-pauses-and-kill-switches.md) | Paper safety pauses and kill switches |
| [0038](0038-operations-and-paper-dashboard-controls.md) | Operations and paper dashboard controls |
| [0039](0039-operations-reliability-and-security.md) | Operations reliability, realistic fills and account security |
| [0041](0041-corporate-action-adjustment.md) | Corporate Action Adjustment Conventions |
| [0042](0042-session-aware-annualisation-and-participation.md) | Session-Aware Annualisation and Participation Limits |
| [0043](0043-portfolio-risk-helpers.md) | Portfolio Risk Helpers |
| [0044](0044-api-token-scopes.md) | API Token Scopes |
| [0045](0045-broker-connections.md) | Broker Connections and Live Orders |
| [0046](0046-desktop-strategy-execution.md) | Desktop Strategy Execution |
| [0047](0047-paper-safety-pause-auto-resume.md) | Paper safety pause auto-resume |
| [0048](0048-market-data-provenance-and-revisions.md) | Market-data provenance and revision history |
| [0049](0049-deterministic-market-data-replay.md) | Deterministic market-data replay |
| [0050](0050-strategy-run-attribution-and-history.md) | Strategy run attribution and execution history |
| [0051](0051-strategy-state-persistence.md) | Strategy state persistence across runs |
| [0052](0052-sandbox-run-lifecycle-recovery.md) | Sandbox run lifecycle recovery and scheduled reaper |
| [0053](0053-shared-execution-model-and-vectorized-engine.md) | ﻿# 0053 - Shared execution model and vectorized research engine |
| [0054](0054-event-driven-simulation-engine.md) | Event-driven simulation engine |
| [0055](0055-backtest-engine-selection-and-event-log.md) | Backtest engine selection and event log persistence |
| [0056](0056-simulated-order-lifecycle-event-log.md) | Simulated order lifecycle event log |
| [0057](0057-paper-reconciliation-and-order-crash-recovery.md) | Paper reconciliation and order crash recovery |
| [0058](0058-paper-cash-ledger.md) | Append-only paper cash ledger |
| [0059](0059-paper-risk-decision-log.md) | Paper risk-decision log and unified risk gate |
| [0060](0060-paper-drawdown-monitoring.md) | Paper drawdown monitoring and drawdown safety pauses |
| [0061](0061-paper-execution-anomaly-detection.md) | Paper execution anomaly detection |
| [0062](0062-paper-incident-timeline-risk-alerts.md) | Paper incident timeline includes risk and execution alerts |
| [0063](0063-scheduled-job-ledger.md) | Scheduled job ledger with leases, retries and dead letters |
| [0064](0064-task-queue-isolation.md) | Task queues isolate the trading loop, backtests and maintenance |
| [0065](0065-graceful-shutdown.md) | Graceful shutdown and idempotent restart behaviour |
| [0066](0066-workspace-access-control-matrix.md) | Exhaustive workspace access-control matrix |
| [0067](0067-market-data-feed-metrics.md) | Market-data feed, quality and heartbeat metrics |
| [0068](0068-paper-order-risk-metrics.md) | Paper order lifecycle and risk-decision metrics |
| [0069](0069-structured-json-logging.md) | Optional structured JSON application logs |
| [0070](0070-process-resource-metrics.md) | Web process resource gauges |
| [0071](0071-integrity-verification-command.md) | Global paper-trading data integrity check |
| [0072](0072-audit-log-hash-chain.md) | Tamper-evident audit log hash chain |
| [0073](0073-atomic-backup-writes.md) | Atomic backup file writes |
| [0074](0074-nightly-security-scan.md) | Nightly scheduled security scan |
| [0075](0075-unified-event-journal.md) | Unified event journal and deterministic replay |
| [0076](0076-paper-reconciliation-auto-halt.md) | Scheduled paper reconciliation with automatic halt and resume |
| [0077](0077-fault-injection-and-endurance-suite.md) | Fault-injection matrix and endurance recovery equivalence |
| [0078](0078-oms-state-ownership-and-db-integrity.md) | OMS state ownership, idempotency conflicts and database integrity |
| [0079](0079-independent-paper-risk-engine.md) | Independent paper risk engine with injected account metrics |
| [0080](0080-scheduled-job-liveness-alerts.md) | Scheduled-job liveness and overdue alerting |
| [0081](0081-paper-operations-status.md) | Read-only operator status for autonomous paper operation |
| [0082](0082-autonomous-paper-acceptance.md) | Autonomous paper acceptance suite |
| [0083](0083-research-experiment-registry.md) | Research experiment registry |
| [0084](0084-market-data-adapter-contract.md) | Provider-independent market data adapter contract |
| [0085](0085-market-provider-registry.md) | Market-data provider registry with capability-driven failover |
| [0086](0086-provider-drift-self-check.md) | Scheduled market-data provider drift self-check |
| [0087](0087-preregistered-and-batch-experiments.md) | Pre-registered and batch-level experiments |
| [0088](0088-experiment-export-and-retention.md) | Experiment export bundles and retention policy |
| [0089](0089-experiment-verification-history-ui.md) | Experiment reproducibility UI and stored verification history |
| [0090](0090-live-provider-smoke-tests.md) | Opt-in live market data provider smoke tests |
| [0091](0091-yahoo-finance-equities-provider.md) | Yahoo Finance equities provider as the default feed |
| [0092](0092-live-trading-readiness-preflight.md) | Read-only live-trading readiness preflight |
| [0093](0093-live-candles-and-paper-terminal.md) | Live candle refresh and the paper trading terminal |
| [0094](0094-plain-language-frontend-extra-options.md) | Plain-language frontend with a shared Extra options drawer |
| [0095](0095-provider-aware-chart-instruments.md) | Provider-aware chart timeframes and more demo instruments |
