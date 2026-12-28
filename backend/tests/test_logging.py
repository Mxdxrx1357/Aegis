"""Structured logging tests (M7 / Phase 10 application logs)."""

import json
import logging
import sys

from django.conf import settings
from django.test import TestCase

from config.logging_utils import JsonFormatter, log_format_from_env
from config.middleware import RequestIdLogFilter, request_id_var


def make_record(message="Hello world", args=(), level=logging.INFO, exc_info=None):
    return logging.LogRecord(
        name="apps.example",
        level=level,
        pathname=__file__,
        lineno=42,
        msg=message,
        args=args,
        exc_info=exc_info,
    )


class LogFormatSettingTests(TestCase):
    def test_env_defaults_to_plain_and_accepts_json(self):
        self.assertEqual(log_format_from_env({}), "plain")
        self.assertEqual(log_format_from_env({"AEGIS_LOG_FORMAT": ""}), "plain")
        self.assertEqual(log_format_from_env({"AEGIS_LOG_FORMAT": "plain"}), "plain")
        self.assertEqual(log_format_from_env({"AEGIS_LOG_FORMAT": "json"}), "json")
        self.assertEqual(log_format_from_env({"AEGIS_LOG_FORMAT": " JSON "}), "json")

    def test_unknown_values_fall_back_to_plain(self):
        for value in ("xml", "yaml", "jsonl", "1"):
            with self.subTest(value=value):
                self.assertEqual(
                    log_format_from_env({"AEGIS_LOG_FORMAT": value}), "plain"
                )

    def test_settings_wire_both_formatters_and_pick_from_env(self):
        formatters = settings.LOGGING["formatters"]
        self.assertIn("plain", formatters)
        self.assertEqual(
            formatters["json"]["()"], "config.logging_utils.JsonFormatter"
        )
        handler = settings.LOGGING["handlers"]["console"]
        self.assertEqual(handler["formatter"], log_format_from_env())
        self.assertEqual(handler["filters"], ["request_id"])
        self.assertEqual(
            settings.LOGGING["root"]["handlers"], ["console"]
        )


class JsonFormatterTests(TestCase):
    def test_record_is_one_json_object_with_fixed_fields(self):
        record = make_record("Hello %s", ("world",))
        record.request_id = "req-123"
        output = JsonFormatter().format(record)
        self.assertNotIn("\n", output)
        payload = json.loads(output)
        self.assertEqual(
            set(payload), {"timestamp", "level", "logger", "message", "request_id"}
        )
        self.assertEqual(payload["level"], "INFO")
        self.assertEqual(payload["logger"], "apps.example")
        self.assertEqual(payload["message"], "Hello world")
        self.assertEqual(payload["request_id"], "req-123")
        self.assertTrue(payload["timestamp"].endswith("+00:00"))

    def test_multiline_message_stays_on_one_line(self):
        output = JsonFormatter().format(make_record("first\nsecond"))
        self.assertNotIn("\n", output)
        payload = json.loads(output)
        self.assertEqual(payload["message"], "first\nsecond")

    def test_missing_request_id_is_empty_string(self):
        payload = json.loads(JsonFormatter().format(make_record()))
        self.assertEqual(payload["request_id"], "")

    def test_exception_is_included_as_formatted_traceback(self):
        try:
            raise ValueError("boom")
        except ValueError:
            record = make_record("Failed to sync", exc_info=sys.exc_info())
        output = JsonFormatter().format(record)
        self.assertNotIn("\n", output)
        payload = json.loads(output)
        self.assertEqual(payload["message"], "Failed to sync")
        self.assertIn("ValueError: boom", payload["exception"])
        self.assertIn("Traceback", payload["exception"])

    def test_stack_info_is_included_when_present(self):
        record = make_record()
        record.stack_info = "Stack (most recent call last):"
        payload = json.loads(JsonFormatter().format(record))
        self.assertEqual(payload["stack_info"], "Stack (most recent call last):")

    def test_request_id_filter_feeds_the_formatter(self):
        token = request_id_var.set("req-from-request")
        try:
            record = make_record()
            RequestIdLogFilter().filter(record)
            payload = json.loads(JsonFormatter().format(record))
        finally:
            request_id_var.reset(token)
        self.assertEqual(payload["request_id"], "req-from-request")
