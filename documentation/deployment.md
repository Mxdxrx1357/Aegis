# Project Aegis — Deployment Guide

This guide deploys the full Aegis stack with Docker Compose: PostgreSQL,
Redis, Django (Gunicorn), Celery worker, Celery Beat, the real-time paper
stream worker and the Next.js dashboard. Put HTTPS in front of the frontend.

## 1. Requirements

- A Linux host with Docker Engine and the Docker Compose plugin.
- A public domain name, for example `trade.example.com`.
- An SMTP mailbox for password reset emails.
- A reverse proxy or load balancer for HTTPS (Caddy, Nginx or a cloud
  service).
- About 1 GB of free disk for images and the sandbox image.

On the host, check the Docker socket group id. You need it for the runner
service:

```bash
stat -c '%g' /var/run/docker.sock
```

## 2. Prepare the environment

From the repository root:

```bash
cp .env.production.example .env
```

Edit `.env` and set at least:

- `DJANGO_SECRET_KEY`: a long random string.
- `DJANGO_DEBUG=false`.
- `DJANGO_ALLOWED_HOSTS=trade.example.com,localhost,backend`. Keep
  `localhost` for the internal health check and `backend` for the frontend
  proxy.
- `DJANGO_CSRF_TRUSTED_ORIGINS=https://trade.example.com`.
- `POSTGRES_PASSWORD`: a strong database password.
- `FRONTEND_URL=https://trade.example.com`.
- `DEFAULT_FROM_EMAIL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`,
  `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` for your SMTP server.
- `EMAIL_TIMEOUT` (default `10`), `EMAIL_OUTBOX_MAX_ATTEMPTS` (default `5`),
  `EMAIL_OUTBOX_RETRY_BASE_SECONDS` (default `60`) and
  `EMAIL_OUTBOX_RETRY_MAX_SECONDS` (default `3600`) for transactional email
  delivery and retries.
- `SANDBOX_RUNNER_TOKEN`: a long random value shared by workers and the
  runner service. The runner service refuses to start without it.
- `DOCKER_GID`: the group id from step 1 (Linux hosts). On Docker Desktop
  for Windows or macOS, use `0` when the mounted socket is owned by root.
- `SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE`,
  `SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE` and
  `SANDBOX_RUNNER_MAX_CONCURRENT_RUNS` if you want different sandbox quotas.
- `REALTIME_STREAM_DISCOVERY_SECONDS`, `REALTIME_STREAM_REFRESH_SECONDS`,
  `REALTIME_STREAM_RECONNECT_SECONDS` and `REALTIME_STREAM_HEARTBEAT_SECONDS`
  if you want different stream timings. Defaults are 2, 60, 5 and 30 seconds.
  The worker reconnects as soon as the active stream list changes and records
  its `realtime_stream` service heartbeat every 30 seconds, even when no
  links are active or the provider is unreachable.
- `AEGIS_FRONTEND_PORT` if the dashboard must listen on a different host port.
  The default is 3000.
- Account security: `REQUIRE_EMAIL_VERIFICATION` (default `false`),
  `EMAIL_VERIFICATION_TTL_HOURS` (default `24`), `TWO_FACTOR_ISSUER`
  (default `Aegis`) and `TWO_FACTOR_CHALLENGE_TTL_SECONDS` (default `300`).
- Market data fallback, repair and cross-check: `MARKET_DATA_CRYPTO_PROVIDER`
  (default `binance`), `MARKET_DATA_EQUITIES_PROVIDER` (default `yahoo`;
  `stooq` is registered as a failover),
  `MARKET_DATA_FALLBACK_ENABLED`, `MARKET_DATA_REPAIR_ENABLED`,
  `MARKET_DATA_CROSS_CHECK_ENABLED`, `MARKET_DATA_PROVIDER_CHECK_ENABLED`,
  `MARKET_DATA_CROSS_CHECK_TOLERANCE` (default `0.02`),
  `KRAKEN_API_BASE_URL` (default `https://api.kraken.com`) and
  `BINANCE_API_BASE_URL` (default `https://api.binance.com`).
- Service health, drift and reports: `SERVICE_HEARTBEAT_STALE_SECONDS`,
  `SERVICE_QUEUE_BACKLOG_MINUTES`, `HOSTNAME_FOR_HEARTBEATS`,
  `PAPER_DRIFT_MAX_RETURN_GAP`, `PAPER_DRIFT_MAX_DRAWDOWN_GAP`,
  `PAPER_DRIFT_MIN_TRADES`, `PAPER_DRIFT_AUTO_PAUSE_ENABLED` and
  `REPORTING_MAX_ROWS`.

Binance answers HTTP 451 from regions it does not serve, including some
cloud and CI regions. Public market data is still available from Binance's
market-data-only hosts: set `BINANCE_API_BASE_URL=https://data-api.binance.vision`
and `BINANCE_KLINE_STREAM_URL=wss://data-stream.binance.vision`. Candle syncs
fall back to Kraken when Binance fails. The real-time stream worker keeps
retrying, logs a hint and records the HTTP 451 block in its
`realtime_stream` service heartbeat so it is visible on the health panel.

All of these keys are listed with defaults in `.env.production.example`.

`POSTGRES_HOST`, `POSTGRES_PORT`, `CELERY_BROKER_URL` and `AEGIS_API_URL` are
set by `docker-compose.prod.yml` to internal service names. Never commit
`.env`.

## 3. Build the images

Build the strategy sandbox image on the host Docker daemon first. The runner
service starts sandbox containers on that daemon:

```bash
docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox
docker compose -f docker-compose.prod.yml build
```

`docker-compose.prod.yml` builds three images:

- `aegis-backend`: Django API, Celery worker, Beat and stream worker.
- `aegis-runner`: dedicated sandbox runner with the Docker CLI.
- `aegis-frontend`: Next.js dashboard with the internal API URL baked in.

## 4. Start the stack

```bash
docker compose -f docker-compose.prod.yml up -d
```

The stack starts these services:

