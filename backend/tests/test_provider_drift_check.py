"""Tests for the scheduled market data provider drift self-check."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings

from apps.markets import provider_health
from apps.markets.adapters import (
    MarketDataProviderError,
    ProviderCapabilities,
    get_provider,
    register_provider,
)
from apps.markets.adapters.registry import ProviderSpec, unregister_provider
from apps.markets.ingestion import CandleRecord
from apps.markets.models import Candle, Instrument
from apps.markets.provider_health import (
    SOURCE_TYPE,
    check_provider_contracts,
    probe_provider,
    probe_request,
    probe_window,
    validate_provider_records,
)
from apps.markets.tasks import check_market_providers
from apps.accounts.models import User
from apps.workspaces.models import Alert, Workspace
from apps.workspaces.services import create_workspace
from config.celery import app as celery_app


def utc(year, month, day, hour=0, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)


def make_record(timestamp, **overrides) -> CandleRecord:
    data = {
        "timestamp": timestamp,
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("95"),
        "close": Decimal("105"),
        "volume": Decimal("12.5"),
    }
    data.update(overrides)
    return CandleRecord(**data)


class ProbeFake:
    """In-memory adapter used to exercise the probe without a network."""

    def __init__(self, provider_name, mode="ok"):
        self.provider_name = provider_name
        self.mode = mode
        self.calls = []

    def fetch_candles(self, *, instrument, timeframe, start, end):
        self.calls.append((instrument, timeframe, start, end))
        if self.mode == "error":
            raise MarketDataProviderError("Provider API returned HTTP 503.")
        if self.mode == "unexpected":
            raise RuntimeError("boom")
        if self.mode == "empty":
            return []
        step = provider_health.STEP[timeframe]
        rows = []
        timestamp = start
        while timestamp <= end:
            rows.append(make_record(timestamp))
            timestamp += step
        if self.mode == "drift":
            return list(reversed(rows)) + [make_record(end + step)]
        return rows


class ValidateProviderRecordsTests(TestCase):
    def setUp(self):
        self.start = utc(2025, 3, 10, 10)
        self.end = utc(2025, 3, 10, 12)

    def validate(self, records, timeframe="1h"):
        return validate_provider_records(
            records, timeframe=timeframe, start=self.start, end=self.end
        )

    def test_valid_records_pass(self):
        rows = [
            make_record(utc(2025, 3, 10, 10)),
            make_record(utc(2025, 3, 10, 11)),
            make_record(utc(2025, 3, 10, 12)),
        ]
        self.assertEqual(self.validate(rows), [])

    def test_non_list_and_empty_answers_are_reported(self):
        self.assertIn("not a list", self.validate({"404": "not found"})[0])
        self.assertIn("No candles were returned", self.validate([])[0])

    def test_row_outside_window_and_wrong_type_are_reported(self):
        rows = [
            make_record(utc(2025, 3, 10, 9)),
            "not a record",
        ]
        problems = self.validate(rows)
        self.assertTrue(any("outside the requested window" in item for item in problems))
        self.assertTrue(any("not a CandleRecord" in item for item in problems))

    def test_timezone_misalignment_and_order_are_reported(self):
        naive = make_record(datetime(2025, 3, 10, 10))
        offset = make_record(
            datetime(2025, 3, 10, 12, tzinfo=dt_timezone(timedelta(hours=2)))
        )
        misaligned = make_record(utc(2025, 3, 10, 10, 30))
        self.assertTrue(
            any("not timezone-aware UTC" in item for item in self.validate([naive]))
        )
        self.assertTrue(
            any("not timezone-aware UTC" in item for item in self.validate([offset]))
        )
        self.assertTrue(
            any("not aligned to 1h" in item for item in self.validate([misaligned]))
        )

        unsorted = self.validate(
            [
                make_record(utc(2025, 3, 10, 12)),
                make_record(utc(2025, 3, 10, 10)),
            ]
        )
        self.assertTrue(
            any("not strictly after the previous row" in item for item in unsorted)
        )
        duplicate = self.validate(
            [
                make_record(utc(2025, 3, 10, 10)),
                make_record(utc(2025, 3, 10, 10)),
            ]
        )
        self.assertTrue(
            any("not strictly after the previous row" in item for item in duplicate)
        )

    def test_invalid_ohlc_record_is_reported(self):
        bad = make_record(utc(2025, 3, 10, 10), high=Decimal("101"))
        problems = self.validate([bad])
        self.assertTrue(
            any("high must be at least open and close" in item for item in problems)
        )


class ProbeRequestTests(TestCase):
    def test_shipped_probe_requests(self):
        binance, timeframe, config = probe_request(get_provider("binance"))
        self.assertEqual(binance.symbol, "BTCUSDT")
        self.assertEqual(binance.market, Instrument.Market.CRYPTO)
        self.assertEqual(binance.exchange, "BINANCE")
        self.assertEqual(timeframe, "1h")
        self.assertEqual(config["market"], "CRYPTO")
        self.assertTrue(binance._state.adding)

        kraken, timeframe, _ = probe_request(get_provider("kraken"))
        self.assertEqual(kraken.symbol, "BTCUSDT")
        self.assertEqual(kraken.exchange, "KRAKEN")
        self.assertEqual(timeframe, "1h")

        stooq, timeframe, _ = probe_request(get_provider("stooq"))
        self.assertEqual(stooq.symbol, "AAPL")
        self.assertEqual(stooq.market, Instrument.Market.EQUITY)
        self.assertEqual(stooq.exchange, "NASDAQ")
        self.assertEqual(timeframe, "1d")

        yahoo, timeframe, _ = probe_request(get_provider("yahoo"))
        self.assertEqual(yahoo.symbol, "AAPL")
        self.assertEqual(yahoo.market, Instrument.Market.EQUITY)
        self.assertEqual(yahoo.exchange, "NASDAQ")
        self.assertEqual(timeframe, "1d")

    def test_custom_provider_probe_is_built_from_capabilities(self):
        def spec(markets, timeframes, exchanges=None):
            return ProviderSpec(
                name="custom_probe",
                adapter_class=object,
                capabilities=ProviderCapabilities(
                    markets=frozenset(markets),
                    timeframes=frozenset(timeframes),
                    exchanges=None if exchanges is None else frozenset(exchanges),
                ),
                priority=50,
                failover=False,
            )

        forex, timeframe, _ = probe_request(spec({"FOREX"}, {"1h", "1d"}))
        self.assertEqual(forex.symbol, "EURUSD")
        self.assertEqual(forex.market, Instrument.Market.FOREX)
        self.assertEqual(timeframe, "1h")

        lse, timeframe, _ = probe_request(
            spec({"EQUITY"}, {"1d"}, exchanges={"LSE"})
        )
        self.assertEqual(lse.symbol, "AAPL")
        self.assertEqual(lse.exchange, "LSE")
        self.assertEqual(timeframe, "1d")

        four_hour, timeframe, _ = probe_request(spec({"CRYPTO"}, {"4h"}))
        self.assertEqual(timeframe, "4h")

    def test_probe_window_covers_the_last_closed_bars(self):
        self.assertEqual(
            probe_window("1h", utc(2025, 3, 10, 12, 34)),
            (utc(2025, 3, 10, 10), utc(2025, 3, 10, 12)),
        )
        self.assertEqual(
            probe_window("1d", utc(2025, 3, 10, 12, 34)),
            (utc(2025, 3, 8), utc(2025, 3, 10)),
        )


class ProbeProviderTests(TestCase):
    def setUp(self):
        self.now = utc(2025, 3, 10, 12, 34)

    def test_clean_provider_passes_without_writing_to_the_database(self):
        for name, symbol, exchange, timeframe in (
            ("binance", "BTCUSDT", "BINANCE", "1h"),
            ("kraken", "BTCUSDT", "KRAKEN", "1h"),
            ("stooq", "AAPL", "NASDAQ", "1d"),
            ("yahoo", "AAPL", "NASDAQ", "1d"),
        ):
            with self.subTest(provider=name):
                fake = ProbeFake(name)
                result = probe_provider(
                    get_provider(name), now=self.now, adapter=fake
                )
                self.assertEqual(result["status"], "ok", result)
                self.assertEqual(result["provider"], name)
                self.assertEqual(result["instrument"], symbol)
                self.assertEqual(result["exchange"], exchange)
                self.assertEqual(result["timeframe"], timeframe)
                self.assertEqual(result["rows"], 3)
                self.assertEqual(result["problems"], [])
                self.assertEqual(result["window_end"], utc(2025, 3, 10).isoformat() if timeframe == "1d" else utc(2025, 3, 10, 12).isoformat())
                instrument, called_timeframe, start, end = fake.calls[0]
                self.assertEqual(instrument.symbol, symbol)
                self.assertEqual(called_timeframe, timeframe)
                self.assertEqual((start, end), probe_window(timeframe, self.now))
        self.assertEqual(Candle.objects.count(), 0)
        self.assertEqual(Instrument.objects.count(), 0)

    def test_contract_violations_are_reported_as_drift(self):
        result = probe_provider(
            get_provider("binance"),
            now=self.now,
            adapter=ProbeFake("binance", "drift"),
        )
        self.assertEqual(result["status"], "drift")
        self.assertEqual(result["rows"], 4)
        joined = " | ".join(result["problems"])
        self.assertIn("outside the requested window", joined)
        self.assertIn("not strictly after the previous row", joined)

    def test_empty_answer_is_drift(self):
        result = probe_provider(
            get_provider("stooq"),
            now=self.now,
            adapter=ProbeFake("stooq", "empty"),
        )
        self.assertEqual(result["status"], "drift")
        self.assertEqual(result["rows"], 0)
        self.assertIn("No candles were returned", result["problems"][0])

    def test_provider_errors_and_unexpected_exceptions_are_failures(self):
        for mode, needle in (
            ("error", "MarketDataProviderError: Provider API returned HTTP 503."),
            ("unexpected", "RuntimeError: boom"),
        ):
            with self.subTest(mode=mode):
                result = probe_provider(
                    get_provider("kraken"),
                    now=self.now,
                    adapter=ProbeFake("kraken", mode),
                )
                self.assertEqual(result["status"], "error")
                self.assertEqual(result["problems"], [needle])

    def test_wrong_or_missing_provider_name_is_drift(self):
        wrong = probe_provider(
            get_provider("kraken"),
            now=self.now,
            adapter=ProbeFake("impostor"),
        )
        self.assertEqual(wrong["status"], "drift")
        self.assertIn("labels rows as 'impostor' instead of 'kraken'", wrong["problems"][0])
        self.assertEqual(wrong["rows"], 0)

        missing = probe_provider(
            get_provider("kraken"),
            now=self.now,
            adapter=ProbeFake(""),
        )
        self.assertEqual(missing["status"], "drift")
        self.assertIn("does not declare a provider_name", missing["problems"][0])

    def test_adapter_construction_failure_is_reported(self):
        with patch.object(
            provider_health.registry,
            "create_adapter",
            side_effect=RuntimeError("missing config"),
        ):
            result = probe_provider(get_provider("binance"), now=self.now)
        self.assertEqual(result["status"], "error")
        self.assertIn("Could not build the adapter", result["problems"][0])


class ProviderContractAlertTests(TestCase):
    def setUp(self):
        self.now = utc(2025, 3, 10, 12, 34)
        self.ws1 = create_workspace(
            name="Drift Desk One", owner=User.objects.create_user(email="drift1@example.com")
        )
        self.ws2 = create_workspace(
            name="Drift Desk Two", owner=User.objects.create_user(email="drift2@example.com")
        )
        self.inactive = create_workspace(
            name="Drift Desk Closed",
            owner=User.objects.create_user(email="drift3@example.com"),
        )
        Workspace.objects.filter(pk=self.inactive.pk).update(is_active=False)

    def open_alerts(self, workspace):
        return Alert.objects.filter(
            workspace=workspace,
            kind=Alert.Kind.SERVICE_HEALTH,
            source_type=SOURCE_TYPE,
            is_resolved=False,
        )

    def test_failing_providers_raise_one_alert_per_active_workspace(self):
        adapters = {
            "binance": ProbeFake("binance"),
            "kraken": ProbeFake("kraken", "drift"),
            "stooq": ProbeFake("stooq", "error"),
        }

        summary = check_provider_contracts(now=self.now, adapters=adapters)

        self.assertEqual(summary["checked"], 3)
        self.assertEqual(summary["failed"], 2)
        statuses = {item["provider"]: item["status"] for item in summary["providers"]}
        self.assertEqual(statuses, {"binance": "ok", "kraken": "drift", "stooq": "error"})
        for workspace in (self.ws1, self.ws2):
            alerts = list(self.open_alerts(workspace))
            self.assertEqual(len(alerts), 2)
            by_source = {alert.source_id: alert for alert in alerts}
            self.assertEqual(set(by_source), {"kraken", "stooq"})
            self.assertIn("kraken", by_source["kraken"].summary)
            self.assertIn("drift on BTCUSDT 1h", by_source["kraken"].detail)
            self.assertIn("outside the requested window", by_source["kraken"].detail)
            self.assertIn("error on AAPL 1d", by_source["stooq"].detail)
            self.assertIn("HTTP 503", by_source["stooq"].detail)
        self.assertEqual(
            Alert.objects.filter(workspace=self.inactive).count(), 0
        )

    def test_repeated_failure_refreshes_alert_and_success_resolves_it(self):
        drifting = {"kraken": ProbeFake("kraken", "drift")}
        check_provider_contracts(now=self.now, adapters=drifting)
        alert = self.open_alerts(self.ws1).get()
        original_pk = alert.pk

        check_provider_contracts(now=self.now, adapters=drifting)
        alerts = list(self.open_alerts(self.ws1))
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].pk, original_pk)
        self.assertEqual(len(self.open_alerts(self.ws2)), 1)

        clean = {"kraken": ProbeFake("kraken")}
        summary = check_provider_contracts(now=self.now, adapters=clean)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(self.open_alerts(self.ws1).count(), 0)
        self.assertEqual(self.open_alerts(self.ws2).count(), 0)
        resolved = Alert.objects.get(pk=original_pk)
        self.assertTrue(resolved.is_resolved)
        self.assertIsNotNone(resolved.resolved_at)

        # A later failure opens a fresh alert.
        check_provider_contracts(now=self.now, adapters=drifting)
        self.assertEqual(self.open_alerts(self.ws1).count(), 1)
        self.assertNotEqual(self.open_alerts(self.ws1).get().pk, original_pk)

    def test_only_supplied_adapters_are_checked_when_mapping_is_given(self):
        summary = check_provider_contracts(
            now=self.now, adapters={"binance": ProbeFake("binance")}
        )
        self.assertEqual(summary["checked"], 1)
        self.assertEqual(summary["failed"], 0)

    def test_custom_registered_provider_is_probed_from_capabilities(self):
        class ChecksCustomAdapter(ProbeFake):
            provider_name = "checks_custom"
            capabilities = ProviderCapabilities(
                markets=frozenset({Instrument.Market.FOREX}),
                timeframes=frozenset({"1h", "1d"}),
            )

            def __init__(self, **kwargs):
                super().__init__("checks_custom", "drift")

        register_provider(ChecksCustomAdapter, priority=60)
        try:
            summary = check_provider_contracts(
                now=self.now, adapters={"checks_custom": ChecksCustomAdapter()}
            )
        finally:
            unregister_provider("checks_custom")

        self.assertEqual(summary["checked"], 1)
        item = summary["providers"][0]
        self.assertEqual(item["provider"], "checks_custom")
        self.assertEqual(item["market"], "FOREX")
        self.assertEqual(item["instrument"], "EURUSD")
        self.assertEqual(item["timeframe"], "1h")
        self.assertEqual(item["status"], "drift")
        self.assertEqual(
            self.open_alerts(self.ws1).get().source_id, "checks_custom"
        )

    def test_task_runs_checks_through_registry_and_respects_setting(self):
        mapping = {
            "binance": ProbeFake("binance"),
            "kraken": ProbeFake("kraken"),
            "stooq": ProbeFake("stooq"),
            "yahoo": ProbeFake("yahoo"),
        }
        with patch.object(
            provider_health.registry,
            "create_adapter",
            side_effect=lambda name, **kwargs: mapping[name],
        ) as create:
            summary = check_market_providers()

        self.assertEqual(
            sorted(call.args[0] for call in create.call_args_list),
            ["binance", "kraken", "stooq", "yahoo"],
        )
        self.assertEqual(summary["checked"], 4)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(self.open_alerts(self.ws1).count(), 0)

        with override_settings(MARKET_DATA_PROVIDER_CHECK_ENABLED=False), patch(
            "apps.markets.tasks.check_provider_contracts"
        ) as checker:
            disabled = check_market_providers()
        self.assertEqual(disabled, {"checked": 0, "failed": 0, "providers": []})
        checker.assert_not_called()

    def test_task_is_registered_and_scheduled_every_six_hours(self):
        entry = settings.CELERY_BEAT_SCHEDULE["check-market-providers"]
        self.assertEqual(entry["task"], check_market_providers.name)
        self.assertEqual(entry["schedule"], 6 * 60 * 60)
        self.assertIn(check_market_providers.name, celery_app.tasks)