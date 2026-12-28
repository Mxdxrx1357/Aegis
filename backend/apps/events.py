"""Change notifications for streaming views.

Each process keeps a local version counter for every topic. Streams wait on
that counter and wake as soon as the topic changes.

``notify`` also publishes the topic to Redis pub/sub when a Redis URL is
configured. Every process that waits on a stream subscribes to the wildcard
channel, so a change made by a Celery worker or another web process wakes the
stream at once. The published payload carries a per-process origin id; the
listener ignores the echo of its own publish because ``notify`` already
bumped the local version, and bumps once for every other process. A plain
topic payload from an older process is treated as remote. When Redis is not
configured (for example ``memory://`` in tests) or cannot be reached,
notifications stay inside the process and the stream fallback poll still picks
up the change. A Redis failure logs a warning and shows as ``degraded`` in
``transport_status()``.
"""

import contextlib
import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

CHANNEL_PREFIX = "aegis:events:"
PUBLISH_RETRY_SECONDS = 5.0
LISTEN_RETRY_MIN_SECONDS = 0.5
LISTEN_RETRY_MAX_SECONDS = 30.0

_condition = threading.Condition()
_versions: dict[str, int] = {}
_publisher = None
_publisher_lock = threading.Lock()
_unavailable_until = 0.0
_origin = ""
_origin_pid: int | None = None
_origin_lock = threading.Lock()
_listener = None
_listener_lock = threading.Lock()
_stop_listener = threading.Event()
_status_lock = threading.Lock()
_status = {
    "publish_degraded": False,
    "listener_started": False,
    "listener_connected": False,
    "publish_failures": 0,
    "last_error": "",
    "last_error_at": None,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_error(exc) -> None:
    with _status_lock:
        _status["last_error"] = str(exc)
        _status["last_error_at"] = _now_iso()


def _redis_url() -> str:
    try:
        from django.conf import settings

        url = getattr(settings, "EVENTS_REDIS_URL", "")
    except Exception:  # noqa: BLE001 - keep notifications usable without settings
        return ""
    url = str(url or "").strip()
    return url if url.startswith(("redis://", "rediss://")) else ""


def _redis_from_url(url: str, **kwargs):
    import redis

    return redis.Redis.from_url(url, **kwargs)


def _close(client) -> None:
    if client is not None:
        with contextlib.suppress(Exception):
            client.close()


def _bump(topic: str) -> None:
    with _condition:
        _versions[topic] = _versions.get(topic, 0) + 1
        _condition.notify_all()


def origin_id() -> str:
    """Return this process's publish origin, regenerated after a fork."""
    global _origin, _origin_pid
    pid = os.getpid()
    if _origin and _origin_pid == pid:
        return _origin
    with _origin_lock:
        if not _origin or _origin_pid != pid:
            _origin = f"{pid}-{uuid.uuid4().hex}"
            _origin_pid = pid
        return _origin


def _encode_payload(topic: str) -> str:
    return json.dumps(
        {"origin": origin_id(), "topic": topic},
        separators=(",", ":"),
        sort_keys=True,
    )


def _decode_text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value if isinstance(value, str) else ""


def _is_own_echo(data) -> bool:
    """Return True when ``data`` was published by this process."""
    text = _decode_text(data)
    if not text:
        return False
    try:
        payload = json.loads(text)
    except ValueError:
        # Older processes publish the bare topic; treat that as remote.
        return False
    return isinstance(payload, dict) and payload.get("origin") == origin_id()


def notify(topic: str) -> None:
    """Publish a change on ``topic`` and wake waiters in every process.

    The local version is bumped once here. The Redis listener skips this
    process's own echo, so a Redis round trip does not bump the topic again.
    """
    _bump(topic)
    _publish(topic)


def _publish(topic: str) -> None:
    global _publisher, _unavailable_until
    url = _redis_url()
    if not url:
        return
    with _publisher_lock:
        if time.monotonic() < _unavailable_until:
            return
        try:
            if _publisher is None:
                _publisher = _redis_from_url(
                    url, socket_connect_timeout=0.25, socket_timeout=0.25
                )
            _publisher.publish(CHANNEL_PREFIX + topic, _encode_payload(topic))
        except Exception as exc:  # noqa: BLE001 - Redis is an optional wake path
            _close(_publisher)
            _publisher = None
            _unavailable_until = time.monotonic() + PUBLISH_RETRY_SECONDS
            with _status_lock:
                _status["publish_degraded"] = True
                _status["publish_failures"] += 1
            _record_error(exc)
            logger.warning(
                "Event wake publish failed; cross-process wakes pause for %s seconds "
                "and waiters rely on polling: %s",
                PUBLISH_RETRY_SECONDS,
                exc,
            )
            return
        with _status_lock:
            was_degraded = _status["publish_degraded"]
            _status["publish_degraded"] = False
        if was_degraded:
            logger.info("Event wake publish works again.")


def _handle_message(message) -> None:
    if not message or message.get("type") not in ("message", "pmessage"):
        return
    channel = _decode_text(message.get("channel"))
    if not channel.startswith(CHANNEL_PREFIX):
        return
    if _is_own_echo(message.get("data")):
        return
    _bump(channel[len(CHANNEL_PREFIX):])


def _set_listener_connected(connected: bool) -> None:
    with _status_lock:
        previous = _status["listener_connected"]
        _status["listener_connected"] = connected
    if connected and not previous:
        logger.info("Event wake listener connected.")
    elif not connected and previous:
        logger.warning(
            "Event wake listener disconnected; cross-process wakes stop until it reconnects."
        )


def _listen_forever() -> None:
    backoff = LISTEN_RETRY_MIN_SECONDS
    while not _stop_listener.is_set():
        url = _redis_url()
        if not url:
            return
        client = None
        try:
            client = _redis_from_url(
                url, socket_connect_timeout=1.0, socket_keepalive=True
            )
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            pubsub.psubscribe(CHANNEL_PREFIX + "*")
            _set_listener_connected(True)
            backoff = LISTEN_RETRY_MIN_SECONDS
            while not _stop_listener.is_set():
                _handle_message(pubsub.get_message(timeout=0.5))
        except Exception as exc:  # noqa: BLE001 - reconnect with backoff
            _set_listener_connected(False)
            if not _stop_listener.is_set():
                _record_error(exc)
                logger.warning(
                    "Event wake listener failed and will reconnect: %s", exc
                )
        finally:
            _set_listener_connected(False)
            _close(client)
        if not _stop_listener.is_set():
            _stop_listener.wait(backoff)
            backoff = min(backoff * 2, LISTEN_RETRY_MAX_SECONDS)


def _ensure_listener() -> None:
    global _listener
    if not _redis_url():
        return
    with _listener_lock:
        if _listener is not None and _listener.is_alive():
            return
        _stop_listener.clear()
        with _status_lock:
            _status["listener_started"] = True
        _listener = threading.Thread(
            target=_listen_forever, name="aegis-events", daemon=True
        )
        _listener.start()


def current_version(topic: str) -> int:
    with _condition:
        return _versions.get(topic, 0)


def wait_for_change(topic: str, version: int, timeout: float) -> int:
    """Wait until ``topic`` changes past ``version`` or ``timeout`` passes."""
    _ensure_listener()
    with _condition:
        if _versions.get(topic, 0) == version:
            _condition.wait(timeout)
        return _versions.get(topic, 0)


def transport_status() -> dict:
    """Return the event transport health for operators and health checks."""
    configured = bool(_redis_url())
    with _status_lock:
        snapshot = dict(_status)
    listener_down = snapshot["listener_started"] and not snapshot["listener_connected"]
    degraded = configured and (snapshot["publish_degraded"] or listener_down)
    return {
        "configured": configured,
        "mode": "redis" if configured else "local",
        "degraded": degraded,
        "publish_failures": snapshot["publish_failures"],
        "listener_connected": bool(configured and snapshot["listener_connected"]),
        "last_error": snapshot["last_error"],
        "last_error_at": snapshot["last_error_at"],
        "realtime_wakes": configured and not degraded,
    }


def _reset_for_tests() -> None:
    """Clear module state between tests."""
    global _publisher, _listener, _unavailable_until
    _stop_listener.set()
    with _listener_lock:
        listener, _listener = _listener, None
    if listener is not None and listener.is_alive():
        listener.join(timeout=2.0)
    with _publisher_lock:
        client, _publisher = _publisher, None
    _close(client)
    _unavailable_until = 0.0
    with _status_lock:
        _status.update(
            {
                "publish_degraded": False,
                "listener_started": False,
                "listener_connected": False,
                "publish_failures": 0,
                "last_error": "",
                "last_error_at": None,
            }
        )
    with _condition:
        _versions.clear()
