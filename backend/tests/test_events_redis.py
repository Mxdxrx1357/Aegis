"""Integration tests for the event transport against a real Redis server.

Set ``REDIS_TEST_URL`` (for example ``redis://127.0.0.1:6379/0``) to run these
tests. CI starts a Redis 7 service container. Without the variable the tests
are skipped so the unit suite needs no Redis.
"""

import json
import os
import threading
import time
import unittest

from django.test import SimpleTestCase, override_settings

from apps import events

REDIS_TEST_URL = os.environ.get("REDIS_TEST_URL", "").strip()


def _wait_for(predicate, timeout=8.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


@unittest.skipUnless(
    REDIS_TEST_URL, "Set REDIS_TEST_URL to run the Redis integration tests."
)
class RedisEventTransportTests(SimpleTestCase):
    def setUp(self):
        events._reset_for_tests()

    def tearDown(self):
        events._reset_for_tests()

    def _start_waiter(self, topic):
        result = {}
        done = threading.Event()

        def waiter():
            result["version"] = events.wait_for_change(
                topic, events.current_version(topic), 10.0
            )
            done.set()

        thread = threading.Thread(target=waiter)
        thread.start()
        self.assertTrue(
            _wait_for(lambda: events.transport_status()["listener_connected"]),
            "listener did not connect to Redis",
        )
        return thread, done, result

    def test_real_redis_pubsub_wakes_waiter(self):
        import redis

        topic = "redis-integration:1"
        with override_settings(EVENTS_REDIS_URL=REDIS_TEST_URL):
            probe = redis.Redis.from_url(REDIS_TEST_URL, socket_timeout=2.0)
            self.addCleanup(probe.close)
            probe_pubsub = probe.pubsub(ignore_subscribe_messages=True)
            self.addCleanup(probe_pubsub.close)
            probe_pubsub.subscribe(events.CHANNEL_PREFIX + topic)
            probe_pubsub.get_message(timeout=1.0)

            thread, done, result = self._start_waiter(topic)
            publish = time.monotonic()
            events.notify(topic)
            self.assertTrue(done.wait(3.0), "waiter did not wake from Redis publish")
            self.assertLess(time.monotonic() - publish, 2.0)
            thread.join(2.0)
            # The local notify bumps once; our own Redis echo must not bump again.
            self.assertEqual(result["version"], 1)
            message = probe_pubsub.get_message(timeout=2.0)
            self.assertIsNotNone(message)
            payload = json.loads(message["data"].decode("utf-8"))
            self.assertEqual(payload["origin"], events.origin_id())
            self.assertEqual(payload["topic"], topic)
            time.sleep(0.3)
            self.assertEqual(events.current_version(topic), 1)
            status = events.transport_status()
            self.assertTrue(status["configured"])
            self.assertFalse(status["degraded"])
            self.assertTrue(status["realtime_wakes"])

    def test_publish_from_another_origin_wakes_local_waiter(self):
        import redis

        topic = "redis-integration:remote"
        with override_settings(EVENTS_REDIS_URL=REDIS_TEST_URL):
            client = redis.Redis.from_url(REDIS_TEST_URL, socket_timeout=2.0)
            self.addCleanup(client.close)
            thread, done, result = self._start_waiter(topic)
            payload = json.dumps({"origin": "another-process", "topic": topic})
            client.publish(events.CHANNEL_PREFIX + topic, payload)
            self.assertTrue(
                done.wait(3.0), "waiter did not wake from another origin's publish"
            )
            thread.join(2.0)
            self.assertEqual(result["version"], 1)
            self.assertEqual(events.current_version(topic), 1)

    def test_listener_reconnects_after_connection_drop(self):
        import redis

        topic = "redis-integration:reconnect"
        with override_settings(EVENTS_REDIS_URL=REDIS_TEST_URL):
            thread, done, _ = self._start_waiter(topic)
            events.notify(topic)
            self.assertTrue(done.wait(3.0))
            thread.join(2.0)

            admin = redis.Redis.from_url(REDIS_TEST_URL, socket_timeout=2.0)
            self.addCleanup(admin.close)
            admin.execute_command("CLIENT", "KILL", "TYPE", "pubsub", "SKIPME", "yes")

            self.assertTrue(
                _wait_for(lambda: not events.transport_status()["listener_connected"]),
                "listener kept reporting connected after the drop",
            )
            self.assertTrue(
                _wait_for(lambda: events.transport_status()["listener_connected"]),
                "listener did not reconnect",
            )

            current = events.current_version(topic)
            done.clear()
            second = {}

            def waiter():
                second["version"] = events.wait_for_change(topic, current, 10.0)
                done.set()

            second_thread = threading.Thread(target=waiter)
            second_thread.start()
            time.sleep(0.2)
            events.notify(topic)
            self.assertTrue(done.wait(3.0), "waiter did not wake after reconnect")
            second_thread.join(2.0)
            # The local bump wakes the waiter; the Redis echo is skipped.
            self.assertEqual(second["version"], current + 1)

    def test_notify_publishes_on_real_redis_channel(self):
        import redis

        topic = "redis-integration:publish"
        with override_settings(EVENTS_REDIS_URL=REDIS_TEST_URL):
            client = redis.Redis.from_url(REDIS_TEST_URL, socket_timeout=2.0)
            self.addCleanup(client.close)
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            self.addCleanup(pubsub.close)
            pubsub.subscribe(events.CHANNEL_PREFIX + topic)
            pubsub.get_message(timeout=1.0)
            events.notify(topic)
            message = pubsub.get_message(timeout=2.0)
            self.assertIsNotNone(message)
            payload = json.loads(message["data"].decode("utf-8"))
            self.assertEqual(payload, {"origin": events.origin_id(), "topic": topic})