| Service | Job |
| --- | --- |
| `postgres` | PostgreSQL 16 with a persistent volume |
| `redis` | Redis 7 broker with a persistent volume |
| `migrate` | Runs `python manage.py migrate --noinput` once, then exits |
| `backend` | Gunicorn on port 8000 (internal only) |
| `runner` | Dedicated sandbox runner, the only service with the Docker socket |
| `worker` | Celery worker for the `default` queue (paper trading loop, order sync, alert delivery, safety scans); calls the runner API |
| `worker-backtests` | Celery worker for the `backtests` queue |
| `worker-maintenance` | Celery worker for the `maintenance` queue (market data sync, drift, retention, reports, housekeeping), concurrency 2 |
| `beat` | Celery Beat schedules |
| `realtime` | Binance kline stream for automatic paper trading |
| `frontend` | Next.js on `127.0.0.1:3000` |

The backend health check calls `/healthz/` with `X-Forwarded-Proto: https`
and `Host: localhost` because production enables HTTPS redirects and restricts
allowed hosts. Check it from the host:

```bash
curl -fsS -H 'X-Forwarded-Proto: https' -H 'Host: localhost' http://127.0.0.1:8000/healthz/
```

Or through your HTTPS reverse proxy after step 5.

### Production preflight

After you build the images and before you start the stack, check the
production settings inside the backend image:

```bash
docker compose -f docker-compose.prod.yml run --rm --no-deps backend \
  python manage.py production_preflight
```

The command prints `ERROR:` lines and exits non-zero for unsafe settings: debug
mode, the example secret, wildcard hosts, non-HTTPS origins, SQLite, an
in-memory broker, a console or file email backend, a localhost sender address,
an HTTP frontend URL, a missing runner token or unchanged example passwords.
It prints `WARN:` lines for localhost broker or mail hosts and a missing
`sandbox runner URL`. Fix errors before you expose the site.

## 5. HTTPS reverse proxy

Point your domain at the host and proxy HTTPS traffic to the frontend on
`127.0.0.1:3000`. Example Caddyfile:

```caddyfile
trade.example.com {
    reverse_proxy 127.0.0.1:3000
}
```

Caddy obtains and renews TLS certificates automatically. Nginx or a cloud load
balancer work the same way.

The Django session cookie is `Secure` when `DJANGO_DEBUG=false`. Use HTTPS for
every public URL. If the proxy terminates TLS, forward the original scheme so
Django sees HTTPS. The frontend server sends API requests to Django on the
internal network, so it does not need a second public backend host.

### Shared rate limits and request bounds at the proxy

The application throttles (login per IP and per email, signup, password reset,
candle reads and backtest submissions) are per-process counters: each Gunicorn
worker or web replica counts on its own, so several workers multiply the
effective limit. For internet-facing multi-worker deployments, enforce shared
per-IP limits at the reverse proxy or load balancer as well. Nginx has these
built in; a starting point:

```nginx
# http block
limit_req_zone $binary_remote_addr zone=aegis_auth:10m rate=10r/m;
limit_req_zone $binary_remote_addr zone=aegis_api:10m rate=600r/m;
limit_conn_zone $binary_remote_addr zone=aegis_conn:10m;

server {
    listen 443 ssl;
    server_name trade.example.com;
    # ... TLS settings ...
    client_max_body_size 1m;
    limit_conn aegis_conn 20;
    proxy_read_timeout 60s;
    proxy_send_timeout 60s;

    location ~ ^/(api/v1/auth/(login|signup|password)|admin/login) {
        limit_req zone=aegis_auth burst=10 nodelay;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_pass http://127.0.0.1:3000;
    }

    location / {
        limit_req zone=aegis_api burst=120 nodelay;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_pass http://127.0.0.1:3000;
    }
}
```

Standard Caddy has no built-in rate limiter: plug in the `rate_limit` module
(`caddy-ratelimit`) or keep Nginx or a cloud load balancer in front. Caddy's
built-in body-size cap is:

```caddyfile
trade.example.com {
    request_body {
        max_size 1MB
    }
    reverse_proxy 127.0.0.1:3000
}
```

Cloud load balancers and CDNs usually offer per-IP rate rules, body-size
limits and connection limits; configure at least the auth endpoints
(`/api/v1/auth/login/`, `/api/v1/auth/signup/`, password reset) and the
`/api/` paths. 1 MB is well above the JSON API bodies the app accepts (it has
no file-upload endpoints); lower it if your deployment needs less. Keep the
frontend port private and let only the proxy set `X-Forwarded-For` so clients
cannot bypass or spoof the limits. Record the limits you chose with the
deployment configuration.

## 6. Sandbox and strategy execution

Only the `runner` service mounts `/var/run/docker.sock`. It exposes a narrow
HTTP API on the internal network: `GET /healthz` and `POST /v1/runs`. Requests
need the `SANDBOX_RUNNER_TOKEN` bearer token. Workers and the web app call this
service through `SANDBOX_RUNNER_URL`. Do not mount the Docker socket into the
`worker`, `backend` or `frontend` containers.

- Backtests, automatic paper strategy links and the synchronous "Run version"
  endpoint all use the runner service.
- The runner validates each request, enforces quotas and writes audit events
  (`sandbox_run.started`, `sandbox_run.completed`, `sandbox_run.failed` and
  `sandbox_run.denied`) to the workspace audit log. Each run record stores the
  strategy version and trigger when the caller sends them; members can read
  them at `GET .../strategies/{id}/versions/{id}/runs/`, and `/metrics/`
  exposes `aegis_sandbox_runs_running` and `aegis_sandbox_runs_24h`.
- Live runs (`paper`, `broker`, `schedule`) read and save a version's small
  JSON state (at most 4096 bytes); manual runs and backtests stay isolated.
  Members can read it and writers can reset it at
  `GET/DELETE .../strategies/{id}/versions/{id}/state/`; a reset is audited
  as `strategy_state.reset`.
- Quotas cover active runs per workspace, accepted runs per workspace per
  minute and active runs across all workspaces. A denied run returns HTTP 429
  and does not start a container.
