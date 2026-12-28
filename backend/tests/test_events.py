"""Tests for the event notifier and its Redis pub/sub transport."""

import fnmatch
import json
import os
import queue
import threading
import time
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps import events


class FakeEventServer:
    """Small in-memory stand-in for Redis pub/sub."""

    def __init__(self):
        self.lock = threading.Lock()
        self.messages = []
        self.pubsubs = []

    def publish(self, channel, message):
        with self.lock:
            self.messages.append((channel, message))
            targets = list(self.pubsubs)
        for pubsub in targets:
            pubsub.offer(channel, message)
        return len(targets)


class FakePubSub:
    def __init__(self, server):
        self.server = server
        self.queue = queue.Queue()
        self.patterns = []

    def psubscribe(self, *patterns):
        self.patterns.extend(patterns)
        with self.server.lock:
            self.server.pubsubs.append(self)

    def offer(self, channel, message):
        with self.server.lock:
            patterns = list(self.patterns)
        if any(fnmatch.fnmatchcase(channel, pattern) for pattern in patterns):
            self.queue.put(
                {
                    "type": "pmessage",
                    "pattern": b"aegis:events:*",
                    "channel": channel.encode("utf-8"),
                    "data": message.encode("utf-8"),
                }
            )

    def get_message(self, timeout=None):
        try:
            return self.queue.get(timeout=timeout or 0.05)
        except queue.Empty:
            return None


class FakeRedis:
    def __init__(self, server):
        self.server = server

    def publish(self, channel, message):
        return self.server.publish(channel, message)

    def pubsub(self, ignore_subscribe_messages=True):
        return FakePubSub(self.server)

    def close(self):
        pass


class BrokenRedis:
    def publish(self, channel, message):
        raise ConnectionError("redis is down")

    def close(self):
        pass


