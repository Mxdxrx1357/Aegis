# Dedicated sandbox runner image with the Docker CLI.
#
# Only the runner service mounts /var/run/docker.sock. It receives validated
# run requests from workers and starts short-lived sandbox containers on the
# host daemon. Workers and the web app do not have Docker access. Build from
# the repository root:
#   docker build -f infrastructure/docker/worker.Dockerfile -t aegis-runner .

FROM docker:29.10-cli@sha256:cc8dfc3346c62e18fef4a763004e6a4a09edbe23c2796b5a531bc416fea27439 AS docker-cli

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Copy only the static Docker CLI from the official image.
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --retries 10 --timeout 120 -r /app/requirements.txt

COPY backend /app/backend
COPY infrastructure/docker/sandbox /app/infrastructure/docker/sandbox
WORKDIR /app/backend

RUN addgroup --system aegis && adduser --system --ingroup aegis aegis \
    && chown -R aegis:aegis /app
USER aegis

CMD ["celery", "-A", "config", "worker", "-l", "info"]