- If the runner service is down or rejects a request, link failures create
  `link_failure` alerts on the Operations page.

The sandbox image is read from the host daemon. Rebuild it on the host after
changing files in `infrastructure/docker/sandbox/`. State support (ADR 0051)
needs a rebuilt image; an old image ignores the `state` input and never
returns state, so strategies keep running with empty state.

### Reproduce the production Compose check locally

The scheduled Production verification workflow runs
`python manage.py verify_compose_paper_link` inside the production stack. To
run the same worker-to-sandbox check on a workstation without touching a
running development stack, run it from a separate checkout (a temporary git
worktree has its own `.env` and build context), and add the
`docker-compose.verify.yml` overlay. The overlay gives the project its own
name (`aegis-verify`), image tags (`aegis-verify-backend`,
`aegis-verify-runner`, `aegis-verify-frontend`) and dashboard host port
(`AEGIS_VERIFY_FRONTEND_PORT`, default `3199`), so the development
containers, volumes and `:latest` images are left alone.

```bash
git worktree add --detach ../aegis-verify HEAD
cd ../aegis-verify
cp .env.production.example .env
```

In that `.env` set `SANDBOX_RUNNER_TOKEN` to any long random value and set
`DOCKER_GID` to the group id of the host Docker socket (Linux:
`stat -c '%g' /var/run/docker.sock`; Docker Desktop for Windows or macOS:
`0` when the mounted socket is owned by root). Leave
`AEGIS_ALLOW_LIVE_TRADING=false`.

```bash
# The runner starts sandbox containers from this fixed tag on the host daemon.
docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox

# If the dev stack uses that tag and must keep its current image:
#   docker tag aegis-strategy-sandbox:latest aegis-strategy-sandbox:pre-verify

compose="docker compose -f docker-compose.prod.yml -f docker-compose.verify.yml -p aegis-verify"
$compose build
$compose up -d --wait --wait-timeout 240
$compose exec -T backend python manage.py verify_compose_paper_link --timeout 120
```

The command creates a temporary workspace, account and link, ingests one new
candle through the normal `ingest_candles` path, waits for the worker to call
the runner and the sandbox to fill a paper order, and then removes the
workspace. Always remove the isolated stack and worktree afterwards:

```bash
$compose logs --tail=200          # on failure
$compose down -v --remove-orphans
cd - && git worktree remove --force ../aegis-verify
```

To restore a saved sandbox image:
`docker tag aegis-strategy-sandbox:pre-verify aegis-strategy-sandbox:latest &&
docker image rm aegis-strategy-sandbox:pre-verify`.

### Troubleshooting: runner cannot reach the Docker socket

Symptom: `verify_compose_paper_link` times out waiting for the paper order,
and `docker compose -f docker-compose.prod.yml logs runner` shows
`permission denied` errors for `/var/run/docker.sock`. Backtests and
automatic paper links fail the same way because the runner cannot start
sandbox containers.

The runner container runs as a non-root user and receives exactly one
supplementary group from Compose: `group_add: ["${DOCKER_GID:-999}"]`. On
Linux the socket is owned by `root:docker` with mode `0660`, so the process
needs a supplementary group equal to the socket's group id. `DOCKER_GID=0`
only works on Docker Desktop, where the mounted socket is owned by root.

```bash
stat -c '%g' /var/run/docker.sock                 # Linux: group id of the socket
grep '^DOCKER_GID=' .env                          # value Compose passes to group_add
docker compose -f docker-compose.prod.yml exec runner sh -c 'id; ls -ln /var/run/docker.sock'
docker compose -f docker-compose.prod.yml exec runner docker ps
```

If the socket's group id is not listed in `id` output of the runner, set
`DOCKER_GID` in `.env` to the value from `stat -c '%g' /var/run/docker.sock`
and recreate the runner so Compose applies the new group:

```bash
docker compose -f docker-compose.prod.yml up -d --force-recreate runner
```

Then re-run `python manage.py verify_compose_paper_link --timeout 120` from
the backend service. The Production verification workflow derives `DOCKER_GID`
from the socket on the runner (`stat -c '%g' /var/run/docker.sock`), so CI
uses the same rule.

## 7. Background jobs and real-time trading

Celery Beat schedules:

- Binance candle sync (`1h`, `1d`) every 15 minutes as a backfill and gap
  healer.
- Pending paper limit order processing every minute.
- Automatic strategy link catch-up every minute.
- Sandbox run recovery every minute: stale `running` run records are failed
  and expired concurrency slots are deleted.
- Safety pause evaluation every minute for daily loss and bad market data.
- Paper reconciliation guard every five minutes: active paper accounts are
  reconciled against their orders, fills, cash ledger and event journal; a
  mismatch auto-pauses the account and a clean reconciliation resumes it.
- Due alert delivery retries and quiet-hour deferred deliveries every minute.
- Queued transactional email retries every minute.
- Broker open order sync every minute.
- Daily equity snapshots.
- Paper drift evaluation every 15 minutes.
- Market data quality repair every 30 minutes, cross-check hourly and a
  provider drift self-check every six hours.
- Celery heartbeat recording and service health checks every minute.
- Unacknowledged alert escalation every minute.
- Scheduled CSV report delivery every 15 minutes.

The `realtime` service runs `python manage.py run_realtime_paper_stream`. It
subscribes to Binance kline streams for active paper links, stores closed
candles and queues the paper task immediately. It checks the active stream
list every 2 seconds by default and reconnects at once when the list changes.
The Celery worker then sends the strategy to the runner service, which starts
the sandbox container and returns the signals. The worker places the paper
order.

Run one Beat process only. You can run more than one Celery worker per
queue. Tasks are routed by `CELERY_TASK_ROUTES`: backtests go to
`backtests`, periodic housekeeping and market data sync go to `maintenance`,
and everything else stays on `default` so a long sync or backtest cannot
delay order processing. If you run a single worker outside Compose, pass
`-Q default,backtests,maintenance` so it consumes every queue. If the
`realtime` service stops, Beat catch-up and the scheduled sync still recover
stored candles.

