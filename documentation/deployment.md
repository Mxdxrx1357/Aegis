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

On the host, check the Docker socket group id. You need it for the worker:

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
- `DOCKER_GID`: the group id from step 1 (Linux hosts). On Docker Desktop
  for Windows or macOS, use `0` when the mounted socket is owned by root.
- `REALTIME_STREAM_DISCOVERY_SECONDS`, `REALTIME_STREAM_REFRESH_SECONDS` and
  `REALTIME_STREAM_RECONNECT_SECONDS` if you want different stream timings.
  Defaults are 2, 60 and 5 seconds. The worker reconnects as soon as the
  active stream list changes.
- `AEGIS_FRONTEND_PORT` if the dashboard must listen on a different host port.
  The default is 3000.

`POSTGRES_HOST`, `POSTGRES_PORT`, `CELERY_BROKER_URL` and `AEGIS_API_URL` are
set by `docker-compose.prod.yml` to internal service names. Never commit
`.env`.

## 3. Build the images

Build the strategy sandbox image on the host Docker daemon first. The worker
starts sandbox containers on that daemon:

```bash
docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox
docker compose -f docker-compose.prod.yml build
```

`docker-compose.prod.yml` builds three images:

- `aegis-backend`: Django API and management commands.
- `aegis-worker`: Celery worker with the Docker CLI for the sandbox.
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
| `worker` | Celery worker with Docker socket for sandbox runs |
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

## 6. Sandbox and strategy execution

The `worker` service mounts `/var/run/docker.sock`. It needs the socket to run
untrusted strategy code in the sandbox image. Do not mount the Docker socket
into the public `backend` or `frontend` containers.

- Backtests and automatic paper strategy links run on the worker.
- The synchronous "Run version" endpoint (`POST .../run/`) runs in the web
  container, which has no Docker CLI. It needs a sandbox runner. Use backtests
  and paper links on the Compose stack, or keep that endpoint on a host with
  Docker access.
- If the worker cannot reach Docker, link failures create `link_failure`
  alerts on the Operations page.

The sandbox image is read from the host daemon. Rebuild it on the host after
changing files in `infrastructure/docker/sandbox/`.

## 7. Background jobs and real-time trading

Celery Beat schedules:

- Binance candle sync (`1h`, `1d`) every 15 minutes as a backfill and gap
  healer.
- Pending paper limit order processing every minute.
- Automatic strategy link catch-up every minute.
- Daily equity snapshots.

The `realtime` service runs `python manage.py run_realtime_paper_stream`. It
subscribes to Binance kline streams for active paper links, stores closed
candles and queues the paper task immediately. It checks the active stream
list every 2 seconds by default and reconnects at once when the list changes.
The Celery worker then runs the strategy in the sandbox and places the paper
order.

Run one Beat process only. You can run more than one Celery worker. If the
`realtime` service stops, Beat catch-up and the scheduled sync still recover
stored candles.

## 8. Logging and monitoring

All services log plain text to standard output. Use `docker compose -f
docker-compose.prod.yml logs -f --tail=100` or your host log collector. Do not
log request bodies, passwords or secret settings.

Watch the `/healthz/` endpoint from your monitor. Watch the Operations page
(`/operations`) for open alerts and recent audit events. Open alerts cover
strategy link failures, risk limit blocks and rejected limit orders.

## 9. Backups

Back up PostgreSQL on a schedule. Example dump from the Compose stack:

```bash
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U aegis aegis > aegis-backup.sql
```

Keep Redis only as a queue; do not rely on it for history. Stored market data,
orders, audit events and alerts live in PostgreSQL. Test a restore on a copy
before you need it.

## 10. Password reset email

Set the SMTP variables in `.env` before users need password reset. Reset
links use `FRONTEND_URL` and are valid once. Changing the password invalidates
the link. Local development without SMTP prints reset emails to the backend
console.

## 11. Optional seed data

For a demo or staging environment only:

```bash
docker compose -f docker-compose.prod.yml run --rm backend python manage.py seed_demo
```

Do not run the demo seed command on a public production site with known
passwords.
