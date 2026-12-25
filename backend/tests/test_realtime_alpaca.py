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