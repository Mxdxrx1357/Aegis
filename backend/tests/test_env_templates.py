"""Tests that the environment templates exist and cover every setting."""

import re
from pathlib import Path

from django.test import SimpleTestCase

REPO_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = REPO_ROOT / "backend" / "config" / "settings.py"
PRODUCTION_TEMPLATE = REPO_ROOT / ".env.production.example"
DEVELOPMENT_TEMPLATE = REPO_ROOT / ".env.example"
PRODUCTION_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "production-verification.yml"

# Keys meant to be left empty unless the feature is used. The production
# template may only leave these keys empty; every other setting needs a value
# so a fresh deployment does not silently fall back to a code default.
OPTIONAL_EMPTY_KEYS = {
    "AEGIS_BROKER_ENCRYPTION_KEY",
    "AEGIS_BROKER_ENCRYPTION_KEYS",
    "AEGIS_BROKER_MAX_DAILY_LOSS",
    "AEGIS_BROKER_MAX_POSITION_QUANTITY",
    "AEGIS_DB_PATH",
    "AEGIS_FRONTEND_DIR",
    "AEGIS_SECRET_ENCRYPTION_KEYS",
    "HOSTNAME_FOR_HEARTBEATS",
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "PUSH_GATEWAY_URL",
    "SENTRY_DSN",
    "STRIPE_PRICE_ENTERPRISE",
    "STRIPE_PRICE_PRO",
    "STRIPE_SECRET_KEY",
    "STRIPE_WEBHOOK_SECRET",
}


def _template_values(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line)
        if match:
            values[match.group(1)] = match.group(2)
    return values


def _settings_env_keys() -> set[str]:
    text = SETTINGS_FILE.read_text(encoding="utf-8")
    keys = set(re.findall(r"os\.environ\.get\(\s*\"([A-Z][A-Z0-9_]*)\"", text))
    keys.update(re.findall(r"os\.environ\[\s*\"([A-Z][A-Z0-9_]*)\"", text))
    return keys


class EnvTemplateTests(SimpleTestCase):
    def test_production_template_lists_every_setting(self):
        values = _template_values(PRODUCTION_TEMPLATE)
        missing = sorted(_settings_env_keys() - set(values))
        self.assertEqual(missing, [])

    def test_production_template_sets_every_non_optional_key(self):
        values = _template_values(PRODUCTION_TEMPLATE)
        empty = sorted(key for key, value in values.items() if not value)
        self.assertEqual(empty, sorted(key for key in values if key in OPTIONAL_EMPTY_KEYS))

    def test_production_template_uses_placeholder_secrets(self):
        values = _template_values(PRODUCTION_TEMPLATE)
        for key in (
            "DJANGO_SECRET_KEY",
            "POSTGRES_PASSWORD",
            "EMAIL_HOST_PASSWORD",
            "SANDBOX_RUNNER_TOKEN",
        ):
            self.assertTrue(
                values[key].startswith("change-me"),
                f"{key} must ship as a change-me placeholder, not a usable secret.",
            )
        self.assertEqual(values["DJANGO_DEBUG"], "false")
        self.assertEqual(values["AEGIS_ALLOW_LIVE_TRADING"], "false")
        self.assertEqual(values["AEGIS_BROKER_LIVE_DRY_RUN"], "false")
        self.assertEqual(values["AEGIS_BROKER_REQUIRE_LIVE_APPROVAL"], "true")
        self.assertEqual(values["AEGIS_STRATEGY_REQUIRE_LIVE_APPROVAL"], "true")
        self.assertEqual(values["EMAIL_BACKEND"], "django.core.mail.backends.smtp.EmailBackend")
        self.assertEqual(values["AEGIS_CELERY_TASK_ALWAYS_EAGER"], "false")
        self.assertEqual(values["AEGIS_SANDBOX_LOCAL"], "false")
        self.assertEqual(values["AEGIS_FAST_PASSWORD_HASHER"], "false")

    def test_development_template_lists_every_setting(self):
        values = _template_values(DEVELOPMENT_TEMPLATE)
        missing = sorted(_settings_env_keys() - set(values))
        self.assertEqual(missing, [])

    def test_development_template_covers_local_defaults(self):
        values = _template_values(DEVELOPMENT_TEMPLATE)
        for key in (
            "DJANGO_DEBUG",
            "DJANGO_SECRET_KEY",
            "CELERY_BROKER_URL",
            "FRONTEND_URL",
            "EMAIL_BACKEND",
            "SANDBOX_RUNNER_URL",
            "REALTIME_STREAM_HEARTBEAT_SECONDS",
        ):
            self.assertIn(key, values)
        self.assertEqual(values["DJANGO_DEBUG"], "true")
        self.assertEqual(values["POSTGRES_DB"], "")
        self.assertEqual(values["EMAIL_BACKEND"], "django.core.mail.backends.console.EmailBackend")
        self.assertEqual(values["AEGIS_ALLOW_LIVE_TRADING"], "false")

    def test_production_workflow_sed_anchors_exist_in_template(self):
        values = _template_values(PRODUCTION_TEMPLATE)
        workflow = PRODUCTION_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("cp .env.production.example .env", workflow)
        for key in re.findall(r"sed -i 's/\^([A-Z][A-Z0-9_]*)=", workflow):
            self.assertIn(key, values)