### Graceful shutdown

`docker compose -f docker-compose.prod.yml stop` (or `down` without
`--volumes`) sends SIGTERM and waits for each service's
`stop_grace_period` before SIGKILL:

- `realtime` cancels the stream supervisor, closes the websocket and exits 0.
- `runner` stops accepting connections and waits for accepted sandbox runs
  to finish and return their responses (45s grace; default sandbox timeout is
  30s).
- The three Celery workers perform Celery's warm shutdown: they finish the
  task currently running and exit (60s grace). Each worker process prefetches
  only one task (`CELERY_WORKER_PREFETCH_MULTIPLIER=1`), so queued work stays
  available to other workers during a rolling restart.

A task that runs longer than the grace period is still killed by Docker. The
scheduled job ledger marks a killed periodic run `abandoned` and retries it on
the next tick, and the paper link catch-up task retries a bar whose worker
stopped before it finished. If a Beat-scheduled job then records no activity
for three of its scheduled intervals, the maintenance sweep raises a
`service_health` alert in each active workspace (source type
`scheduled_job_overdue`) and resolves it once the job runs again (ADR 0080). Duplicate candle deliveries and replays never
place a second order because ingestion is idempotent and orders are unique
per strategy link and candle.

## 8. Logging and monitoring

The `GET /metrics/` endpoint serves Prometheus text metrics. Request counters
and request-time sums use Redis at `EVENTS_REDIS_URL` when that value is a
`redis://` URL. All workers share the same counters, so a scrape does not depend
on which worker answers and a worker restart does not reset them. When
`EVENTS_REDIS_URL` is empty, is not a Redis URL, or Redis is down, the counters
stay in process memory: each worker keeps its own values and a restart resets
them. The `aegis_metrics_shared_counters` gauge shows `1` for shared Redis
counters and `0` for process memory. Use Redis in production if you want stable
counters across workers.

The same endpoint exposes market-data and worker health gauges read from the
database at scrape time (see ADR 0067):

- `aegis_market_feed_lag_seconds{exchange,timeframe}`: seconds since the
  latest stored bar closed (bar start plus timeframe length) for active
  instruments. A growing value means the feed for that exchange and timeframe
  has stopped updating.
- `aegis_market_quality_incidents_open{reason}`: open market-data quality
  incidents by reason. Every reason is present, including zero counts.
- `aegis_service_heartbeat_age_seconds{service}`: age of the Celery/Beat and
  real-time stream heartbeats; `NaN` when a service has never reported.
- `aegis_realtime_stream_streams`, `aegis_realtime_stream_connection_attempts`
  and `aegis_realtime_stream_events{kind="late|duplicate|delayed"}`: the
  stream worker's own counters from its latest heartbeat. The event counters
  reset when the stream worker restarts.
- `aegis_paper_orders{status}`: current paper orders by lifecycle status.
  Every status is present, including zero counts.
- `aegis_paper_risk_decisions_24h{stage,outcome}`: paper risk-limit
  decisions in the last 24 hours for `placement` and `fill` stages, each
  `allowed` or `blocked`.
- `aegis_paper_order_fills_24h` and
  `aegis_paper_order_fill_latency_seconds_avg`: orders filled in the last 24
  hours and the mean seconds from order creation to fill (0 when none). The
  mean includes any configured account fill delay and the wait of resting
  limit orders.
- `aegis_paper_execution_anomalies_24h`: paper execution anomalies recorded
  in the last 24 hours.
- `aegis_process_cpu_seconds_total`, `aegis_process_threads` and (where the
  platform exposes one) `aegis_process_resident_memory_bytes`: resources of
  the web process that answered the scrape. Each web worker reports its own
  values; use `sum()` or `max()` across instances in alert rules.

Set Prometheus alert rules on these series rather than on dashboard panels
only. Reasonable starting points are a feed lag above a few bar lengths for
liquid timeframes, any increase in `aegis_market_quality_incidents_open`,
a heartbeat age above `SERVICE_HEARTBEAT_STALE_SECONDS`, a growing count of
pending paper orders with a falling fill rate, and any paper execution
anomaly.

All services log plain text to standard output. Use `docker compose -f
docker-compose.prod.yml logs -f --tail=100` or your host log collector. Set
`AEGIS_LOG_FORMAT=json` to emit one JSON object per line instead, with
`timestamp` (UTC ISO 8601), `level`, `logger`, `message` and `request_id`,
plus `exception` when a record carries a traceback and `stack_info` when
requested. `plain` is the default and unknown values fall back to it. Do not
log request bodies, passwords or secret settings.

Watch the `/healthz/` endpoint from your monitor. Watch the Operations page
(`/operations`) for open alerts and recent audit events. Open alerts cover
strategy link failures, risk limit blocks, rejected limit orders, data quality
incidents, safety pauses, service health and backtest drift.

### Service health and alert workflow

The Operations page shows the **Service health** card with the Celery worker
and real-time stream heartbeats plus queue backlog. Beat records the Celery
heartbeat every minute; the real-time stream records its own heartbeat. A
stale heartbeat or old queue work opens a `service_health` alert per workspace.
Use `SERVICE_HEARTBEAT_STALE_SECONDS` and `SERVICE_QUEUE_BACKLOG_MINUTES` to
change the limits.

Open alerts support acknowledge, snooze and assignment from the **Alert
actions** panel or these endpoints under
`/api/v1/workspaces/{workspace_id}/alerts/{alert_id}/`: `acknowledge/`,
`snooze/` and `assign/`. Each alert can name one owner. Unacknowledged alerts
escalate after the workspace `escalation_minutes` setting (default 15) and post
an `escalated` delivery. Set `webhook_format` to `auto`, `generic`, `slack` or
`discord` on the notification settings. Slack webhooks receive `text`;
Discord webhooks receive `content`.

### API tokens

