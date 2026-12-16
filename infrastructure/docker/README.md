# Docker assets

Local development services (PostgreSQL, Redis) are defined in
`../../docker-compose.yml`.

Service images added in later milestones belong here:

- `backend.Dockerfile` — Django web and Celery worker image.
- `frontend.Dockerfile` — Next.js production image.

The strategy sandbox image is a separate decision, recorded in an ADR before
strategy execution is built.
