# Follow-up roadmap for Project Aegis

This file tracks the brainstormed follow-up ideas, ranked by value. Each item
is a multi-step feature. Status values: `not started`, `in progress`,
`done`.

| # | Idea | Value | Status |
| - | ---- | ----- | ------ |
| 1 | Multi-asset market data (equities, forex, ETFs) plus corporate actions | Highest | done |
| 2 | Intraday and multi-timeframe backtesting with realistic execution | High | in progress |
| 3 | Portfolio-level risk and optimization (VaR, stress tests, rebalancing) | High | not started |
| 4 | Strategy templates, version diff and sharing | High | not started |
| 5 | External notification integrations (Slack, Telegram, Discord) | Medium-High | not started |
| 6 | Observability and tracing (OpenTelemetry) | Medium-High | not started |
| 7 | Billing and usage quotas | Medium | not started |
| 8 | Single sign-on and finer role-based access | Medium | not started |
| 9 | Research helpers for factors and regimes | Medium | not started |
| 10 | Developer surface: OpenAPI spec and client SDK | Medium | not started |
| 11 | Data retention, audit export and compliance tooling | Medium-Low | not started |
| 12 | Mobile and responsive dashboard improvements | Medium-Low | not started |

## Idea 2: intraday and multi-timeframe backtesting with realistic execution

Status: in progress (phase 1: session-aware annualisation and participation limits done).

Why: current backtests already accept intraday timeframes, but execution
assumes continuous markets, full fills at the open, and fixed periods per
year. Realistic intraday work needs session-aware annualisation, volume-aware
fills, limit orders and market impact.

Phase 1 (next): document the execution model and add session-aware periods
per year plus a participation-rate limit on fills.

## Idea 1: multi-asset market data and corporate actions

Why: the platform models many markets, but only Binance and Kraken crypto
adapters exist. Real equities and forex providers plus dividend and split
handling make backtests and paper trading usable for non-crypto strategies.

Phase 1 (done): added a `CorporateAction` model (dividend, split, reverse
split, merger, spin-off, rights issue) with validation, uniqueness and
protected delete; added a `MarketDataAdapter` protocol so new providers follow
one contract.

Phase 2 (done): added the Stooq end-of-day adapter for equities, ETFs and
indices; wired CorporateAction adjustment into ingestion (auto-applied to
stored candles); exposed corporate actions at
`GET /api/v1/instruments/{id}/corporate-actions/` and in the frontend API.

## Notes

- Implement one idea at a time. Each idea needs its own migration, tests and
  documentation update before the next starts.
- Keep the paper-only safety rule: no live broker trading.
- Commit and push after each idea phase.