Create workspace API tokens on `/operations` or with
`POST /api/v1/workspaces/{workspace_id}/api-tokens/`. The raw token appears
once. Send it as `Authorization: Bearer <token>`. Tokens can read one
workspace. New tokens default to the `read` scope; pass `scopes` with
`["read", "write"]` to allow changes. Unsafe methods need `write` and return
403 without it, and paths outside the token workspace return 404. Revoke a
token with `POST .../api-tokens/{token_id}/revoke/`.

A scheduled task emails active workspace owners once when a token is within
`AEGIS_API_TOKEN_EXPIRY_REMINDER_DAYS` days of expiry (default 7, set 0 to
disable). Changing a token expiry clears the reminder flag so the next task
run sends a new reminder when the new expiry is near.

### Broker connections

Use `/brokers` or `POST /api/v1/workspaces/{workspace_id}/brokers/` to add a
`simulated`, `alpaca`, `binance`, `interactive_brokers` or `mt5_bridge`
connection. Simulated accounts fill market orders at the latest stored candle.
Alpaca paper mode uses `https://paper-api.alpaca.markets`; live mode uses
`https://api.alpaca.markets`. Interactive Brokers needs the Client Portal
gateway base URL, account id and optional token. The MT5 bridge needs a base
URL and must expose `GET /account`, `GET /positions`, `POST /orders` and
`DELETE /orders/{id}`. Credentials are encrypted with
`AEGIS_BROKER_ENCRYPTION_KEY` (or the first key in `AEGIS_BROKER_ENCRYPTION_KEYS`)
and are never returned. Rotate keys by putting the new key first in
`AEGIS_BROKER_ENCRYPTION_KEYS` and running
`python manage.py rotate_broker_credentials`. Withdrawal or transfer
permissions on credentials are rejected.

Operators can pause live trading for a workspace at
`GET/POST /api/v1/workspaces/{workspace_id}/brokers/kill-switch/` or on
`/brokers`. `POST {"action": "pause", "reason": "..."}` blocks new live
broker orders and cancels all open broker orders in the workspace. The
response lists `canceled_order_ids` and `failed_cancellations`; retry pause or
cancel failed orders directly. `POST {"action": "resume"}` clears the pause.
Paper connections keep working while live trading is paused.

Live mode is refused unless `AEGIS_ALLOW_LIVE_TRADING=true`. A live connection
starts as pending and needs approval by a second workspace owner or admin
through `POST .../live-approval/approve/` with `accept_risk=true`. Orders go
through `POST .../brokers/{connection_id}/orders/` and pass symbol mapping,
minimums, lot and tick size, buying power and trading-hour checks first. Send
an optional `client_order_id` to make retries safe. A repeated key on the same
connection returns the original order with status 200 and `replayed: true`.
Automatic broker strategy links send a deterministic key per link, candle and
side.
Positions and orders stream to the page over
`GET .../brokers/{connection_id}/stream/` (server-sent events). Open orders
refresh from the provider with **Sync open orders** on `/brokers` or
`POST .../brokers/{connection_id}/orders/sync/`. Fills, cancellations and
status changes are stored, and each change writes a `broker.order_synced`
audit event. A scheduled task syncs open orders every 60 seconds.

Automatic broker strategy links run on new candles through the strategy
sandbox and send target-position changes as market orders. Paper strategy
links on `/paper` can also choose the `broker` route and a broker connection.
New links start from the latest stored candle. A Celery Beat task catches up
missed candles every 60 seconds, monitors connection health every 5 minutes
and runs reconciliation every 15 minutes. Reconciliation mismatches and
connection failures open incidents and workspace alerts. See
`documentation/compliance/broker-trading-review.md` before live trading.

Before turning on `AEGIS_ALLOW_LIVE_TRADING`, run the read-only readiness
preflight. It mutates nothing, contacts no broker and prints no credentials:

```bash
python manage.py live_trading_preflight
python manage.py live_trading_preflight --json
python manage.py live_trading_preflight --strict   # non-zero unless ready
```

It checks the live flag, `AEGIS_BROKER_LIVE_DRY_RUN=false`, an explicit
broker encryption key, both two-person approval settings, and the promotion
checklist for every live broker connection (credentials present and
decryptable, approval, connected and active, kill switch off, no open
incidents, workspace daily-loss limit and a clean reconciliation). A server
with the default paper-only settings reports `live_trading_enabled=false`
and is not ready.

### Data quality incidents and second provider

`GET /api/v1/instruments/quality/incidents/` lists market quality incidents.
The Operations page shows open incidents in **Market data incidents**, with
**Close**, **Mute 1h** and **Mute 24h** actions. `POST .../incidents/{id}/resolve/`
closes an incident with an optional note. `POST .../incidents/{id}/mute/`
accepts `minutes` from 1 to 10080, hides the incident while the problem
persists, and reopens it when the mute expires. The
scheduled repair task fixes gaps and bad bars. The cross-check task compares
Binance and Kraken closes and opens an incident when the difference exceeds
`MARKET_DATA_CROSS_CHECK_TOLERANCE`. Set `MARKET_DATA_REPAIR_ENABLED` or
`MARKET_DATA_CROSS_CHECK_ENABLED` to `false` to turn those tasks off, and
`MARKET_DATA_FALLBACK_ENABLED=false` to stop automatic failover. The
provider drift self-check probes every registered provider every six hours;
a failed probe raises a service health alert per active workspace (source
type `market_data_provider`) until the provider passes again. Set
`MARKET_DATA_PROVIDER_CHECK_ENABLED=false` to turn it off.

To check the real provider endpoints after a deployment or network change,
run the opt-in live smoke test (it makes outbound requests and writes
nothing):

```bash
AEGIS_TEST_LIVE_PROVIDERS=1 python manage.py test tests.test_live_provider_smoke
```

