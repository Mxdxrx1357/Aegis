# Follow-up roadmap for Project Aegis

This file tracks the brainstormed follow-up ideas, ranked by value. Each item
is a multi-step feature. Status values: `not started`, `in progress`,
`done`.

| # | Idea | Value | Status |
| - | ---- | ----- | ------ |
| 1 | Multi-asset market data (equities, forex, ETFs) plus corporate actions | Highest | done |
| 2 | Intraday and multi-timeframe backtesting with realistic execution | High | done |
| 3 | Portfolio-level risk and optimization (VaR, stress tests, rebalancing) | High | done |
| 4 | Strategy templates, version diff and sharing | High | done |
| 5 | External notification integrations (Slack, Telegram, Discord) | Medium-High | done |
| 6 | Observability and tracing (OpenTelemetry) | Medium-High | done |
| 7 | Billing and usage quotas | Medium | done |
| 8 | Single sign-on and finer role-based access | Medium | done |
| 9 | Research helpers for factors and regimes | Medium | done |
| 10 | Developer surface: OpenAPI spec and client SDK | Medium | done |
| 11 | Data retention, audit export and compliance tooling | Medium-Low | in progress |
| 12 | Mobile and responsive dashboard improvements | Medium-Low | done |

## Status notes (checked 28 Dec 2026)

- Idea 1: done. Stooq end-of-day adapter, `CorporateAction` model and
  ingestion adjustment, corporate actions API.
- Idea 2: done. Session-aware annualisation and participation limits (ADR
  0042); market impact; higher-timeframe signals (`signal_timeframe`); limit
  orders in the bar engine; shared execution model (ADR 0053); event-driven
  engine with partial fills, limit orders and order lifecycle (ADR 0054);
  engine selection per run (ADR 0055).
- Idea 3: done. VaR/CVaR and stress helpers (ADR 0043); per-account and
  workspace VaR/stress endpoints; rebalance simulation; mean-variance target
  weights and rebalance deltas; paper UI panels and stress alerts.
- Idea 4: done. Built-in strategy templates and cloning; version diff and
  two-person approval; strategy sharing and comments; share links with
  revoke and audit events.
- Idea 5: done. Alert webhook formats for Slack, Discord, Microsoft Teams
  and Telegram, Telegram chat id setting, retries, quiet hours and severity
  routing.
- Idea 6: done. Request IDs; Prometheus `/metrics/` with shared Redis
  counters; optional OpenTelemetry tracing with middleware and Celery
  signals (`OTEL_*` settings).
- Idea 7: done. Stripe plans, Checkout, customer portal and signed webhook;
  plan usage limits; workspace quotas and UI warnings.
- Idea 8: done. Google, Microsoft Entra ID and generic OpenID Connect SSO;
  SSO domain discovery; four workspace roles with capability checks and
  scoped API tokens.
- Idea 9: done. Factor and regime helpers (`apps.analytics.factors`,
  `apps.analytics.regimes`), API endpoint and UI.
- Idea 10: done. drf-spectacular schema at `/api/schema/`, committed
  `backend/openapi.yaml`, generated Python SDK in `sdk/python/generated` and
  the `sdk.yml` CI workflow.
- Idea 11: in progress. Retention tasks and prune commands, filtered audit
  export (JSON/CSV) and the compliance checklist exist. Open launch items in
  `documentation/compliance/broker-trading-review.md`: legal sign-off per
  jurisdiction, terms/risk disclosure/privacy policy updates, provider API
  key guides and a staging runbook dry run.
- Idea 12: done. Mobile layout hook (`useIsMobile`), stacked-table CSS and
  Playwright mobile checks at 390 px.

## Idea 2: intraday and multi-timeframe backtesting with realistic execution

Status: done.

Why: backtests accept intraday timeframes. Realistic intraday work needs
session-aware annualisation, volume-aware fills, limit orders and market
impact.

Done: session-aware periods per year and participation limits (ADR 0042);
market impact; higher-timeframe signals with `signal_timeframe`; bar-engine
limit orders (`limit_offset_bps`); the shared execution model (ADR 0053);
the event-driven engine with partial fills, resting/expiring limit orders and
an order lifecycle log (ADR 0054); and per-run engine selection (ADR 0055).

## Idea 1: multi-asset market data and corporate actions

Why: the platform models many markets, and needs more than crypto adapters.
Real equities and forex providers plus dividend and split handling make
backtests and paper trading usable for non-crypto strategies.

Phase 1 (done): added a `CorporateAction` model (dividend, split, reverse
split, merger, spin-off, rights issue) with validation, uniqueness and
protected delete; added a `MarketDataAdapter` protocol so new providers follow
one contract.

Phase 2 (done): added the Stooq end-of-day adapter for equities, ETFs and
indices; wired CorporateAction adjustment into ingestion (auto-applied to
stored candles); exposed corporate actions at
`GET /api/v1/instruments/{id}/corporate-actions/` and in the frontend API.

## Decision notes

- Binance Agentic MCP server (28 Dec 2026): do not adopt now. The hosted
  server (`https://agent.binance.com/mcp/agentic`) uses OAuth for AI chat
  clients (Claude, ChatGPT, Codex, VS Code). It trades only in a manually
  funded Binance Agentic sub-account, has no withdrawal scope and asks for
  confirmation before each order. Aegis is a server-side, paper-first
  platform with multi-broker routing, idempotent orders, kill switches and a
  compliance review. It already uses Binance signed REST and WebSocket APIs.
  Revisit only if Aegis adds a human-driven AI assistant that needs Binance
  account tools.

## Notes

- Implement one idea at a time. Each idea needs its own migration, tests and
  documentation update before the next starts.
- Keep the paper-only safety rule: no live broker trading.
- Commit and push after each idea phase.
