# ADR 0029: Production Compose Stack and Password Reset

## Status

Accepted.

## Context

The deployment guide had only Compose snippets. It did not define a complete
service set, a worker with the Docker CLI for the strategy sandbox, or a
real-time stream worker. The frontend image also built without a configurable
backend URL, so container deployments could bake the wrong API address.

Accounts had signup, login, logout and me endpoints, but no password reset.
Users who forgot a password could not recover their account.

## Decision

1. **Production Compose stack.**
   - `docker-compose.prod.yml` defines PostgreSQL, Redis, a one-shot migrate
     service, the Gunicorn backend, the Celery worker, Celery Beat, the
     real-time paper stream worker and the Next.js frontend.
   - Service dependencies use health checks and migration completion.
   - The worker image (`infrastructure/docker/worker.Dockerfile`) includes the
     Docker CLI and mounts `/var/run/docker.sock`. The public web container
     does not mount the Docker socket.
   - `DOCKER_GID` sets the host Docker socket group so the non-root worker user
     can reach the socket on Linux.
   - The frontend image accepts the `AEGIS_API_URL` build argument and binds
     to all container interfaces; Compose publishes it on `127.0.0.1:3000`
     for a reverse proxy to expose with HTTPS.
   - `.env.production.example` lists production secrets and settings.

2. **Password reset.**
   - `POST /api/v1/auth/password-reset/` accepts an email and always returns
     the same message. If an active user matches, Django's token generator
     creates a single-use link to `{FRONTEND_URL}/reset-password?uid=...&token=...`
     and sends it through Django email. Unknown or inactive emails send no
     message.
   - `POST /api/v1/auth/password-reset/confirm/` takes `uid`, `token` and
     `new_password`, validates the token and Django password validators, and
     stores the new password. Changing the password invalidates the token.
   - Local development uses the console email backend. Production defaults to
     SMTP and reads `EMAIL_*`, `DEFAULT_FROM_EMAIL` and `FRONTEND_URL` from the
     environment. The request endpoint is rate limited to 5 requests per hour
     per IP address.
   - The `/reset-password` dashboard page sends the request or sets the new
     password. The sign-in card links to it.

## Consequences

- A single Compose command starts the full paper trading service set once
  `.env` and the sandbox image are ready. HTTPS and SMTP still need real
  public configuration.
- The web image does not run sandbox containers. Backtests and automatic paper
  links run in the worker; the synchronous strategy run endpoint needs a host
  with Docker access.
- Email verification, two-factor login and user settings remain future work.
- Tests in `tests/test_password_reset.py` cover request privacy, email
  content, reset success, token invalidation and validation errors.
