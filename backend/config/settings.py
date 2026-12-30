"""Django settings for Project Aegis.

Configuration is read from environment variables. Defaults are safe for local
development only. See documentation/conventions.md for the settings rules.
"""

import os
import sys
from datetime import timedelta
from pathlib import Path

from kombu import Exchange, Queue

from config.logging_utils import log_format_from_env

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Security -----------------------------------------------------------------

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-only-insecure-secret-key-change-me",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
if DEBUG and not ALLOWED_HOSTS:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# Production security defaults. These do nothing while DEBUG is true.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG and os.environ.get("DJANGO_SECURE_SSL", "true") == "true"

# Origins allowed to send unsafe requests with the CSRF cookie. The Next.js
# dev server proxies /api/v1 with the browser Origin header, so local dev
# trusts the frontend origins by default. Production sets the env variable.
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if DEBUG and not CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS = ["http://127.0.0.1:3000", "http://localhost:3000"]

# --- Applications -------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "drf_spectacular",
    "rest_framework",
    "apps.accounts.apps.AccountsConfig",
    "apps.workspaces.apps.WorkspacesConfig",
    "apps.markets.apps.MarketsConfig",
    "apps.strategies.apps.StrategiesConfig",
    "apps.backtesting.apps.BacktestingConfig",
    "apps.paper_trading.apps.PaperTradingConfig",
    "apps.journal.apps.JournalConfig",
    "apps.brokers.apps.BrokersConfig",
    "apps.reporting.apps.ReportingConfig",
    "apps.mailer.apps.MailerConfig",
    "apps.observability.apps.ObservabilityConfig",
]

MIDDLEWARE = [
    "config.middleware.RequestIdMiddleware",
    "apps.observability.middleware.MetricsMiddleware",
    "apps.observability.middleware.TracingMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.middleware.SessionActivityMiddleware",
    "apps.workspaces.middleware.ApiTokenScopeMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Database -----------------------------------------------------------------
# SQLite is the default for schema tests. Set POSTGRES_DB (and friends) to use
# PostgreSQL, for example with the docker-compose.yml at the repository root.

if os.environ.get("POSTGRES_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["POSTGRES_DB"],
            "USER": os.environ.get("POSTGRES_USER", "aegis"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "aegis"),
            "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get("AEGIS_DB_PATH", BASE_DIR / "db.sqlite3"),
            "OPTIONS": {"timeout": 30, "transaction_mode": "IMMEDIATE"},
        }
    }

# --- Authentication -----------------------------------------------------------

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalisation -----------------------------------------------------

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# --- Static files -------------------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Statically exported frontend directory for the desktop app.
FRONTEND_DIR = os.environ.get("AEGIS_FRONTEND_DIR", "").strip()

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Django REST Framework ----------------------------------------------------
# Secure by default: every endpoint requires an authenticated user unless it
# explicitly opts out.

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.workspaces.authentication.ApiTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.exception_handler.exception_handler",
    # Rates for views that set throttle_classes. Used by the auth endpoints.
    "DEFAULT_THROTTLE_RATES": {
        "auth_login_ip": os.environ.get("AUTH_LOGIN_IP_RATE", "10/min"),
        "auth_login_email": os.environ.get("AUTH_LOGIN_EMAIL_RATE", "5/min"),
        "auth_signup": "10/hour",
        "auth_password_reset": "5/hour",
        "candle_read": "60/min",
        "backtest_submit": "60/hour",
    },
}

# --- Celery -------------------------------------------------------------------
# Redis is the broker. Workers and Beat read the same settings module.

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
# Server-sent event streams use Redis pub/sub on this URL so a change made by
# a worker wakes streams in every web process. Set it to an empty string to
# keep notifications in one process.
EVENTS_REDIS_URL = os.environ.get("EVENTS_REDIS_URL", CELERY_BROKER_URL)
CELERY_TASK_ALWAYS_EAGER = os.environ.get(
    "AEGIS_CELERY_TASK_ALWAYS_EAGER", ""
).strip().lower() in {"1", "true", "yes", "on"}
CELERY_TASK_EAGER_PROPAGATES = False
CELERY_TIMEZONE = "UTC"
# Each worker process reserves one task at a time. A stopping worker (warm
# shutdown finishes the running task on SIGTERM) then leaves queued work for
# other workers instead of holding a prefetched backlog.
CELERY_WORKER_PREFETCH_MULTIPLIER = int(
    os.environ.get("CELERY_WORKER_PREFETCH_MULTIPLIER", "1")
)

