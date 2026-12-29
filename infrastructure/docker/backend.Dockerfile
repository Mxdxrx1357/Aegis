# Django API and Celery worker image for Project Aegis.
# Build from the repository root:
#   docker build -f infrastructure/docker/backend.Dockerfile -t aegis-backend .

FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --retries 10 --timeout 120 -r /app/requirements.txt

COPY backend /app/backend
COPY infrastructure/docker/sandbox/seccomp.json /app/infrastructure/docker/sandbox/seccomp.json
WORKDIR /app/backend

RUN addgroup --system aegis && adduser --system --ingroup aegis aegis \
    && chown -R aegis:aegis /app
USER aegis

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--no-control-socket"]
