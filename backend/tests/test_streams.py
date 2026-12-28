import threading
import time
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps import events
from apps.brokers.notifications import broker_topic, notify_broker_changed
from apps.brokers.stream import broker_stream_events
from apps.sse import snapshot_events


class SnapshotStreamTests(SimpleTestCase):
    def setUp(self):
        events._reset_for_tests()

    def tearDown(self):
        events._reset_for_tests()

    @override_settings(EVENTS_REDIS_URL="memory://")
    def test_notify_wakes_stream_before_poll_interval(self):
        payload = {"n": 0}
        stream = snapshot_events(
            "test:topic",
            lambda: payload,
            poll_interval=30.0,
            heartbeat_every=1000.0,
        )
        first = next(stream)
        self.assertIn('"n": 0', first)

        def change():
            time.sleep(0.1)
            payload["n"] = 1
            events.notify("test:topic")

        thread = threading.Thread(target=change)
        thread.start()
        started = time.monotonic()
        second = next(stream)
        self.assertLess(time.monotonic() - started, 5.0)
        self.assertIn('"n": 1', second)
        thread.join(2.0)
        stream.close()

    def test_broker_stream_uses_connection_topic(self):
        connection = mock.Mock(pk="abc")
        with mock.patch(
            "apps.brokers.stream.snapshot_events", return_value=iter(["chunk"])
        ) as mocked:
            self.assertEqual(
                list(broker_stream_events(connection, max_events=1)), ["chunk"]
            )
        self.assertEqual(mocked.call_args.args[0], "broker:abc")

    def test_notify_broker_changed_bumps_broker_topic(self):
        before = events.current_version(broker_topic("xyz"))
        notify_broker_changed("xyz")
        self.assertEqual(events.current_version("broker:xyz"), before + 1)