# Workload isolation: the trading loop, user backtests and periodic
# maintenance run on separate queues so heavy jobs cannot starve order
# processing. Production runs one worker per queue (docker-compose.prod.yml).
# A single development worker must consume every queue with
# `-Q default,backtests,maintenance`.
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_QUEUES = (
    Queue("default", Exchange("default"), routing_key="default"),
    Queue("backtests", Exchange("backtests"), routing_key="backtests"),
    Queue("maintenance", Exchange("maintenance"), routing_key="maintenance"),
)
CELERY_TASK_ROUTES = {
    # Backtests run strategy code in the sandbox and are the heaviest jobs.
    "apps.backtesting.tasks.*": {"queue": "backtests"},
    # Housekeeping, network sync, reports and long safety scans.
    "apps.markets.tasks.*": {"queue": "maintenance"},
    "apps.reporting.tasks.*": {"queue": "maintenance"},
    "apps.paper_trading.tasks.evaluate_paper_drift": {"queue": "maintenance"},
    "apps.paper_trading.tasks.record_paper_equity_snapshots": {"queue": "maintenance"},
    "apps.workspaces.tasks.run_data_retention": {"queue": "maintenance"},
    "apps.workspaces.tasks.cleanup_old_audit_logs": {"queue": "maintenance"},
    "apps.workspaces.tasks.evaluate_secret_rotation_task": {"queue": "maintenance"},
    "apps.workspaces.tasks.backup_restore_drill_task": {"queue": "maintenance"},
    "apps.workspaces.tasks.maintain_scheduled_jobs": {"queue": "maintenance"},
    "apps.workspaces.tasks.send_api_token_expiry_reminders": {"queue": "maintenance"},
    "apps.brokers.tasks.reconcile_broker_connections_task": {"queue": "maintenance"},
    "apps.brokers.tasks.evaluate_broker_credential_rotation_task": {
        "queue": "maintenance"
    },
}