`AEGIS_TEST_LIVE_PROVIDERS` accepts `1` or a comma-separated provider list;
`AEGIS_TEST_LIVE_PROVIDER_TIMEOUT` sets the request timeout in seconds
(default 10). A provider that returns a browser-verification page or changes
its payload fails the smoke test with the probe's problems, and the scheduled
drift check raises the same details as a workspace alert. If Stooq serves
HTML instead of CSV, the default `yahoo` provider is used first and Stooq
stays available as an explicit or failover selection. A Stooq mirror can be
used by constructing `StooqDailyAdapter(base_url=...)` in code.

### Scheduled CSV reports

The **Scheduled reports** panel creates daily or weekly CSV reports with
sections for performance, trades and alerts. Reports email CSV attachments to
their recipients. Use `POST .../reports/{report_id}/run/` to send one now, or
download `GET .../reports/export/{section}/` with `section` set to
`performance`, `trades` or `alerts`. `REPORTING_MAX_ROWS` limits each export.

### Sweep, walk-forward and portfolio backtests

The `/backtests` page can queue parameter sweeps, walk-forward studies and
multi-leg portfolio backtests. The API paths are `POST .../backtests/sweeps/`
(with `kind=walkforward`, `train_bars` and `test_bars` for walk-forward) and
`POST .../backtests/portfolio/`. Batches and portfolios run on the Celery
worker and need the sandbox runner service.

### Paper account controls

The `/paper` page has **Account controls** for each account: execution
settings (`spread_bps`, `fill_delay_seconds`, `volume_limit_pct`), cash
adjustments with a reason, clone, archive or restore, reset to starting cash,
bulk pause or resume, and an incident timeline. The **Backtest drift** card
shows the last drift check per strategy link. Drift alerts use kind
`backtest_drift`; set `PAPER_DRIFT_AUTO_PAUSE_ENABLED=true` to auto-pause on
drift. Set `PAPER_DRIFT_MAX_RETURN_GAP`, `PAPER_DRIFT_MAX_DRAWDOWN_GAP` and
`PAPER_DRIFT_MIN_TRADES` to tune the checks.

Safety pauses auto-resume when their cause clears: daily-loss pauses on
accounts after the next UTC day or when the limit is raised or removed,
data-quality pauses on links when recent candles are healthy again, and
repeated-failure pauses on links after
`PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES` (default `60`; `0` disables automatic
resume). Accounts auto-paused by the scheduled reconciliation guard
(`Paused by reconciliation mismatch: ...`) resume on the next guard run after
the stored tables and journal reconcile cleanly again; a daily-loss or
drawdown breach is re-checked at that moment and keeps the account paused.
Backtest drift pauses and manual kill switches stay manual.

### Portfolio rebalance simulation

`POST /api/v1/workspaces/{workspace_id}/paper/portfolio/simulate/` accepts
`targets` with `instrument_id`, `target_weight` (0 to 1, total at most 1) and
an optional `account_id`. It uses the existing workspace exposure and limit
helpers to return target trades, current and simulated exposures, and limit
breaches. It never places orders. The **Rebalance simulation** panel on
`/paper` calls this endpoint.

### Backtest result cache

Repeated backtest requests with the same workspace, strategy version,
instrument, timeframe, range, initial capital, fee rate, slippage,
participation rate, market impact, parameters and candle data reuse the latest
completed run. The cache key hashes the candle rows in the range, so corrected,
deleted or backfilled bars start a fresh run. The response returns status 200
with `cached: true`, and the strategy runner is not called again. Failed or
pending runs are not reused, and batch runs include the batch ID in the cache
key.

### Single sign-on

The **Single sign-on** panel on `/operations` configures Google, Microsoft,
generic OpenID Connect or Okta. Microsoft uses
`https://login.microsoftonline.com/{tenant_id}/v2.0` discovery and a tenant ID
(default `common`). Generic OIDC needs an HTTPS issuer URL. The client secret
is write-only, encrypted at rest with `AEGIS_SECRET_ENCRYPTION_KEYS` (falling
back to the broker keys or `DJANGO_SECRET_KEY`), and never returned by the API.
Login endpoints accept an ID
token (`POST /api/v1/auth/sso/microsoft/` or `/auth/sso/oidc/`) or an
authorization code. For redirect sign-in, the frontend calls
`GET /api/v1/auth/sso/authorize/`, the provider redirects to `/sso/callback`,
and the page posts the code and signed state to `/api/v1/auth/sso/callback/`.
The provider must allow the redirect URI `<frontend origin>/sso/callback`.
Users can enter their email on the sign-in page and select **Find single
sign-on for my email**. The page calls
`GET /api/v1/auth/sso/discover/?email=user@example.com` and shows the matching
active workspace providers. The public endpoint accepts `email` or `domain`
and never returns client secrets.

### Account security

Signed-in users can open **Account security** on `/operations` to change their
password, start 2FA setup, read the secret and authenticator URI, confirm a
6-digit code, save the recovery codes and disable 2FA with their password.
Password change uses `POST /api/v1/auth/password/change/` with
`current_password` and `new_password`; it keeps the current session signed in.
Login returns a challenge when 2FA is enabled; the user then enters a code or
a recovery code. Set `REQUIRE_EMAIL_VERIFICATION=true` to require email
verification before login. Verification links use `FRONTEND_URL` and expire
after `EMAIL_VERIFICATION_TTL_HOURS` hours.

### Members and invitations

Workspace owners and admins manage members on `/operations` or with the
`/api/v1/workspaces/{workspace_id}/members/` and `/invitations/` endpoints.
An invitation email contains an `/accept-invite?token=...` link that expires
after `WORKSPACE_INVITATION_TTL_DAYS` days (default 7). Invitation tokens are
stored as SHA-256 hashes. The invited user signs in or signs up with the
invited email address, then accepts the invitation. The browser keeps the
invitation token in session storage through sign-in or sign-up and returns to
the accept page. Owners and admins can change roles, remove members, resend a
pending invitation as a new token, and revoke pending invitations. The last
owner cannot be removed or demoted. A second member with an owner or admin
role can approve live broker mode.

