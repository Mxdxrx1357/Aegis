# 0030 — Scheduled production verification

## Context

The live Binance stream test and the production Compose worker-to-sandbox path
were manual checks. A regression in Binance connectivity, Celery routing,
worker configuration or the sandbox runner could reach `main` without a signal.

## Decision

Add `.github/workflows/production-verification.yml`. It runs every day at
03:17 UTC, on manual dispatch, and on pushes to `main` and pull requests that
touch the production Compose stack, the Dockerfiles, the sandbox/runner code or
the workflow itself. Jobs:

- **Live Binance stream test** runs
  `AEGIS_TEST_REALTIME=1 python manage.py test tests.test_realtime_integration`.
- **Production Compose worker-to-sandbox check** builds the sandbox and Compose
  images, starts `docker-compose.prod.yml` with a temporary `.env`, runs
  `python manage.py verify_compose_paper_link` in the backend service, and
  always removes the stack and volumes.
- **Backup restore drill** runs `python manage.py restore_drill`.
- **Failure tracking** (`report-failure`) opens or updates an issue labeled
  `production-verification` with the failing checks and the run link when any
  job fails. Pull requests from forks are skipped because they get a read-only
  token.

`verify_compose_paper_link` creates a temporary workspace, account and link,
ingests one new candle through `ingest_candles`, and waits for a filled paper
order from the normal worker task. It does not use a fake runner.

## Consequences

The job sets `DOCKER_GID` to the host Docker socket's group id so the
non-root Compose runner can use the mounted socket. Scheduled failures show a
broken external dependency or production wiring early, and the tracking issue
keeps a nightly failure visible until it is fixed. The Compose job takes
several minutes and needs a Docker daemon on the runner. Credentials stay in
the workflow environment and a temporary `.env` that is never committed.
