"""Check production settings before a deployment."""

import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

DEV_SECRET = "dev-only-insecure-secret-key-change-me"


class Command(BaseCommand):
    help = "Check production settings and print errors and warnings."

    def handle(self, *args, **options):
        errors = []
        warnings = []

        def error(message):
            errors.append(message)

        def warn(message):
            warnings.append(message)

        if settings.DEBUG:
            error("DJANGO_DEBUG must be false in production.")
        secret = getattr(settings, "SECRET_KEY", "") or ""
        if secret == DEV_SECRET or len(secret) < 32:
            error("DJANGO_SECRET_KEY must be set to a long random value.")
        hosts = list(getattr(settings, "ALLOWED_HOSTS", []) or [])
        if not hosts:
            error("DJANGO_ALLOWED_HOSTS must list the public host names.")
        elif "*" in hosts:
            error("DJANGO_ALLOWED_HOSTS must not use the wildcard '*'.")
        origins = list(getattr(settings, "CSRF_TRUSTED_ORIGINS", []) or [])
        if not origins:
            error("DJANGO_CSRF_TRUSTED_ORIGINS must list the public HTTPS origins.")
        for origin in origins:
            if not str(origin).startswith("https://"):
                error(f"CSRF trusted origin must use HTTPS: {origin}")
        if not getattr(settings, "SECURE_SSL_REDIRECT", True):
            warn("DJANGO_SECURE_SSL=true is recommended in production.")
        engine = settings.DATABASES.get("default", {}).get("ENGINE", "")
        if "sqlite" in engine:
            error("POSTGRES_DB and the PostgreSQL database settings are required.")
        broker = str(getattr(settings, "CELERY_BROKER_URL", "") or "")
        if not broker or broker.startswith("memory://"):
            error("CELERY_BROKER_URL must point to Redis or another broker.")
        elif "127.0.0.1" in broker or "localhost" in broker:
            warn("CELERY_BROKER_URL points at localhost. Use the service name in Compose.")
        email_backend = str(getattr(settings, "EMAIL_BACKEND", "") or "")
        if any(
            name in email_backend
            for name in ("console", "filebased", "locmem", "dummy")
        ):
            error("EMAIL_BACKEND must use SMTP or a real email backend.")
        email_host = str(getattr(settings, "EMAIL_HOST", "") or "")
        if not email_host or email_host == "localhost":
            warn("EMAIL_HOST is not set to a real mail server.")
        from_email = str(getattr(settings, "DEFAULT_FROM_EMAIL", "") or "")
        if "aegis.local" in from_email or "localhost" in from_email:
            error("DEFAULT_FROM_EMAIL must use your real domain.")
        frontend_url = str(getattr(settings, "FRONTEND_URL", "") or "")
        if not frontend_url.startswith("https://"):
            error("FRONTEND_URL must use HTTPS.")
        runner_url = str(getattr(settings, "SANDBOX_RUNNER_URL", "") or "")
        runner_token = str(getattr(settings, "SANDBOX_RUNNER_TOKEN", "") or "")
        if runner_url:
            if not runner_token or runner_token.startswith("change-me"):
                error("SANDBOX_RUNNER_TOKEN must be a long random value.")
        else:
            warn("SANDBOX_RUNNER_URL is empty. The backend will use its local Docker mode.")
        for name in (
            "POSTGRES_PASSWORD",
            "EMAIL_HOST_PASSWORD",
            "DJANGO_SECRET_KEY",
            "SANDBOX_RUNNER_TOKEN",
        ):
            value = os.environ.get(name, "")
            if value.startswith("change-me"):
                error(f"{name} still uses the example value.")

        for warning in warnings:
            self.stdout.write(self.style.WARNING(f"WARN: {warning}"))
        for item in errors:
            self.stdout.write(self.style.ERROR(f"ERROR: {item}"))
        if not errors and not warnings:
            self.stdout.write(self.style.SUCCESS("Production preflight passed."))
        elif not errors:
            self.stdout.write(
                self.style.SUCCESS("Production preflight passed with warnings.")
            )
        if errors:
            raise CommandError(
                f"Production preflight failed with {len(errors)} error(s)."
            )