Alert delivery is configured per workspace on `/operations` or the
`/api/v1/workspaces/{workspace_id}/notifications/` endpoint. Email goes to
workspace owners and admins when email delivery is enabled. A workspace can
also set one webhook URL; each event posts JSON with the event type (`opened`
or `resolved`) and alert fields. Delivery records deduplicate repeated open
updates and send one resolve notice per alert. Failed deliveries retry with
exponential backoff controlled by `ALERT_RETRY_BASE_SECONDS`,
`ALERT_RETRY_MAX_SECONDS` and `ALERT_DELIVERY_MAX_ATTEMPTS`. Quiet hours use
UTC and defer info and warning alerts; critical safety pauses still send.
`email_min_severity` and `webhook_min_severity` route each channel. The
Operations page has a test-send action and a failed-delivery view. Use
`ALERT_WEBHOOK_TIMEOUT_SECONDS` to change the outbound timeout.

Paper fills are blocked when recent candles fail data quality checks. Watch
the per-market status on `/operations`. Set `PAPER_DATA_QUALITY_BLOCK_ENABLED`
to `false` only for a controlled migration, and use
`PAPER_QUALITY_RECENT_BARS` to change the recent window. Automatic safety
pauses stop accounts on daily loss breaches and stop links on stale data or
repeated runner failures. The reason appears on `/paper` and in a
`safety_pause` alert.

A scheduled GitHub Actions workflow named **Production verification** runs the
live Binance stream test and this production Compose worker-to-sandbox check
every day at 03:17 UTC, and on manual dispatch. It runs
`python manage.py verify_compose_paper_link` inside the backend service and
removes the Compose stack and volumes afterward.

## 9. Backups

Back up PostgreSQL on a schedule. Example dump from the Compose stack:

```bash
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U aegis aegis > aegis-backup.sql
```

Keep Redis only as a queue; do not rely on it for history. Stored market data,
orders, audit events and alerts live in PostgreSQL. Test a restore on a copy
before you need it. `python manage.py backup_database --output <path>` writes
the JSON dump to a temporary `.partial` file in the same directory and renames
it into place only after it is flushed, so a failed or interrupted write never
leaves a truncated backup under the final name and keeps a previous backup at
that path. `python manage.py verify_backup <path>` rejects missing, truncated,
non-list or too-small files with exit status 1.

After a restore, a crash or a data migration, verify the paper-trading data
with the read-only integrity check:

```bash
python manage.py verify_integrity
python manage.py verify_integrity --workspace <workspace-uuid> --json
```

It reconciles every paper account's stored cash, orders, fills and cash ledger
and exits with status 1 when any account has issues, so a restore drill or a
deployment script can gate on it. `--workspace` and `--account` limit the
check; it never repairs data automatically. `backup_database`, `verify_backup`
and `restore_drill` remain available for the JSON dump backup and restore
exercise. The same checks also run on schedule: `reconcile_paper_accounts`
reconciles every active account every five minutes and auto-pauses any
account that disagrees with its orders, fills, ledger or journal until it
reconciles cleanly again (ADR 0076).

Replay the append-only event journal (ADR 0075) to derive order and account
state from the recorded events alone and compare it with the paper tables:

```bash
python manage.py replay_journal --account <paper-account-uuid> --verify
python manage.py replay_journal --correlation <correlation-uuid> --json
```

The replay prints a SHA-256 digest of the canonical event lines and the derived
order and account state; `--verify` reports any difference against the
stored orders, fills, ledger and cash and exits with status 1. It never writes
to the database. Accounts and orders created before the journal existed are
reported as not journaled; that is expected for old development data.

Also check the audit log's tamper-evident hash chain after a restore or an
incident:

```bash
python manage.py verify_audit_chain
python manage.py verify_audit_chain --workspace <workspace-uuid> --json
```

Every audit entry is linked to the previous one with SHA-256 and the chain
head is kept in `AuditChainState`. The command reports modified entries
(`hash_mismatch`), broken links, sequence gaps, missing tail or prefix
entries and anchor mismatches, and exits with status 1 when any issue is found.
`prune_audit_logs` / `AUDIT_LOG_RETENTION_DAYS` pruning removes the oldest
entries and records the pruned boundary, so normal retention stays clean.
The check is read-only.

Archive registered research experiments as self-contained, checksummed
bundles for off-database audit, and optionally prune old research rows:

```bash
python manage.py export_experiment <experiment-uuid> --output backups/experiment.json
python manage.py export_experiment <experiment-uuid> --format csv --output backups/runs.csv
python manage.py export_experiment <experiment-uuid> --verify --output backups/experiment.json
```

`export_experiment` writes a JSON bundle with the definition, fingerprint,
data hash, metrics snapshot, per-run snapshots and latest verification report
(or a runs CSV), audited as `experiment.exported`; `--verify` reruns the
pinned backtest(s) first and embeds the fresh report. The bundle body carries
a SHA-256 `checksum`, also sent as `X-Aegis-Bundle-Checksum` by the download
API. The scheduled retention pass runs `prune_old_experiments` and
`prune_old_backtest_runs`; both are off by default
(`EXPERIMENT_RETENTION_DAYS=0`, `BACKTEST_RUN_RETENTION_DAYS=0`). When set,
only terminal backtest runs older than the window are deleted, and runs pinned
by an experiment or in a pinned batch are protected while that experiment
exists. Deleting experiments never deletes runs; pinned runs become eligible
on a later pass. Each pruning run audits `experiment.pruned` and
`backtest.runs_pruned` per workspace.

## 10. Password reset and transactional email

Set the SMTP variables in `.env` before users need password reset or workspace
invitations. Reset links use `FRONTEND_URL` and are valid once. Changing the
password invalidates the link. Verification, password reset and invitation
emails are stored in the `QueuedEmail` outbox and sent at once. When SMTP
fails, the outbox keeps the message pending and retries it with exponential
backoff from a Celery Beat task, up to `EMAIL_OUTBOX_MAX_ATTEMPTS` attempts.
Inspect recent messages with Django admin or the `QueuedEmail` model if a
mail server fails for a long time. Local development without SMTP prints
emails to the backend console.