# Observability / tracing (optional; no-op when disabled or package missing).
OTEL_ENABLED = os.environ.get("OTEL_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
OTEL_SERVICE_NAME = os.environ.get("OTEL_SERVICE_NAME", "aegis").strip() or "aegis"
OTEL_EXPORTER_OTLP_ENDPOINT = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()

# Per-token API rate limit (requests per minute; 0 disables).
API_TOKEN_RATE_LIMIT_PER_MINUTE = int(
    os.environ.get("API_TOKEN_RATE_LIMIT_PER_MINUTE", "60") or 0
)

PUSH_GATEWAY_URL = os.environ.get("PUSH_GATEWAY_URL", "").strip()

# Error tracking (optional; no-op when DSN missing or package unavailable).
SENTRY_DSN = os.environ.get("SENTRY_DSN", "").strip()
SENTRY_ENVIRONMENT = os.environ.get("SENTRY_ENVIRONMENT", "").strip() or "development"
SENTRY_TRACES_SAMPLE_RATE = float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.0") or 0.0)
try:
    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration

    if SENTRY_DSN:
        sentry_sdk.init(
            dsn=SENTRY_DSN,
            environment=SENTRY_ENVIRONMENT,
            traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE,
            integrations=[DjangoIntegration()],
            send_default_pii=False,
        )
except Exception:  # pragma: no cover - optional dependency
    pass
CELERY_BEAT_SCHEDULE = {
    "monitor-broker-connections": {
        "task": "apps.brokers.tasks.monitor_broker_connections_task",
        "schedule": 5 * 60.0,
    },
    "sync-broker-orders": {
        "task": "apps.brokers.tasks.sync_broker_orders_task",
        "schedule": 60.0,
    },
    "deliver-queued-emails": {
        "task": "apps.mailer.tasks.deliver_queued_emails_task",
        "schedule": 60.0,
    },
    "reconcile-broker-connections": {
        "task": "apps.brokers.tasks.reconcile_broker_connections_task",
        "schedule": 15 * 60.0,
    },
    "sync-binance-candles": {
        "task": "apps.markets.tasks.sync_binance_candles",
        "schedule": 15 * 60.0,
    },
    "sync-equities-candles": {
        "task": "apps.markets.tasks.sync_equities_candles",
        "schedule": 24 * 60 * 60.0,
    },
    "process-paper-pending-orders": {
        "task": "apps.paper_trading.tasks.process_paper_pending_orders",
        "schedule": 60.0,
    },
    "catch-up-paper-strategy-links": {
        "task": "apps.paper_trading.tasks.catch_up_paper_strategy_links",
        "schedule": 60.0,
    },
    "catch-up-broker-strategy-links": {
        "task": "apps.brokers.tasks.catch_up_broker_strategy_links_task",
        "schedule": 60.0,
    },
    "reap-stale-sandbox-runs": {
        "task": "apps.strategies.tasks.reap_stale_sandbox_runs",
        "schedule": 60.0,
    },
    "record-paper-equity-snapshots": {
        "task": "apps.paper_trading.tasks.record_paper_equity_snapshots",
        "schedule": 24 * 60 * 60.0,
    },
    "process-alert-deliveries": {
        "task": "apps.workspaces.tasks.process_alert_deliveries",
        "schedule": 60.0,
    },
    "evaluate-paper-safety-pauses": {
        "task": "apps.paper_trading.tasks.evaluate_paper_safety_pauses",
        "schedule": 60.0,
    },
    "reconcile-paper-accounts": {
        "task": "apps.paper_trading.tasks.reconcile_paper_accounts",
        "schedule": 5 * 60.0,
    },
    "evaluate-paper-drift": {
        "task": "apps.paper_trading.tasks.evaluate_paper_drift",
        "schedule": 15 * 60.0,
    },
    "evaluate-paper-link-lag": {
        "task": "apps.paper_trading.tasks.evaluate_paper_link_lag",
        "schedule": 5 * 60.0,
    },
    "run-data-retention": {
        "task": "apps.workspaces.tasks.run_data_retention",
        "schedule": 24 * 60 * 60.0,
    },
    "evaluate-paper-risk-alerts": {
        "task": "apps.paper_trading.tasks.evaluate_paper_risk_alerts",
        "schedule": 15 * 60.0,
    },
    "evaluate-paper-execution-anomalies": {
        "task": "apps.paper_trading.tasks.evaluate_paper_execution_anomalies",
        "schedule": 5 * 60.0,
    },
    "monitor-and-repair-market-data": {
        "task": "apps.markets.tasks.monitor_and_repair_market_data",
        "schedule": 30 * 60.0,
    },
    "cross-check-market-data": {
        "task": "apps.markets.tasks.cross_check_market_data",
        "schedule": 60 * 60.0,
    },
    "check-market-providers": {
        "task": "apps.markets.tasks.check_market_providers",
        "schedule": 6 * 60 * 60.0,
    },
    "record-celery-heartbeat": {
        "task": "apps.workspaces.tasks.record_celery_heartbeat",
        "schedule": 60.0,
    },
    "cleanup-old-audit-logs": {
        "task": "apps.workspaces.tasks.cleanup_old_audit_logs",
        "schedule": 24 * 60 * 60.0,
    },
    "check-service-heartbeats": {
        "task": "apps.workspaces.tasks.check_service_heartbeats",
        "schedule": 60.0,
    },
    "maintain-scheduled-jobs": {
        "task": "apps.workspaces.tasks.maintain_scheduled_jobs",
        "schedule": 60.0,
    },
    "escalate-unacknowledged-alerts": {
        "task": "apps.workspaces.tasks.escalate_unacknowledged_alerts",
        "schedule": 60.0,
    },
    "send-api-token-expiry-reminders": {
        "task": "apps.workspaces.tasks.send_api_token_expiry_reminders",
        "schedule": 60 * 60.0,
    },
    "evaluate-broker-credential-rotation": {
        "task": "apps.brokers.tasks.evaluate_broker_credential_rotation_task",
        "schedule": 24 * 60 * 60.0,
    },
    "evaluate-secret-rotation": {
        "task": "apps.workspaces.tasks.evaluate_secret_rotation_task",
        "schedule": 24 * 60 * 60.0,
    },
    "backup-restore-drill": {
        "task": "apps.workspaces.tasks.backup_restore_drill_task",
        "schedule": 24 * 60 * 60.0,
    },
    "send-scheduled-reports": {
        "task": "apps.reporting.tasks.send_scheduled_reports",
        "schedule": 15 * 60.0,
    },
}

# --- Email and password reset ------------------------------------------------
# Local development prints emails to the console. Production uses SMTP when
# EMAIL_BACKEND is not set and DEBUG=false.

EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Aegis <noreply@aegis.local>")
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000").rstrip("/")

# --- Strategy sandbox ---------------------------------------------------------
# Each workspace may have this many strategy sandbox runs at the same time.
# A slot row expires after the TTL so a crashed worker does not block the
# workspace forever.

SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE = int(
    os.environ.get("SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE", "2")
)
SANDBOX_SLOT_TTL_SECONDS = int(os.environ.get("SANDBOX_SLOT_TTL_SECONDS", "120"))

# Dedicated sandbox runner service. When SANDBOX_RUNNER_URL is set, workers
# and the web app send run requests to this service instead of starting
# Docker containers directly. The service holds the Docker socket.
# The desktop app runs strategy code in a child process of the bundled
# backend instead of Docker. Set SANDBOX_RUNNER_URL to use an external runner.
SANDBOX_LOCAL_MODE = os.environ.get("AEGIS_SANDBOX_LOCAL", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
SANDBOX_RUNNER_URL = os.environ.get("SANDBOX_RUNNER_URL", "").strip().rstrip("/")
SANDBOX_RUNNER_TOKEN = os.environ.get("SANDBOX_RUNNER_TOKEN", "")
SANDBOX_RUNNER_BIND = os.environ.get("SANDBOX_RUNNER_BIND", "127.0.0.1")
SANDBOX_RUNNER_PORT = int(os.environ.get("SANDBOX_RUNNER_PORT", "8081"))
SANDBOX_RUNNER_TIMEOUT_SECONDS = float(
    os.environ.get("SANDBOX_RUNNER_TIMEOUT_SECONDS", "30")
)
SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE = int(
    os.environ.get("SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE", "60")
)
SANDBOX_RUNNER_MAX_CONCURRENT_RUNS = int(
    os.environ.get("SANDBOX_RUNNER_MAX_CONCURRENT_RUNS", "8")
)
SANDBOX_RUNNER_MAX_REQUEST_BYTES = int(
    os.environ.get("SANDBOX_RUNNER_MAX_REQUEST_BYTES", "5000000")
)
SANDBOX_RUNNER_STALE_AFTER_SECONDS = int(
    os.environ.get("SANDBOX_RUNNER_STALE_AFTER_SECONDS", "120")
)
# --- Alert delivery -----------------------------------------------------------
# Outbound email and webhook calls use this timeout in seconds.
ALERT_WEBHOOK_TIMEOUT_SECONDS = float(os.environ.get("ALERT_WEBHOOK_TIMEOUT_SECONDS", "5"))
ALERT_DELIVERY_MAX_ATTEMPTS = int(os.environ.get("ALERT_DELIVERY_MAX_ATTEMPTS", "4"))
ALERT_RETRY_BASE_SECONDS = int(os.environ.get("ALERT_RETRY_BASE_SECONDS", "60"))
ALERT_RETRY_MAX_SECONDS = int(os.environ.get("ALERT_RETRY_MAX_SECONDS", "3600"))
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))
EMAIL_OUTBOX_MAX_ATTEMPTS = int(os.environ.get("EMAIL_OUTBOX_MAX_ATTEMPTS", "5"))
EMAIL_OUTBOX_RETRY_BASE_SECONDS = int(
    os.environ.get("EMAIL_OUTBOX_RETRY_BASE_SECONDS", "60")
)
EMAIL_OUTBOX_RETRY_MAX_SECONDS = int(
    os.environ.get("EMAIL_OUTBOX_RETRY_MAX_SECONDS", "3600")
)

