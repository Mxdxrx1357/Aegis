# Project Aegis — Deployment Guide

This guide shows one simple way to deploy Aegis. It uses Docker images for the
web app, the Celery worker and Beat, PostgreSQL and Redis. You can also run
the processes with a process manager and a reverse proxy.

## 1. Prepare the environment

Copy `.env.example` to `.env` and set real values:

- `DJANGO_SECRET_KEY`: a long random string.
- `DJANGO_DEBUG=false`.
- `DJANGO_ALLOWED_HOSTS`: your public host names, comma-separated.
- `DJANGO_CSRF_TRUSTED_ORIGINS`: your public frontend URLs with `https://`.
- `POSTGRES_*`: database connection settings.
- `CELERY_BROKER_URL`: your Redis URL.
- `AEGIS_API_URL`: the internal address where the Next.js server reaches the
  Django backend, for example `http://backend:8000`.

Never commit `.env`. Keep it out of logs and error pages.

## 2. Build the images

From the repository root:

```bash
docker build -f infrastructure/docker/backend.Dockerfile -t aegis-backend .
docker build -f infrastructure/docker/frontend.Dockerfile -t aegis-frontend .
docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox
```

The API image does not contain the Docker CLI. Strategy runs need a sandbox
runner. For production, run sandbox runs on a worker host that has Docker and
mount the Docker socket into a dedicated worker container, or keep strategy
runs on the same host as a separate worker service. Do not mount the Docker
socket into the public web container.

## 3. Run the database migrations

```bash
docker run --rm --env-file .env aegis-backend python manage.py migrate
```

## 4. Start the services

Example with Docker Compose (add these services next to PostgreSQL and Redis):

```yaml
services:
  backend:
    image: aegis-backend
    env_file: .env
    command: gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
    ports: ["127.0.0.1:8000:8000"]
    depends_on: [postgres, redis]

  worker:
    image: aegis-backend
    env_file: .env
    command: celery -A config worker -l info
    depends_on: [postgres, redis]

  beat:
    image: aegis-backend
    env_file: .env
    command: celery -A config beat -l info
    depends_on: [postgres, redis]

  frontend:
    image: aegis-frontend
    environment:
      AEGIS_API_URL: http://backend:8000
    ports: ["127.0.0.1:3000:3000"]
    depends_on: [backend]
```

Put HTTPS in front of the frontend with a reverse proxy such as Caddy or
Nginx. The Django session cookie is `Secure` when `DJANGO_DEBUG=false`, so
use HTTPS for every public URL.

## 5. Health check

`GET /healthz/` returns JSON with status `ok` when the database answers. Use
it for load balancer and container checks. It needs no login.

```bash
curl -fsS http://127.0.0.1:8000/healthz/
```

## 6. Logging

The backend logs plain text to standard output. Collect it with your host or
container logging system. Do not log request bodies, passwords or secret
settings.

## 7. Background jobs

Celery Beat schedules:

- Binance candle sync every 15 minutes.
- Pending paper limit order processing every minute.
- Automatic strategy link catch-up every minute.

Run one Beat process only. You can run several workers.

## 8. Backups

Back up PostgreSQL on a schedule. Keep the Redis data only as a queue; do not
rely on it for history. Stored market data and audit events live in PostgreSQL.

## 9. Optional seed data

For a demo or staging environment only:

```bash
docker run --rm --env-file .env aegis-backend python manage.py seed_demo
```

Do not run the demo seed command on a public production site with known
passwords.