## 11. Load smoke check

Use a seeded test environment to check read latency after deployment:

```bash
python scripts/load_smoke.py --base-url https://trade.example.com \
  --email demo@aegis.test --password 'change-me' --requests 200 --concurrency 20
```

The script signs in once and sends read-only GET requests. It prints failures,
latency percentiles and requests per second, and exits with status 1 when any
request fails. Do not use a demo account with a known password on a public
site; create a test account instead. Raise `AUTH_LOGIN_EMAIL_RATE` only when
repeated runs need it.

For a longer endurance run against the same environment, use the soak script:

```bash
python scripts/soak.py --base-url https://trade.example.com \
  --duration 900 --interval 5
```

The soak script needs no account. It polls `/healthz/`, `/readyz/` and
`/metrics/`, counts failed checks and compares the first and last
`/metrics/` samples for memory, thread and CPU drift. It exits with status 1
on failed checks or when memory growth exceeds `--max-memory-growth-mb`
(default 32) or thread growth exceeds `--max-thread-growth` (default 4); pass
a negative value to disable either drift check. A reverse proxy that hides
`/metrics/` must allow the host that runs the soak, and the check covers the
web process that answers the scrape, not separate Celery workers. During a
rolling deploy the first and last samples can come from different processes,
so run it against a stable instance.

## 12. Optional seed data

For a demo or staging environment only:

```bash
docker compose -f docker-compose.prod.yml run --rm backend python manage.py seed_demo
```

Do not run the demo seed command on a public production site with known
passwords.

## 13. Secrets management

Secrets are read from the environment: the host environment or the Compose
`.env` file. Only the `*.example` templates are committed; the real `.env` is
ignored by git. Keep it readable only by the deploy user, and in production
prefer injecting values from the host's secret store or orchestrator rather
than leaving a file on disk. `python manage.py production_preflight` refuses
the example secret key and placeholder values, but it cannot tell whether a
secret has leaked. Restrict access to the server and to the file.

### What each key protects

| Variable | Protects | Effect of rotating |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Session cookies, password-reset and verification tokens, and any encrypted value without a dedicated key | Signs every user out and invalidates outstanding password-reset and verification links. API tokens, invitations and share links are stored as SHA-256 hashes, so they keep working. |
| `AEGIS_BROKER_ENCRYPTION_KEY` / `AEGIS_BROKER_ENCRYPTION_KEYS` | Broker API credentials encrypted at rest. The first key in `AEGIS_BROKER_ENCRYPTION_KEYS` encrypts new data; the remaining keys only decrypt older values. | Prepend the new key, restart, run `rotate_broker_credentials`, then drop the old key. |
| `AEGIS_SECRET_ENCRYPTION_KEYS` | Workspace secrets such as SSO client secrets. When empty, the broker keys and then `DJANGO_SECRET_KEY` are used. | Prepend the new key, restart, run `rotate_secrets`, then drop the old key. |
| Stripe keys and webhook secret, SMTP password, SSO client secrets, broker API keys | Third-party integrations | Rotate at the provider, update the environment or workspace settings, then revoke the old credential. |

Do not rotate `DJANGO_SECRET_KEY` while broker or workspace secrets still rely
on it as their fallback key. Set dedicated `AEGIS_BROKER_ENCRYPTION_KEYS` and
`AEGIS_SECRET_ENCRYPTION_KEYS` first, run both rotation commands, and only then
replace `DJANGO_SECRET_KEY`.

### Rotating an encryption key

1. Generate a new key and keep it secret, for example:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Put the new key first and keep the old keys after it in the comma-separated
   list, for example `AEGIS_BROKER_ENCRYPTION_KEYS=<new>,<old>` and
   `AEGIS_SECRET_ENCRYPTION_KEYS=<new>,<old>`.
3. Restart the web, worker and Beat services so every process reads the new
   environment. New writes use the new key; old values still decrypt with the
   old keys.
4. Re-encrypt stored data:

   ```bash
   docker compose -f docker-compose.prod.yml exec backend python manage.py rotate_broker_credentials
   docker compose -f docker-compose.prod.yml exec backend python manage.py rotate_secrets
   ```

   `rotate_broker_credentials` re-encrypts every broker connection and reports
   `Rotated N connection credential(s). M failed.` `rotate_secrets` re-encrypts
   workspace SSO client secrets and broker credentials and reports
   `Rotated N secret(s). M failed.`; each workspace rotation is recorded in the
   audit log as `workspace.secrets_rotated`. Both commands rewrite every value
   they can decrypt, so the rotated count is the number of stored values, not a
   count of values that still used an old key. A non-zero failed count means
   some values could not be decrypted (for example a corrupt or mismatched
   token); keep the old keys and inspect the reported connection names.
5. Check that the commands report zero failures. A second run still reports
   the stored values as rotated because the ciphertext is fresh each time.
6. Remove the old keys from the environment, restart the services again, and
   confirm sign-in and a broker connection check still work.

Never remove an old key until every value has been re-encrypted. Losing a key
makes the values encrypted with it unreadable, and the affected broker
connections and SSO logins fail until the credentials are re-entered.

### Ongoing checks

Celery Beat runs `evaluate_broker_credential_rotation_task` and
`evaluate_secret_rotation_task` daily. They raise workspace alerts for broker
connections older than 90 days and for broker credentials or SSO client
secrets that are older than 90 days or still encrypted with a non-active key.
Treat those alerts as the reminder to rotate the credential at the provider
and re-enter it, not only to re-encrypt it.

### Backups and key separation

Database backups contain encrypted broker and workspace secrets, but not the
encryption keys or `DJANGO_SECRET_KEY`. Store backups and key material in
separate places with separate access, so a leaked backup alone does not reveal
usable credentials. A restore needs the matching encryption keys (or the old
keys kept in the rotation list) to decrypt stored credentials. If a backup and
its `.env` leak together, rotate the broker keys, SSO client secrets and
`DJANGO_SECRET_KEY`, run both rotation commands, and treat the stored broker
credentials as compromised.

