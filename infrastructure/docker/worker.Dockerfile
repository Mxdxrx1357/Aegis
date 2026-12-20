# Dedicated sandbox runner image with the Docker CLI.
#
# Only the runner service mounts /var/run/docker.sock. It receives validated
# run requests from workers and starts short-lived sandbox containers on the
# host daemon. Workers and the web app do not have Docker access. Build from
# the repository root:
#   docker build -f infrastructure/docker/worker.Dockerfile -t aegis-runner .

FROM docker:27-cli@sha256:851f91d241214e7c6db86513b270d58776379aacc5eb9c4a87e5b47115e3065c AS docker-cli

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