# --- Paper safety and data quality -------------------------------------------
# Paper fills are blocked when recent candle data is bad. The recent window is
# the number of newest bars checked for gaps, duplicates and outliers.
PAPER_DATA_QUALITY_BLOCK_ENABLED = os.environ.get(
    "PAPER_DATA_QUALITY_BLOCK_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
PAPER_QUALITY_RECENT_BARS = int(os.environ.get("PAPER_QUALITY_RECENT_BARS", "48"))
PAPER_RUNNER_FAILURE_PAUSE_THRESHOLD = int(
    os.environ.get("PAPER_RUNNER_FAILURE_PAUSE_THRESHOLD", "3")
)
# Minutes before a link auto-paused for repeated runner failures may retry on
# its own. 0 keeps such links paused until a user resumes them.
PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES = max(
    0, int(os.environ.get("PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES", "60"))
)

# --- Market data sync ---------------------------------------------------------
# What the scheduled Binance sync fetches on each run: the timeframes to keep
# up to date and how far back to refetch. The lookback rewrites recent bars and
# heals gaps; the upsert keeps repeated runs idempotent.

MARKET_DATA_SYNC_TIMEFRAMES = ["1h", "1d"]
MARKET_DATA_SYNC_LOOKBACK = timedelta(days=2)

# --- Second market data provider and quality repair -------------------------
# Primary provider for each scheduled sync. Each name must be registered in
# apps.markets.adapters.registry; other capable providers marked as failover
# are tried automatically when MARKET_DATA_FALLBACK_ENABLED is true.
MARKET_DATA_CRYPTO_PROVIDER = os.environ.get(
    "MARKET_DATA_CRYPTO_PROVIDER", "binance"
).strip()
MARKET_DATA_EQUITIES_PROVIDER = os.environ.get(
    "MARKET_DATA_EQUITIES_PROVIDER", "stooq"
).strip()
MARKET_DATA_FALLBACK_ENABLED = os.environ.get(
    "MARKET_DATA_FALLBACK_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
MARKET_DATA_REPAIR_ENABLED = os.environ.get(
    "MARKET_DATA_REPAIR_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
MARKET_DATA_CROSS_CHECK_ENABLED = os.environ.get(
    "MARKET_DATA_CROSS_CHECK_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# Scheduled provider drift self-check: probes every registered provider with a
# tiny recent window and raises a service health alert on a contract violation.
MARKET_DATA_PROVIDER_CHECK_ENABLED = os.environ.get(
    "MARKET_DATA_PROVIDER_CHECK_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
MARKET_DATA_CROSS_CHECK_LOOKBACK = timedelta(days=2)
MARKET_DATA_CROSS_CHECK_TOLERANCE = float(
    os.environ.get("MARKET_DATA_CROSS_CHECK_TOLERANCE", "0.02")
)
KRAKEN_API_BASE_URL = os.environ.get("KRAKEN_API_BASE_URL", "https://api.kraken.com")
# Public Binance market data endpoint. Binance answers HTTP 451 from regions it
# does not serve; set BINANCE_API_BASE_URL=https://data-api.binance.vision
# there to keep fetching public candles.
BINANCE_API_BASE_URL = os.environ.get(
    "BINANCE_API_BASE_URL", "https://api.binance.com"
)

# --- Service health, drift and reports ---------------------------------------
SERVICE_HEARTBEAT_STALE_SECONDS = int(
    os.environ.get("SERVICE_HEARTBEAT_STALE_SECONDS", "600")
)
SERVICE_QUEUE_BACKLOG_MINUTES = int(
    os.environ.get("SERVICE_QUEUE_BACKLOG_MINUTES", "30")
)
HOSTNAME_FOR_HEARTBEATS = os.environ.get("HOSTNAME_FOR_HEARTBEATS", "")

# Scheduled job ledger: lease timeout, retry backoff and dead-letter threshold.
SCHEDULED_JOB_LEASE_SECONDS = int(os.environ.get("SCHEDULED_JOB_LEASE_SECONDS", "300"))
SCHEDULED_JOB_MAX_ATTEMPTS = int(os.environ.get("SCHEDULED_JOB_MAX_ATTEMPTS", "3"))
SCHEDULED_JOB_RETRY_BASE_SECONDS = int(
    os.environ.get("SCHEDULED_JOB_RETRY_BASE_SECONDS", "60")
)
SCHEDULED_JOB_RETRY_MAX_SECONDS = int(
    os.environ.get("SCHEDULED_JOB_RETRY_MAX_SECONDS", "3600")
)
PAPER_DRIFT_MAX_RETURN_GAP = float(
    os.environ.get("PAPER_DRIFT_MAX_RETURN_GAP", "0.10")
)
PAPER_DRIFT_MAX_DRAWDOWN_GAP = float(
    os.environ.get("PAPER_DRIFT_MAX_DRAWDOWN_GAP", "0.10")
)
PAPER_DRIFT_MIN_TRADES = int(os.environ.get("PAPER_DRIFT_MIN_TRADES", "5"))
PAPER_DRIFT_AUTO_PAUSE_ENABLED = os.environ.get(
    "PAPER_DRIFT_AUTO_PAUSE_ENABLED", "false"
).strip().lower() in {"1", "true", "yes", "on"}
REPORTING_MAX_ROWS = int(os.environ.get("REPORTING_MAX_ROWS", "10000"))
AUDIT_LOG_RETENTION_DAYS = int(os.environ.get("AUDIT_LOG_RETENTION_DAYS", "365"))
CANDLE_RETENTION_DAYS = int(os.environ.get("CANDLE_RETENTION_DAYS", "0"))
# 0 keeps the records forever. Experiments are archival research evidence;
# pinned runs are never pruned while the experiment that references them exists.
EXPERIMENT_RETENTION_DAYS = int(os.environ.get("EXPERIMENT_RETENTION_DAYS", "0"))
BACKTEST_RUN_RETENTION_DAYS = int(
    os.environ.get("BACKTEST_RUN_RETENTION_DAYS", "0")
)
PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS = int(
    os.environ.get("PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS", "0")
)

# --- Brokers and live trading -------------------------------------------------
# Live broker orders stay off unless the server explicitly allows them.
ALLOW_LIVE_TRADING = os.environ.get("AEGIS_ALLOW_LIVE_TRADING", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
BROKER_LIVE_DRY_RUN = os.environ.get("AEGIS_BROKER_LIVE_DRY_RUN", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
BROKER_ENCRYPTION_KEY = os.environ.get("AEGIS_BROKER_ENCRYPTION_KEY", "")
# Comma-separated rotation keys. The first key encrypts new credentials; the
# other keys only decrypt old data until it is rotated.
BROKER_ENCRYPTION_KEYS = os.environ.get("AEGIS_BROKER_ENCRYPTION_KEYS", "")
# Comma-separated rotation keys for workspace secrets such as OIDC client
# secrets. Falls back to the broker keys or SECRET_KEY when empty.
SECRET_ENCRYPTION_KEYS = os.environ.get("AEGIS_SECRET_ENCRYPTION_KEYS", "")
BROKER_HTTP_TIMEOUT_SECONDS = float(
    os.environ.get("AEGIS_BROKER_HTTP_TIMEOUT_SECONDS", "10")
)
# A live connection needs approval by a second workspace member.
BROKER_REQUIRE_LIVE_APPROVAL = os.environ.get(
    "AEGIS_BROKER_REQUIRE_LIVE_APPROVAL", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# Safety gates for live broker orders. None disables the gate.
BROKER_MAX_POSITION_QUANTITY = os.environ.get("AEGIS_BROKER_MAX_POSITION_QUANTITY", "").strip() or None
BROKER_MAX_DAILY_LOSS = os.environ.get("AEGIS_BROKER_MAX_DAILY_LOSS", "").strip() or None
# A strategy version also needs approval before a live broker link can use it.
STRATEGY_REQUIRE_LIVE_APPROVAL = os.environ.get(
    "AEGIS_STRATEGY_REQUIRE_LIVE_APPROVAL", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# Pre-trade checks. Set values to 0 to disable a check for one provider.
BROKER_ENFORCE_TRADING_HOURS = os.environ.get(
    "AEGIS_BROKER_ENFORCE_TRADING_HOURS", "true"
).strip().lower() in {"1", "true", "yes", "on"}
BROKER_MIN_ORDER_NOTIONAL = {
    "simulated": 0.0,
    "alpaca": 1.0,
    "binance": 10.0,
    "interactive_brokers": 1.0,
    "mt5_bridge": 1.0,
}
BROKER_MIN_ORDER_QUANTITY = {
    "simulated": 0.0,
    "alpaca": 0.000001,
    "binance": 0.00000001,
    "interactive_brokers": 1.0,
    "mt5_bridge": 0.01,
}
BROKER_LIVE_TERMS_VERSION = "2026-12"

# --- Account security ---------------------------------------------------------
# Browser sessions end after this many idle minutes. Set 0 to disable.
SESSION_IDLE_TIMEOUT_MINUTES = int(
    os.environ.get("AEGIS_SESSION_IDLE_TIMEOUT_MINUTES", "30")
)
# End a session when the browser user-agent string changes. Set false to keep
# the session when a browser update changes the string.
SESSION_BIND_USER_AGENT = os.environ.get(
    "AEGIS_SESSION_BIND_USER_AGENT", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# End a session when the client IP address changes. Off by default: mobile
# networks can change the IP address without a real security risk.
SESSION_BIND_IP = os.environ.get(
    "AEGIS_SESSION_BIND_IP", "false"
).strip().lower() in {"1", "true", "yes", "on"}
API_TOKEN_EXPIRY_REMINDER_DAYS = int(
    os.environ.get("AEGIS_API_TOKEN_EXPIRY_REMINDER_DAYS", "7")
)
WORKSPACE_INVITATION_TTL_DAYS = int(
    os.environ.get("WORKSPACE_INVITATION_TTL_DAYS", "7")
)
REQUIRE_EMAIL_VERIFICATION = os.environ.get(
    "REQUIRE_EMAIL_VERIFICATION", "false"
).strip().lower() in {"1", "true", "yes", "on"}
TWO_FACTOR_ISSUER = os.environ.get("TWO_FACTOR_ISSUER", "Aegis")
TWO_FACTOR_CHALLENGE_TTL_SECONDS = int(
    os.environ.get("TWO_FACTOR_CHALLENGE_TTL_SECONDS", "300")
)
EMAIL_VERIFICATION_TTL_HOURS = int(
    os.environ.get("EMAIL_VERIFICATION_TTL_HOURS", "24")
)

# --- Real-time market stream ------------------------------------------------
# The real-time paper stream worker subscribes to Binance kline websocket
# streams for active strategy links. It refreshes subscriptions and reconnects
# after errors. See ADR 0027.

# Binance answers HTTP 451 from regions it does not serve. Public market data
# streams are still available from wss://data-stream.binance.vision there.
BINANCE_KLINE_STREAM_URL = os.environ.get(
    "BINANCE_KLINE_STREAM_URL", "wss://stream.binance.com:9443"
)
REALTIME_STREAM_REFRESH_SECONDS = float(
    os.environ.get("REALTIME_STREAM_REFRESH_SECONDS", "60")
)
REALTIME_STREAM_DISCOVERY_SECONDS = float(
    os.environ.get("REALTIME_STREAM_DISCOVERY_SECONDS", "2")
)
REALTIME_STREAM_RECONNECT_SECONDS = float(
    os.environ.get("REALTIME_STREAM_RECONNECT_SECONDS", "5")
)
# How often the stream worker records a service heartbeat (seconds).
REALTIME_STREAM_HEARTBEAT_SECONDS = float(
    os.environ.get("REALTIME_STREAM_HEARTBEAT_SECONDS", "30")
)

# --- Logging ------------------------------------------------------------------
# Plain text on standard output so host and container log collectors can read it.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {
            "()": "config.middleware.RequestIdLogFilter",
        },
    },
    "formatters": {
        "plain": {
            "format": "{asctime} {levelname} {name} [request_id={request_id}] {message}",
            "style": "{",
        },
        "json": {
            "()": "config.logging_utils.JsonFormatter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            # AEGIS_LOG_FORMAT=json emits one JSON object per line for log
            # collectors; plain (the default) keeps the readable line.
            "formatter": log_format_from_env(),
            "filters": ["request_id"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
    },
}

# --- Testing ------------------------------------------------------------------
# Use a fast password hasher while tests run. Test passwords need no strong
# hashing, and PBKDF2 dominates the runtime of the test suite.

if os.environ.get("AEGIS_FAST_PASSWORD_HASHER", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

_ARGV0 = Path(sys.argv[0]).as_posix().lower() if sys.argv else ""
if "test" in sys.argv or "pytest" in _ARGV0:
    # "test" covers manage.py test. "pytest" in argv[0] covers the pytest
    # executable and `python -m pytest` (argv[0] ends in pytest/__main__.py).
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    # Older tests use fixed historical candles. They opt in to the quality
    # gate with override_settings when they test it.
    if "PAPER_DATA_QUALITY_BLOCK_ENABLED" not in os.environ:
        PAPER_DATA_QUALITY_BLOCK_ENABLED = False
    # Unit tests need no Redis. Stream event tests override this setting.
    if "EVENTS_REDIS_URL" not in os.environ:
        EVENTS_REDIS_URL = "memory://"


# --- Stripe billing ----------------------------------------------------------
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
STRIPE_PRICE_PRO = os.environ.get("STRIPE_PRICE_PRO", "")
STRIPE_PRICE_ENTERPRISE = os.environ.get("STRIPE_PRICE_ENTERPRISE", "")
STRIPE_HTTP_TIMEOUT_SECONDS = float(
    os.environ.get("STRIPE_HTTP_TIMEOUT_SECONDS", "10")
)
