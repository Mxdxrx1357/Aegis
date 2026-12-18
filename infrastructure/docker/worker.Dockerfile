# Celery worker image with the Docker CLI for the strategy sandbox.
#
# The worker mounts /var/run/docker.sock so DockerSandboxRunner can start
# short-lived sandbox containers on the host daemon. Do not mount the Docker
# socket into the public web container. Build from the repository root:
#   docker build -f infrastructure/docker/worker.Dockerfile -t aegis-worker .

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# docker.io supplies the docker CLI used by DockerSandboxRunner.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends docker.io ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend /app/backend
COPY infrastructure/docker/sandbox /app/infrastructure/docker/sandbox
WORKDIR /app/backend

RUN addgroup --system aegis && adduser --system --ingroup aegis aegis \
    && chown -R aegis:aegis /app
USER aegis

CMD ["celery", "-A", "config", "worker", "-l", "info"]
