"""Logging format selection and the JSON log formatter.

Every service logs one line per record to standard output. The default
``plain`` formatter keeps the readable line used during development. When
``AEGIS_LOG_FORMAT=json`` is set, each record is emitted as one JSON object
with fixed keys, so a log collector can parse web, worker, beat and stream
output without a per-service pattern. Unknown values fall back to ``plain``.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone

LOG_FORMAT_ENV = "AEGIS_LOG_FORMAT"
LOG_FORMATS = ("plain", "json")


def log_format_from_env(environ=None) -> str:
    """Return the configured log format: ``plain`` or ``json``."""
    env = os.environ if environ is None else environ
    value = str(env.get(LOG_FORMAT_ENV, "") or "").strip().lower()
    return value if value in LOG_FORMATS else "plain"


class JsonFormatter(logging.Formatter):
    """Render one log record as one JSON object on a single line.

    Fields are ``timestamp`` (UTC ISO 8601), ``level``, ``logger``,
    ``message`` and ``request_id`` (empty outside a request). An
    ``exception`` string with the formatted traceback is added when the
    record carries exception info, and ``stack_info`` when stack info was
    requested. Log bodies, secrets and settings are never added here; only
    what the logger already put in the record is serialized.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "") or "",
        }
        exc_info = record.exc_info
        if exc_info:
            # Logging normally stores an (type, value, traceback) tuple, but
            # a record built by hand may carry exc_info=True.
            if not isinstance(exc_info, tuple):
                exc_info = sys.exc_info()
            if exc_info and exc_info[0] is not None:
                payload["exception"] = self.formatException(exc_info)
        stack_info = getattr(record, "stack_info", None)
        if stack_info:
            payload["stack_info"] = stack_info
        return json.dumps(payload, ensure_ascii=False, default=str)