class EventTransportTests(SimpleTestCase):
    def setUp(self):
        events._reset_for_tests()

    def tearDown(self):
        events._reset_for_tests()

    def test_notify_wakes_local_waiter_without_redis(self):
        with override_settings(EVENTS_REDIS_URL="memory://"):
            result = {}
            done = threading.Event()

            def waiter():
                result["version"] = events.wait_for_change("sessions:1", 0, 5.0)
                done.set()

            thread = threading.Thread(target=waiter)
            thread.start()
            events.notify("sessions:1")
            self.assertTrue(done.wait(2.0))
            thread.join(2.0)
            self.assertEqual(result["version"], 1)

    def test_notify_publishes_to_redis_channel(self):
        server = FakeEventServer()
        with override_settings(EVENTS_REDIS_URL="redis://events.test/0"):
            with mock.patch.object(
                events,
                "_redis_from_url",
                side_effect=lambda url, **kwargs: FakeRedis(server),
            ):
                events.notify("approval:42")
        self.assertEqual(len(server.messages), 1)
        channel, payload = server.messages[0]
        self.assertEqual(channel, "aegis:events:approval:42")
        self.assertEqual(
            json.loads(payload),
            {"origin": events.origin_id(), "topic": "approval:42"},
        )
        self.assertEqual(events.current_version("approval:42"), 1)

    def _message(self, topic, data, *, channel=None, kind="pmessage"):
        raw_channel = channel or events.CHANNEL_PREFIX + topic
        if isinstance(raw_channel, str):
            raw_channel = raw_channel.encode("utf-8")
        return {"type": kind, "channel": raw_channel, "data": data}

    def test_own_echo_does_not_bump_topic_again(self):
        topic = "approval:own-echo"
        with override_settings(EVENTS_REDIS_URL="memory://"):
            events.notify(topic)
        payload = events._encode_payload(topic).encode("utf-8")
        events._handle_message(self._message(topic, payload))
        self.assertEqual(events.current_version(topic), 1)

    def test_other_process_payload_bumps_topic_once(self):
        topic = "approval:other-process"
        payload = json.dumps({"origin": "1234-other", "topic": topic}).encode("utf-8")
        events._handle_message(self._message(topic, payload))
        self.assertEqual(events.current_version(topic), 1)

    def test_legacy_plain_topic_payload_is_treated_as_remote(self):
        topic = "approval:legacy"
        events._handle_message(self._message(topic, topic.encode("utf-8")))
        self.assertEqual(events.current_version(topic), 1)

    def test_non_message_and_unrelated_channels_are_ignored(self):
        topic = "approval:ignored"
        payload = json.dumps({"origin": "1234-other", "topic": topic}).encode("utf-8")
        events._handle_message(self._message(topic, payload, kind="subscribe"))
        events._handle_message(
            self._message(topic, payload, channel=b"other:approval:ignored")
        )
        events._handle_message(None)
        self.assertEqual(events.current_version(topic), 0)

    def test_origin_is_regenerated_when_process_id_changes(self):
        first = events.origin_id()
        self.assertTrue(first.startswith(f"{os.getpid()}-"))
        self.assertEqual(events.origin_id(), first)
        with mock.patch.object(events.os, "getpid", return_value=os.getpid() + 100000):
            forked = events.origin_id()
        self.assertNotEqual(forked, first)
        self.assertTrue(forked.startswith(f"{os.getpid() + 100000}-"))
        self.assertNotEqual(events.origin_id(), forked)

    def test_remote_message_wakes_waiter(self):
        server = FakeEventServer()
        with override_settings(EVENTS_REDIS_URL="redis://events.test/0"):
            with mock.patch.object(
                events,
                "_redis_from_url",
                side_effect=lambda url, **kwargs: FakeRedis(server),
            ):
                result = {}
                done = threading.Event()

                def waiter():
                    topic = "approval:7"
                    result["version"] = events.wait_for_change(
                        topic, events.current_version(topic), 5.0
                    )
                    done.set()

                thread = threading.Thread(target=waiter)
                thread.start()
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    with server.lock:
                        if server.pubsubs:
                            break
                    time.sleep(0.01)
                self.assertTrue(server.pubsubs, "listener did not subscribe")

                started = time.monotonic()
                server.publish("aegis:events:approval:7", "approval:7")
                self.assertTrue(done.wait(2.0))
                self.assertLess(time.monotonic() - started, 1.5)
                thread.join(2.0)
                self.assertEqual(result["version"], 1)

    def test_publish_failure_keeps_local_notify(self):
        with override_settings(EVENTS_REDIS_URL="redis://events.test/0"):
            with mock.patch.object(
                events, "_redis_from_url", return_value=BrokenRedis()
            ):
                events.notify("sessions:2")
                events.notify("sessions:2")
        self.assertEqual(events.current_version("sessions:2"), 2)

    def test_non_redis_broker_stays_local(self):
        with override_settings(EVENTS_REDIS_URL="memory://"):
            with mock.patch.object(events, "_redis_from_url") as factory:
                events.notify("sessions:3")
                factory.assert_not_called()
        self.assertEqual(events.current_version("sessions:3"), 1)

    def test_transport_status_reports_local_mode(self):
        with override_settings(EVENTS_REDIS_URL="memory://"):
            status = events.transport_status()
        self.assertEqual(status["mode"], "local")
        self.assertFalse(status["configured"])
        self.assertFalse(status["degraded"])

    def test_publish_failure_marks_transport_degraded_and_logs_warning(self):
        with override_settings(EVENTS_REDIS_URL="redis://events.test/0"):
            with mock.patch.object(events, "_redis_from_url", return_value=BrokenRedis()):
                with self.assertLogs("apps.events", level="WARNING") as logs:
                    events.notify("sessions:9")
                status = events.transport_status()
        self.assertTrue(status["degraded"])
        self.assertEqual(status["publish_failures"], 1)
        self.assertFalse(status["realtime_wakes"])
        self.assertTrue(status["last_error"])
        self.assertIn("Event wake publish failed", "\n".join(logs.output))
