"""Tests for the production preflight command."""

import os
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings


@override_settings(
    DEBUG=False,
    SECRET_KEY="p" * 48,
    ALLOWED_HOSTS=["trade.example.com"],
    CSRF_TRUSTED_ORIGINS=["https://trade.example.com"],
    SECURE_SSL_REDIRECT=True,
    DATABASES={
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "aegis",
            "USER": "aegis",
            "PASSWORD": "secret",
            "HOST": "postgres",
            "PORT": "5432",
        }
    },
    CELERY_BROKER_URL="redis://redis:6379/0",
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
    EMAIL_HOST="smtp.example.com",
    DEFAULT_FROM_EMAIL="Aegis <noreply@trade.example.com>",
    FRONTEND_URL="https://trade.example.com",
    SANDBOX_RUNNER_URL="http://runner:8081",
    SANDBOX_RUNNER_TOKEN="r" * 40,
)
class ProductionPreflightTests(TestCase):
    def test_valid_settings_pass(self):
        out = StringIO()
        with patch.dict(
            os.environ,
            {
                "POSTGRES_PASSWORD": "secret",
                "EMAIL_HOST_PASSWORD": "secret",
                "DJANGO_SECRET_KEY": "p" * 48,
                "SANDBOX_RUNNER_TOKEN": "r" * 40,
            },
            clear=False,
        ):
            call_command("production_preflight", stdout=out)
        self.assertIn("Production preflight passed.", out.getvalue())

    def test_development_defaults_fail(self):
        out = StringIO()
        with override_settings(
            DEBUG=True,
            SECRET_KEY="dev-only-insecure-secret-key-change-me",
            ALLOWED_HOSTS=[],
            CSRF_TRUSTED_ORIGINS=["http://localhost:3000"],
            DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3"}},
            CELERY_BROKER_URL="memory://",
            EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend",
            DEFAULT_FROM_EMAIL="Aegis <noreply@aegis.local>",
            FRONTEND_URL="http://127.0.0.1:3000",
            SANDBOX_RUNNER_URL="http://runner:8081",
            SANDBOX_RUNNER_TOKEN="",
        ), patch.dict(
            os.environ,
            {
                "POSTGRES_PASSWORD": "change-me",
                "SANDBOX_RUNNER_TOKEN": "change-me-to-a-long-random-runner-token",
            },
            clear=False,
        ):
            with self.assertRaises(CommandError):
                call_command("production_preflight", stdout=out)
        text = out.getvalue()
        self.assertIn("DJANGO_DEBUG", text)
        self.assertIn("DJANGO_SECRET_KEY", text)
        self.assertIn("PostgreSQL", text)
        self.assertIn("CELERY_BROKER_URL", text)
        self.assertIn("EMAIL_BACKEND", text)
        self.assertIn("FRONTEND_URL", text)
        self.assertIn("SANDBOX_RUNNER_TOKEN", text)
        self.assertIn("POSTGRES_PASSWORD", text)

    def test_warnings_do_not_fail(self):
        out = StringIO()
        with override_settings(
            SECURE_SSL_REDIRECT=False,
            EMAIL_HOST="localhost",
            SANDBOX_RUNNER_URL="",
        ), patch.dict(
            os.environ,
            {
                "POSTGRES_PASSWORD": "secret",
                "EMAIL_HOST_PASSWORD": "secret",
                "DJANGO_SECRET_KEY": "p" * 48,
                "SANDBOX_RUNNER_TOKEN": "r" * 40,
            },
            clear=False,
        ):
            call_command("production_preflight", stdout=out)
        self.assertIn("WARN:", out.getvalue())
        self.assertIn("passed with warnings", out.getvalue())
