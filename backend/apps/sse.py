"""Shared server-sent event loop for snapshot streams.

A stream sends a ``snapshot`` event when the payload changes, a comment
heartbeat while the connection is idle, and an ``error`` event when the payload
cannot be built. Between sends it waits on the event notifier, so a change in
another process wakes it at once.
"""

import json
import time

from apps.events import current_version, wait_for_change


def snapshot_events(
    topic: str,
    build_payload,
    *,
    max_events: int = 0,
    poll_interval: float = 3.0,
    heartbeat_every: float = 15.0,
    sleep=time.sleep,
    clock=time.monotonic,
):
    last_payload = None
    last_sent_at = clock()
    sent = 0
    while True:
        version = current_version(topic)
        try:
            serialized = json.dumps(build_payload(), default=str)
            if serialized != last_payload:
                last_payload = serialized
                yield f"event: snapshot\ndata: {serialized}\n\n"
                sent += 1
                last_sent_at = clock()
                if max_events and sent >= max_events:
                    return
            elif clock() - last_sent_at >= heartbeat_every:
                yield ": ping\n\n"
                last_sent_at = clock()
        except Exception as exc:  # noqa: BLE001 - keep the stream open with an error event
            yield "event: error\ndata: " + json.dumps({"detail": str(exc)}) + "\n\n"
            if max_events and sent + 1 >= max_events:
                return
        if poll_interval <= 0:
            sleep(poll_interval)
        else:
            wait_for_change(topic, version, poll_interval)
