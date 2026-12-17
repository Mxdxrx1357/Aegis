# Sandbox image for one strategy run (ADR 0007).
# Build from the repository root:
#   docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /sandbox

COPY harness.py /sandbox/harness.py

# Run as nobody:nogroup. The image has no network tools, no database driver
# and no project code. The runner adds network, filesystem and resource limits.
USER 65534:65534

ENTRYPOINT ["python", "/sandbox/harness.py"]
