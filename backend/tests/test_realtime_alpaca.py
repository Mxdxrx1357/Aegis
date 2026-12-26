"""Tests for the Alpaca real-time price stream helpers."""

from decimal import Decimal

from django.test import TestCase

from apps.markets.realtime_alpaca import (
    clear_cache,
    get_cached_price,
    parse_trade_message,
    update_price,
)


class RealtimeAlpacaTests(TestCase):
    def setUp(self):
        clear_cache()

    def tearDown(self):
        clear_cache()

    def test_update_and_get_cached_price(self):
        update_price("aapl", "123.45")
        self.assertEqual(get_cached_price("AAPL"), Decimal("123.45"))
        self.assertIsNone(get_cached_price("MSFT"))

    def test_clear_cache(self):
        update_price("AAPL", "10")
        clear_cache()
        self.assertIsNone(get_cached_price("AAPL"))

    def test_parse_trade_message_list(self):
        raw = '[{"T":"t","S":"AAPL","p":"100.5"},{"T":"t","S":"MSFT","p":200}]'
        result = parse_trade_message(raw)
        self.assertEqual(result, [("AAPL", Decimal("100.5")), ("MSFT", Decimal("200"))])

    def test_parse_trade_message_ignores_non_trades(self):
        raw = '[{"T":"q","S":"AAPL","bp":"100"},{"T":"t","S":"AAPL","p":"101"}]'
        result = parse_trade_message(raw)
        self.assertEqual(result, [("AAPL", Decimal("101"))])

    def test_parse_trade_message_handles_bad_input(self):
        self.assertEqual(parse_trade_message("not json"), [])
        self.assertEqual(parse_trade_message(None), [])
        self.assertEqual(parse_trade_message(123), [])

    def test_update_price_rejects_bad_values(self):
        update_price("AAPL", "not-a-number")
        self.assertIsNone(get_cached_price("AAPL"))
        update_price("", "10")
        self.assertIsNone(get_cached_price(""))

import asyncio
import json

from apps.markets.realtime_alpaca import run_alpaca_price_stream


class FakeAlpacaConnection:
    def __init__(self, messages):
        self._messages = list(messages)
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def send(self, data):
        self.sent.append(data)

    async def recv(self):
        if self._messages:
            return self._messages.pop(0)
        raise ConnectionError("closed")


class RealtimeAlpacaStreamTests:
    pass


def test_stream_supervisor_updates_cache():
    clear_cache()
    trade_msg = json.dumps([{"T": "t", "S": "AAPL", "p": "123.45"}])
    auth_msg = json.dumps([{"T": "success", "msg": "authenticated"}])
    sub_msg = json.dumps([{"T": "success", "msg": "subscribed"}])

    def fake_connect(url, **kwargs):
        conn = FakeAlpacaConnection([auth_msg, sub_msg, trade_msg])
        # recv returns auth, sub, trade, then raises
        return conn

    # The supervisor expects auth response on first recv; our fake returns auth_msg first.
    connections = asyncio.run(
        run_alpaca_price_stream(
            api_key="key",
            api_secret="secret",
            symbols=["AAPL"],
            base_url="wss://stream.example.test",
            reconnect_seconds=0.01,
            max_connections=1,
            connect=fake_connect,
        )
    )
    assert connections == 1
    assert get_cached_price("AAPL") == Decimal("123.45")


class MarketPriceStreamTests(TestCase):
    def setUp(self):
        from apps import events

        from apps.markets.realtime_alpaca import clear_cache

        clear_cache()
        events._reset_for_tests()

    def tearDown(self):
        from apps import events

        from apps.markets.realtime_alpaca import clear_cache

        clear_cache()
        events._reset_for_tests()

    def test_update_price_wakes_market_topic(self):
        from apps import events

        before = events.current_version("market:prices")
        update_price("AAPL", "10")
        self.assertEqual(events.current_version("market:prices"), before + 1)

    def test_price_snapshot_lists_symbols(self):
        from apps.markets.stream import price_snapshot

        update_price("AAPL", "10")
        payload = price_snapshot(["AAPL", "MSFT"])
        self.assertEqual(
            payload,
            {
                "prices": [
                    {"symbol": "AAPL", "price": "10"},
                    {"symbol": "MSFT", "price": None},
                ]
            },
        )

    def test_market_price_events_yields_snapshot(self):
        from apps.markets.stream import market_price_events

        update_price("AAPL", "10")
        stream = market_price_events(["AAPL"], max_events=1)
        chunk = next(stream)
        self.assertIn("event: snapshot", chunk)
        self.assertIn('"price": "10"', chunk)
        stream.close()
