"""Build a redacted diagnostics zip for desktop support."""

from __future__ import annotations

import io
import os
import platform
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
MAX_LOG_BYTES = 512 * 1024


def _redact(text: str) -> str:
    """Remove values that look like secrets from text."""
    lines = []
    secret_words = (
        "secret",
        "password",
        "token",
        "key",
        "credential",
        "database_url",
        "authorization",
    )
    for line in text.splitlines():
        lower = line.lower()
        if any(word in lower for word in secret_words) and "=" in line:
            name = line.split("=", 1)[0].strip()
            lines.append(f"{name}=<redacted>")
        else:
            lines.append(line)
    return "\n".join(lines)


def build_info_text() -> str:
    lines = [
        f"Aegis diagnostics generated: {datetime.now(timezone.utc).isoformat()}",
        f"App version: {VERSION}",
        f"Python: {sys.version}",
        f"Platform: {platform.platform()}",
        f"Machine: {platform.machine()}",
        f"Frozen: {getattr(sys, 'frozen', False)}",
        f"Database path: {os.environ.get('AEGIS_DB_PATH', 'default')}",
        "",
        "Environment (names only):",
    ]
    for name in sorted(os.environ):
        if name.startswith(("AEGIS_", "DJANGO_", "CELERY_", "OTEL_")):
            lines.append(f"- {name}")
    try:
        from django.apps import apps

        lines.append("")
        lines.append("Application tables:")
        for config in apps.get_app_configs():
            if config.name.startswith("django."):
                continue
            for model in config.get_models():
                try:
                    lines.append(f"- {config.label}.{model.__name__}: {model.objects.count()}")
                except Exception:  # noqa: BLE001
                    lines.append(f"- {config.label}.{model.__name__}: unavailable")
    except Exception as exc:  # noqa: BLE001
        lines.append(f"Database summary unavailable: {exc}")
    return _redact("\n".join(lines)) + "\n"


def collect_logs(log_dir: Path | None = None) -> list[tuple[str, bytes]]:
    entries: list[tuple[str, bytes]] = []
    if log_dir is None or not log_dir.is_dir():
        return entries
    for path in sorted(log_dir.rglob("*.log")):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if len(data) > MAX_LOG_BYTES:
            data = data[-MAX_LOG_BYTES:]
        entries.append((f"logs/{path.name}", _redact(data.decode("utf-8", "replace")).encode("utf-8")))
    return entries


def export_diagnostics(zip_path, log_dir=None) -> Path:
    """Write a diagnostics zip and return its path."""
    target = Path(zip_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("info.txt", build_info_text())
        for name, data in collect_logs(Path(log_dir) if log_dir else None):
            archive.writestr(name, data)
    return target
