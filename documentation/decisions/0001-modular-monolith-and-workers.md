# ADR 0001 — Modular monolith with scalable workers

- Status: Accepted
- Date: 2026-12-16

## Context

Aegis must serve many markets and many independent strategies, some of them
asynchronous and some supplied by untrusted users. The first version must be
small enough to build and test by a small team.

## Decision

- One Django project organised into Django apps with strict dependency rules.
- Celery workers handle long-running work: data ingestion, backtests, paper
  trading scheduling and strategy execution.
- PostgreSQL is the single source of truth. Redis is the cache and broker.
- No Kubernetes, Kafka or microservices in v0.1.

## Consequences

- Deployment is simple: web process, worker process, PostgreSQL, Redis.
- Module boundaries are enforced by code review and import rules, not by the
  network.
- Untrusted strategy code is kept out of Django by running it in a separate
  sandboxed worker process, not by splitting the whole system into services.
- A module can be extracted later if it needs independent scaling, without
  changing the data model.
