"""Read-only live-trading readiness preflight.

The default deployment is paper-only (``AEGIS_ALLOW_LIVE_TRADING=false``).
Before an operator flips that flag, ``run_live_trading_preflight`` reports
whether the server and every live broker connection satisfy the live safety
gates. It never mutates data, never contacts a broker and never prints
credential values: connection checks come from ``live_promotion_checklist``
plus a boolean "credentials decrypt with the active key" check.
"""

from __future__ import annotations

from django.conf import settings

from apps.brokers.crypto import decrypt_credentials


def _check(key: str, ok: bool, detail: str) -> dict:
    return {"key": key, "ok": bool(ok), "detail": detail}


def server_checks() -> list[dict]:
    """Environment and safety-setting checks for live trading."""
    checks = [
        _check(
            "live_trading_enabled",
            bool(getattr(settings, "ALLOW_LIVE_TRADING", False)),
            "Set AEGIS_ALLOW_LIVE_TRADING=true only after the compliance "
            "review and staging rehearsal are complete.",
        ),
        _check(
            "broker_live_dry_run_off",
            not bool(getattr(settings, "BROKER_LIVE_DRY_RUN", False)),
            "Set AEGIS_BROKER_LIVE_DRY_RUN=false for real-money orders.",
        ),
        _check(
            "broker_encryption_key_set",
            bool(
                (getattr(settings, "BROKER_ENCRYPTION_KEY", "") or "").strip()
                or (
                    getattr(settings, "BROKER_ENCRYPTION_KEYS", "") or ""
                ).strip()
            ),
            "Set AEGIS_BROKER_ENCRYPTION_KEY (or AEGIS_BROKER_ENCRYPTION_KEYS) "
            "instead of falling back to the Django secret key.",
        ),
        _check(
            "live_approval_required",
            bool(getattr(settings, "BROKER_REQUIRE_LIVE_APPROVAL", True)),
            "Keep AEGIS_BROKER_REQUIRE_LIVE_APPROVAL=true so a live "
            "connection needs two-person approval.",
        ),
        _check(
            "strategy_live_approval_required",
            bool(getattr(settings, "STRATEGY_REQUIRE_LIVE_APPROVAL", True)),
            "Keep AEGIS_STRATEGY_REQUIRE_LIVE_APPROVAL=true so a strategy "
            "version needs two-person live approval.",
        ),
    ]
    return checks


def server_warnings() -> list[str]:
    """Non-blocking configuration suggestions."""
    warnings: list[str] = []
    position_gate = getattr(settings, "BROKER_MAX_POSITION_QUANTITY", None)
    loss_gate = getattr(settings, "BROKER_MAX_DAILY_LOSS", None)
    if not position_gate and not loss_gate:
        warnings.append(
            "No server-side risk backstop is set; configure "
            "AEGIS_BROKER_MAX_POSITION_QUANTITY or AEGIS_BROKER_MAX_DAILY_LOSS."
        )
    engine = (
        settings.DATABASES.get("default", {}).get("ENGINE", "")
        if isinstance(settings.DATABASES, dict)
        else ""
    )
    if "sqlite" in str(engine).lower():
        warnings.append(
            "The default database is SQLite; PostgreSQL is recommended for "
            "live trading workloads."
        )
    return warnings


def live_connection_checks(connection) -> list[dict]:
    """Checklist for one live connection, including credential decryption."""
    from apps.brokers.services import live_promotion_checklist

    checks = list(live_promotion_checklist(connection)["checks"])
    token = getattr(connection, "encrypted_credentials", "") or ""
    decryptable = bool(token and decrypt_credentials(token))
    checks.append(
        _check(
            "credentials_decryptable",
            decryptable,
            "Stored broker credentials must decrypt with the active server key.",
        )
    )
    return checks


def run_live_trading_preflight() -> dict:
    """Return the read-only readiness report for server and live connections."""
    from apps.brokers.models import BrokerConnection

    checks = server_checks()
    connections: list[dict] = []
    queryset = (
        BrokerConnection.objects.filter(mode=BrokerConnection.MODE_LIVE)
        .select_related("workspace")
        .order_by("workspace__name", "name", "id")
    )
    for connection in queryset:
        connection_checks = live_connection_checks(connection)
        failed = [item["key"] for item in connection_checks if not item["ok"]]
        connections.append(
            {
                "id": str(connection.pk),
                "name": connection.name,
                "workspace_id": str(connection.workspace_id),
                "workspace_name": connection.workspace.name,
                "provider": connection.provider,
                "status": connection.status,
                "is_active": connection.is_active,
                "ready": not failed,
                "failed_checks": failed,
                "checks": connection_checks,
            }
        )

    server_ready = all(item["ok"] for item in checks)
    connections_ready = sum(1 for item in connections if item["ready"])
    ready = (
        server_ready
        and len(connections) > 0
        and connections_ready == len(connections)
    )
    return {
        "ready": ready,
        "paper_only": not bool(getattr(settings, "ALLOW_LIVE_TRADING", False)),
        "server_ready": server_ready,
        "connections_checked": len(connections),
        "connections_ready": connections_ready,
        "checks": checks,
        "warnings": server_warnings(),
        "connections": connections,
    }