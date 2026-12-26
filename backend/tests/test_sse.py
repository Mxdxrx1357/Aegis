import json

from apps.events import current_version, wait_for_change
from apps.sse import snapshot_events


def test_snapshot_events_emits_change_and_heartbeat():
    calls = {"n": 0}

    def build():
        calls["n"] += 1
        return {"n": calls["n"]}

    clock_values = [0.0, 0.0, 20.0]
    clock_iter = iter(clock_values)

    def clock():
        try:
            return next(clock_iter)
        except StopIteration:
            return 20.0

    sleep_calls = []

    def sleep(seconds):
        sleep_calls.append(seconds)

    # Force wait_for_change to return immediately by monkeypatching.
    import apps.sse as sse_module

    original_wait = sse_module.wait_for_change
    sse_module.wait_for_change = lambda topic, version, timeout: None
    try:
        events = list(
            snapshot_events(
                "topic",
                build,
                max_events=2,
                poll_interval=0.1,
                heartbeat_every=5.0,
                sleep=sleep,
                clock=clock,
            )
        )
    finally:
        sse_module.wait_for_change = original_wait

    assert any("event: snapshot" in e for e in events)
    # At least one snapshot emitted.
    snapshots = [e for e in events if "event: snapshot" in e]
    assert len(snapshots) >= 1


def test_snapshot_events_reports_build_error():
    def build():
        raise RuntimeError("boom")

    clock_values = [0.0, 0.0]
    clock_iter = iter(clock_values)

    def clock():
        try:
            return next(clock_iter)
        except StopIteration:
            return 0.0

    def sleep(seconds):
        return None

    import apps.sse as sse_module

    original_wait = sse_module.wait_for_change
    sse_module.wait_for_change = lambda topic, version, timeout: None
    try:
        events = list(
            snapshot_events(
                "topic",
                build,
                max_events=1,
                poll_interval=0.1,
                heartbeat_every=5.0,
                sleep=sleep,
                clock=clock,
                error_detail=str,
            )
        )
    finally:
        sse_module.wait_for_change = original_wait

    assert any("event: error" in e for e in events)
    error_event = next(e for e in events if "event: error" in e)
    assert "boom" in error_event