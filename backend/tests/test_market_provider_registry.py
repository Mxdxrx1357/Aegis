"""Tests for the market data provider registry and capability-driven failover.

No test touches the network: adapters are fake transports or small in-memory
fakes that declare capabilities the same way the shipped adapters do.
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.markets.adapters import (
    BinanceSpotAdapter,
    KrakenSpotAdapter,
    MarketDataProviderError,
    ProviderCapabilities,
    ProviderNotSupportedError,
    StooqDailyAdapter,
    YahooFinanceAdapter,
    create_adapter,
    get_provider,
    providers_for,
    register_provider,
    registered_providers,
    secondary_providers,
    select_provider,
)
from apps.markets.adapters import registry
from apps.markets.adapters.registry import (
    adapter_capabilities,
    adapter_supports,
    unregister_provider,
)
from apps.markets.ingestion import (
    CandleRecord,
    MarketDataAdapter,
    floor_to_timeframe,
)
from apps.markets.models import Candle, Instrument
from apps.markets.quality import _default_repair_adapter
from apps.markets.tasks import (
    cross_check_market_data,
    monitor_and_repair_market_data,
    sync_binance_candles,
    sync_equities_candles,
    sync_tracked_binance_candles,
    sync_tracked_equities_candles,
)

CRYPTO_CAPS = ProviderCapabilities(
    markets=frozenset({Instrument.Market.CRYPTO}),
    timeframes=frozenset({"1h", "1d"}),
)
EQUITY_CAPS = ProviderCapabilities(
    markets=frozenset({Instrument.Market.EQUITY}),
    timeframes=frozenset({"1d"}),
)
FOREX_CAPS = ProviderCapabilities(
    markets=frozenset({Instrument.Market.FOREX}),
    timeframes=frozenset({"1h", "1d"}),
)


def utc(year, month, day, hour=0, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)


def make_instrument(**overrides) -> Instrument:
    data = {
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "market": Instrument.Market.CRYPTO,
        "exchange": "BINANCE",
        "base_currency": "BTC",
        "quote_currency": "USDT",
    }
    data.update(overrides)
    return Instrument.objects.create(**data)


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


class CapabilityFake:
    """Adapter fake that declares capabilities like a shipped adapter."""

    def __init__(
        self,
        provider_name,
        capabilities,
        *,
        records_by_timeframe=None,
        errors=None,
    ):
        self.provider_name = provider_name
        self.capabilities = capabilities
        self.records_by_timeframe = records_by_timeframe or {}
        self.errors = errors or {}
        self.calls: list[tuple[str, str, datetime, datetime]] = []

    def fetch_candles(self, *, instrument, timeframe, start, end):
        self.calls.append((instrument.symbol, timeframe, start, end))
        error = self.errors.get((instrument.symbol, timeframe))
        if error is not None:
            raise error
        return list(self.records_by_timeframe.get(timeframe, []))


class BareFake:
    """Adapter fake with no provider_name or capabilities (legacy style)."""

    def __init__(self, records_by_timeframe=None, errors=None):
        self.records_by_timeframe = records_by_timeframe or {}
        self.errors = errors or {}
        self.calls = []

    def fetch_candles(self, *, instrument, timeframe, start, end):
        self.calls.append((instrument.symbol, timeframe, start, end))
        error = self.errors.get(instrument.symbol)
        if error is not None:
            raise error
        return list(self.records_by_timeframe.get(timeframe, []))


class ForexAdapter:
    provider_name = "fake_forex"
    capabilities = FOREX_CAPS

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def fetch_candles(self, *, instrument, timeframe, start, end):
        return []


class ForexBackupAdapter(ForexAdapter):
    provider_name = "fake_forex_backup"
    supports_failover = True


class ForexPrimaryAdapter(ForexAdapter):
    provider_name = "fake_forex_primary"


class RegistryShippedProviderTests(TestCase):
    def test_builtin_providers_are_registered_under_their_provider_name(self):
        names = [spec.name for spec in registered_providers()]
        self.assertEqual(set(names), {"binance", "kraken", "stooq", "yahoo"})
        for spec in registered_providers():
            self.assertEqual(spec.name, spec.adapter_class.provider_name)
            self.assertIs(get_provider(spec.name), spec)

    def test_created_adapters_satisfy_the_market_data_adapter_protocol(self):
        for spec in registered_providers():
            adapter = create_adapter(
                spec.name, transport=lambda url: [] if spec.name != "stooq" else ""
            )
            self.assertIsInstance(adapter, MarketDataAdapter)
            self.assertIsInstance(adapter, spec.adapter_class)
            self.assertEqual(adapter.provider_name, spec.name)
            self.assertIsInstance(adapter_capabilities(adapter), ProviderCapabilities)

    def test_shipped_capabilities(self):
        binance = get_provider("binance")
        self.assertTrue(binance.capabilities.supports(market="CRYPTO", timeframe="1h"))
        self.assertTrue(binance.capabilities.supports(market="CRYPTO", exchange="binance"))
        self.assertFalse(binance.capabilities.supports(market="CRYPTO", exchange="KRAKEN"))
        self.assertFalse(binance.capabilities.supports(market="EQUITY", timeframe="1d"))
        self.assertFalse(binance.failover)

        kraken = get_provider("kraken")
        self.assertTrue(kraken.failover)
        self.assertIs(kraken.adapter_class, KrakenSpotAdapter)
        self.assertFalse(kraken.capabilities.supports(market="CRYPTO", timeframe="1mo"))
        self.assertTrue(kraken.capabilities.supports(market="CRYPTO", timeframe="1w"))
        self.assertTrue(kraken.capabilities.supports(market="CRYPTO", exchange="BINANCE"))

        stooq = get_provider("stooq")
        self.assertIs(stooq.adapter_class, StooqDailyAdapter)
        for market in ("EQUITY", "ETF", "INDEX"):
            self.assertTrue(stooq.capabilities.supports(market=market, timeframe="1d"))
        self.assertFalse(stooq.capabilities.supports(market="EQUITY", timeframe="1h"))
        self.assertFalse(stooq.capabilities.supports(market="CRYPTO", timeframe="1d"))
        self.assertTrue(stooq.failover)

        yahoo = get_provider("yahoo")
        self.assertIs(yahoo.adapter_class, YahooFinanceAdapter)
        self.assertTrue(yahoo.failover)
        for market in ("EQUITY", "ETF", "INDEX"):
            for timeframe in ("1d", "1w", "1mo"):
                self.assertTrue(yahoo.capabilities.supports(market=market, timeframe=timeframe))
        self.assertFalse(yahoo.capabilities.supports(market="EQUITY", timeframe="1h"))
        self.assertFalse(yahoo.capabilities.supports(market="CRYPTO", timeframe="1d"))

    def test_capability_matching_normalises_market_and_exchange_case(self):
        capabilities = get_provider("binance").capabilities
        self.assertTrue(
            capabilities.supports(market="crypto", timeframe="1h", exchange="binance")
        )
        # Timeframes stay exact: month is 1mo, not 1M.
        self.assertFalse(capabilities.supports(market="CRYPTO", timeframe="1M"))

    def test_providers_for_filters_by_market_timeframe_and_exchange(self):
        self.assertEqual(
            [s.name for s in providers_for(market="CRYPTO", timeframe="1h")],
            ["binance", "kraken"],
        )
        self.assertEqual(
            [s.name for s in providers_for(market="CRYPTO", timeframe="1mo")],
            ["binance"],
        )
        self.assertEqual(
            [s.name for s in providers_for(market="EQUITY", timeframe="1d")],
            ["yahoo", "stooq"],
        )
        self.assertEqual(providers_for(market="EQUITY", timeframe="1h"), [])
        self.assertEqual(providers_for(market="FOREX", timeframe="1h"), [])
        self.assertEqual(
            [
                s.name
                for s in providers_for(
                    market="CRYPTO", timeframe="1h", exchange="KRAKEN"
                )
            ],
            ["kraken"],
        )

    def test_select_provider_prefers_priority_and_honours_exclude(self):
        self.assertEqual(
            select_provider(market="CRYPTO", timeframe="1h").name, "binance"
        )
        self.assertEqual(
            select_provider(
                market="CRYPTO", timeframe="1h", exclude=["binance"]
            ).name,
            "kraken",
        )
        self.assertEqual(
            select_provider(
                market="CRYPTO", timeframe="1h", exchange="KRAKEN"
            ).name,
            "kraken",
        )
        with self.assertRaises(ProviderNotSupportedError):
            select_provider(market="EQUITY", timeframe="1h")
        with self.assertRaises(ProviderNotSupportedError):
            select_provider(market="FOREX", timeframe="1h")

    def test_unknown_provider_name_raises_provider_not_supported(self):
        for name in ("", "missing", "  "):
            with self.assertRaises(ProviderNotSupportedError):
                get_provider(name)
            with self.assertRaises(ProviderNotSupportedError):
                create_adapter(name)
        self.assertTrue(issubclass(ProviderNotSupportedError, ValueError))

    def test_secondary_providers_excludes_primary_and_respects_opt_in(self):
        self.assertEqual(
            [s.name for s in secondary_providers("binance", market="CRYPTO")],
            ["kraken"],
        )
        # Binance does not opt in to failover, so a Kraken primary has none.
        self.assertEqual(secondary_providers("kraken", market="CRYPTO"), [])
        self.assertEqual(
            [
                s.name
                for s in secondary_providers(
                    "kraken", market="CRYPTO", failover_only=False
                )
            ],
            ["binance"],
        )
        self.assertEqual(
            [
                s.name
                for s in secondary_providers(
                    "binance", market="CRYPTO", timeframe="1mo"
                )
            ],
            [],
        )
        self.assertEqual(
            [
                s.name
                for s in secondary_providers(
                    "yahoo", market="EQUITY", timeframe="1d"
                )
            ],
            ["stooq"],
        )
        self.assertEqual(
            [
                s.name
                for s in secondary_providers(
                    "stooq", market="EQUITY", timeframe="1d"
                )
            ],
            ["yahoo"],
        )


class RegistryRegistrationTests(TestCase):
    def tearDown(self):
        for name in ("fake_forex", "fake_forex_backup", "fake_forex_primary"):
            unregister_provider(name)

    def test_register_provider_makes_a_new_market_selectable(self):
        self.assertEqual(providers_for(market="FOREX", timeframe="1h"), [])

        spec = register_provider(ForexAdapter, priority=15)

        self.assertEqual(spec.name, "fake_forex")
        self.assertEqual(spec.priority, 15)
        self.assertFalse(spec.failover)
        self.assertEqual(
            [s.name for s in providers_for(market="FOREX", timeframe="1h")],
            ["fake_forex"],
        )
        self.assertEqual(
            select_provider(market="FOREX", timeframe="1d").name, "fake_forex"
        )
        adapter = create_adapter("fake_forex", base_url="https://forex.test")
        self.assertIsInstance(adapter, ForexAdapter)
        self.assertEqual(adapter.kwargs, {"base_url": "https://forex.test"})
        self.assertEqual(
            spec.describe()["capabilities"]["markets"], ["FOREX"]
        )

        with self.assertRaises(ProviderNotSupportedError):
            register_provider(ForexAdapter)

    def test_register_provider_uses_priority_and_failover_opt_in(self):
        register_provider(ForexPrimaryAdapter, priority=10)
        register_provider(ForexBackupAdapter, priority=20)
        self.assertEqual(
            [s.name for s in providers_for(market="FOREX", timeframe="1h")],
            ["fake_forex_primary", "fake_forex_backup"],
        )
        self.assertTrue(get_provider("fake_forex_backup").failover)
        self.assertEqual(
            [
                s.name
                for s in secondary_providers(
                    "fake_forex_primary", market="FOREX", timeframe="1h"
                )
            ],
            ["fake_forex_backup"],
        )
        # A non-failover provider can still be selected or excluded explicitly.
        self.assertEqual(
            [
                s.name
                for s in secondary_providers(
                    "fake_forex_backup",
                    market="FOREX",
                    timeframe="1h",
                    failover_only=False,
                )
            ],
            ["fake_forex_primary"],
        )

    def test_register_provider_validates_name_and_capabilities(self):
        class NoName:
            provider_name = ""

        class NoCapabilities:
            provider_name = "no_caps_provider"

        with self.assertRaises(ProviderNotSupportedError):
            register_provider(NoName)
        with self.assertRaises(ProviderNotSupportedError):
            register_provider(NoCapabilities)
        self.assertNotIn("no_caps_provider", registry.PROVIDERS)

    def test_adapter_capabilities_falls_back_to_registry_and_unknown_is_unrestricted(self):
        class NamedOnly:
            provider_name = "kraken"

        named = NamedOnly()
        self.assertIs(adapter_capabilities(named), get_provider("kraken").capabilities)
        self.assertTrue(
            adapter_supports(named, market="CRYPTO", timeframe="1h")
        )
        self.assertFalse(
            adapter_supports(named, market="CRYPTO", timeframe="1mo")
        )

        class Unknown:
            pass

        unknown = Unknown()
        self.assertIsNone(adapter_capabilities(unknown))
        self.assertTrue(adapter_supports(unknown, market="FOREX", timeframe="1h"))


class CapabilityDrivenSyncTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()
        self.now = utc(2025, 3, 10, 12, 34)
        self.lookback = timedelta(days=2)

    def sync(self, adapter, **overrides):
        options = {
            "adapter": adapter,
            "now": self.now,
            "timeframes": ["1h", "1d"],
            "lookback": self.lookback,
        }
        options.update(overrides)
        return sync_tracked_binance_candles(**options)

    def test_unsupported_timeframe_is_routed_to_a_capable_fallback(self):
        primary = CapabilityFake(
            "custom_primary",
            ProviderCapabilities(
                markets=frozenset({Instrument.Market.CRYPTO}),
                timeframes=frozenset({"1h"}),
            ),
            records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))]},
        )
        fallback = CapabilityFake(
            "custom_backup",
            CRYPTO_CAPS,
            records_by_timeframe={"1d": [make_record(utc(2025, 3, 10))]},
        )

        summary = self.sync(primary, fallback_adapters=[fallback])

        self.assertEqual(summary["failed"], [])
        self.assertEqual(summary["fallback_used"], 1)
        self.assertEqual(summary["inserted"], 2)
        self.assertEqual([call[1] for call in primary.calls], ["1h"])
        self.assertEqual([call[1] for call in fallback.calls], ["1d"])
        self.assertEqual(
            set(Candle.objects.values_list("source", flat=True)),
            {"custom_primary", "custom_backup"},
        )

    def test_capability_mismatch_raises_fallback_even_when_primary_is_called(self):
        primary = CapabilityFake(
            "custom_primary",
            CRYPTO_CAPS,
            errors={
                ("BTCUSDT", "1h"): ProviderNotSupportedError(
                    "Primary cannot serve 1h."
                ),
            },
            records_by_timeframe={"1d": [make_record(utc(2025, 3, 10))]},
        )
        fallback = CapabilityFake(
            "custom_backup",
            CRYPTO_CAPS,
            records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))]},
            errors={},
        )

        summary = self.sync(primary, fallback_adapter=fallback)

        self.assertEqual(summary["failed"], [])
        self.assertEqual(summary["fallback_used"], 1)
        self.assertEqual(summary["inserted"], 2)
        self.assertEqual(
            set(Candle.objects.values_list("timeframe", "source")),
            {("1h", "custom_backup"), ("1d", "custom_primary")},
        )

    def test_request_with_no_capable_provider_is_reported_without_any_call(self):
        primary = CapabilityFake(
            "custom_primary",
            ProviderCapabilities(
                markets=frozenset({Instrument.Market.CRYPTO}),
                timeframes=frozenset({"1h"}),
            ),
        )
        fallback = CapabilityFake(
            "custom_backup",
            ProviderCapabilities(
                markets=frozenset({Instrument.Market.CRYPTO}),
                timeframes=frozenset({"1h"}),
            ),
        )

        summary = self.sync(primary, fallback_adapters=[fallback], timeframes=["1mo"])

        self.assertEqual(summary["inserted"], 0)
        self.assertEqual(summary["fallback_used"], 0)
        self.assertEqual(len(summary["failed"]), 1)
        self.assertIn("No market data provider supports", summary["failed"][0]["error"])
        self.assertEqual(primary.calls, [])
        self.assertEqual(fallback.calls, [])

    def test_multiple_fallbacks_are_tried_in_order_until_one_succeeds(self):
        primary = CapabilityFake(
            "custom_primary",
            CRYPTO_CAPS,
            errors={("BTCUSDT", "1h"): MarketDataProviderError("primary down")},
        )
        first = CapabilityFake(
            "custom_backup_a",
            CRYPTO_CAPS,
            errors={("BTCUSDT", "1h"): MarketDataProviderError("backup a down")},
        )
        second = CapabilityFake(
            "custom_backup_b",
            CRYPTO_CAPS,
            records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))]},
        )

        summary = self.sync(
            primary,
            fallback_adapters=[first, second],
            timeframes=["1h"],
        )

        self.assertEqual(summary["failed"], [])
        self.assertEqual(summary["fallback_used"], 1)
        self.assertEqual(summary["inserted"], 1)
        self.assertEqual(len(primary.calls), 1)
        self.assertEqual(len(first.calls), 1)
        self.assertEqual(len(second.calls), 1)
        self.assertEqual(Candle.objects.get().source, "custom_backup_b")

    def test_all_providers_failing_reports_each_error(self):
        primary = CapabilityFake(
            "custom_primary",
            CRYPTO_CAPS,
            errors={("BTCUSDT", "1h"): MarketDataProviderError("primary down")},
        )
        first = CapabilityFake(
            "custom_backup_a",
            CRYPTO_CAPS,
            errors={("BTCUSDT", "1h"): MarketDataProviderError("backup a down")},
        )
        second = CapabilityFake(
            "custom_backup_b",
            CRYPTO_CAPS,
            errors={("BTCUSDT", "1h"): MarketDataProviderError("backup b down")},
        )

        summary = self.sync(
            primary, fallback_adapters=[first, second], timeframes=["1h"]
        )

        self.assertEqual(summary["fallback_used"], 0)
        self.assertEqual(summary["inserted"], 0)
        error = summary["failed"][0]["error"]
        self.assertIn("primary down", error)
        self.assertIn("fallback failed: backup a down", error)
        self.assertIn("fallback failed: backup b down", error)

    def test_primary_repeated_as_fallback_is_only_called_once(self):
        primary = CapabilityFake(
            "custom_primary",
            CRYPTO_CAPS,
            errors={("BTCUSDT", "1h"): MarketDataProviderError("primary down")},
        )
        fallback = CapabilityFake(
            "custom_backup",
            CRYPTO_CAPS,
            records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))]},
        )

        summary = self.sync(
            primary,
            fallback_adapters=[primary, fallback],
            timeframes=["1h"],
        )

        self.assertEqual(summary["fallback_used"], 1)
        self.assertEqual(len(primary.calls), 1)
        self.assertEqual(len(fallback.calls), 1)

    def test_adapters_without_capabilities_are_still_attempted(self):
        adapter = BareFake(
            records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))]}
        )

        summary = self.sync(adapter, timeframes=["1h", "1mo"])

        self.assertEqual(summary["inserted"], 1)
        self.assertEqual(summary["failed"], [])
        self.assertEqual([call[1] for call in adapter.calls], ["1h", "1mo"])

    def test_equities_sync_supports_capability_checked_fallbacks(self):
        equity = make_instrument(
            symbol="AAPL",
            name="Apple Inc.",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )
        primary = CapabilityFake(
            "custom_eq_primary",
            EQUITY_CAPS,
            errors={("AAPL", "1d"): MarketDataProviderError("primary down")},
        )
        fallback = CapabilityFake(
            "custom_eq_backup",
            EQUITY_CAPS,
            records_by_timeframe={"1d": [make_record(utc(2025, 3, 10))]},
        )

        summary = sync_tracked_equities_candles(
            adapter=primary,
            fallback_adapters=[fallback],
            now=self.now,
            timeframes=["1d"],
            lookback=self.lookback,
        )

        self.assertEqual(summary["failed"], [])
        self.assertEqual(summary["fallback_used"], 1)
        self.assertEqual(summary["inserted"], 1)
        self.assertEqual(
            Candle.objects.get(instrument=equity).source, "custom_eq_backup"
        )


class RegistryDrivenTaskTests(TestCase):
    def tearDown(self):
        for name in (
            "custom_crypto_primary",
            "custom_crypto_backup",
            "custom_eq_primary",
            "custom_eq_backup",
        ):
            unregister_provider(name)

    def test_sync_binance_candles_uses_configured_primary_and_builtin_failover(self):
        with override_settings(
            MARKET_DATA_CRYPTO_PROVIDER="kraken",
            MARKET_DATA_FALLBACK_ENABLED=True,
        ):
            adapter = BareFake()
            with patch(
                "apps.markets.tasks.create_adapter", return_value=adapter
            ) as create:
                sync_binance_candles()

        # Kraken is the configured primary; Binance did not opt in to failover,
        # so no failover adapter is built.
        create.assert_called_once_with("kraken")

    @override_settings(MARKET_DATA_SYNC_TIMEFRAMES=["1h"])
    def test_registered_crypto_failover_provider_is_used_by_scheduled_task(self):
        register_provider(
            type(
                "CryptoBackup",
                (),
                {
                    "provider_name": "custom_crypto_backup",
                    "capabilities": CRYPTO_CAPS,
                    "supports_failover": True,
                },
            ),
            priority=15,
        )
        make_instrument()
        now = timezone.now()
        record = make_record(floor_to_timeframe(now, "1h"))
        primary = CapabilityFake(
            "custom_crypto_primary",
            CRYPTO_CAPS,
            errors={("BTCUSDT", "1h"): MarketDataProviderError("primary down")},
        )
        backup = CapabilityFake(
            "custom_crypto_backup",
            CRYPTO_CAPS,
            records_by_timeframe={"1h": [record]},
        )
        kraken = CapabilityFake("kraken", CRYPTO_CAPS)
        mapping = {
            "custom_crypto_primary": primary,
            "custom_crypto_backup": backup,
            "kraken": kraken,
        }

        with override_settings(
            MARKET_DATA_CRYPTO_PROVIDER="custom_crypto_primary",
            MARKET_DATA_FALLBACK_ENABLED=True,
        ), patch(
            "apps.markets.tasks.create_adapter",
            side_effect=lambda name, **kwargs: mapping[name],
        ) as create:
            summary = sync_binance_candles()

        self.assertEqual(
            [call.args[0] for call in create.call_args_list],
            ["custom_crypto_primary", "custom_crypto_backup", "kraken"],
        )
        self.assertEqual(summary["fallback_used"], 1)
        self.assertEqual(summary["inserted"], 1)
        self.assertEqual(len(backup.calls), 1)
        self.assertEqual(kraken.calls, [])

    @override_settings(MARKET_DATA_SYNC_TIMEFRAMES=["1d"])
    def test_registered_equities_failover_provider_is_used_by_scheduled_task(self):
        register_provider(
            type(
                "EquitiesBackup",
                (),
                {
                    "provider_name": "custom_eq_backup",
                    "capabilities": EQUITY_CAPS,
                    "supports_failover": True,
                },
            ),
            priority=20,
        )
        make_instrument(
            symbol="AAPL",
            name="Apple Inc.",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )
        now = timezone.now()
        record = make_record(floor_to_timeframe(now, "1d"))
        primary = CapabilityFake(
            "custom_eq_primary",
            EQUITY_CAPS,
            errors={("AAPL", "1d"): MarketDataProviderError("primary down")},
        )
        backup = CapabilityFake(
            "custom_eq_backup",
            EQUITY_CAPS,
            records_by_timeframe={"1d": [record]},
        )
        # The built-in Yahoo provider is also a capable failover, so it is
        # tried before the custom backup and fails over like any other.
        yahoo = CapabilityFake(
            "yahoo",
            EQUITY_CAPS,
            errors={("AAPL", "1d"): MarketDataProviderError("yahoo down")},
        )
        stooq = CapabilityFake("stooq", EQUITY_CAPS)
        mapping = {
            "custom_eq_primary": primary,
            "yahoo": yahoo,
            "custom_eq_backup": backup,
            "stooq": stooq,
        }

        with override_settings(
            MARKET_DATA_EQUITIES_PROVIDER="custom_eq_primary",
            MARKET_DATA_FALLBACK_ENABLED=True,
        ), patch(
            "apps.markets.tasks.create_adapter",
            side_effect=lambda name, **kwargs: mapping[name],
        ) as create:
            summary = sync_equities_candles()

        self.assertEqual(
            [call.args[0] for call in create.call_args_list],
            ["custom_eq_primary", "yahoo", "custom_eq_backup", "stooq"],
        )
        self.assertEqual(summary["fallback_used"], 1)
        self.assertEqual(summary["inserted"], 1)

    @override_settings(MARKET_DATA_FALLBACK_ENABLED=False)
    def test_fallback_can_be_disabled_for_both_scheduled_syncs(self):
        with patch("apps.markets.tasks.create_adapter", return_value=BareFake()) as create:
            sync_binance_candles()
        create.assert_called_once_with("binance")
        with patch("apps.markets.tasks.create_adapter", return_value=BareFake()) as create:
            sync_equities_candles()
        create.assert_called_once_with("yahoo")

    def test_monitor_and_repair_market_data_uses_registry_repair_adapters(self):
        with patch(
            "apps.markets.tasks.monitor_market_quality", return_value=3
        ) as monitor:
            result = monitor_and_repair_market_data()
        self.assertEqual(result, {"checked": 3})
        monitor.assert_called_once()
        self.assertIsNone(monitor.call_args.kwargs["adapter"])
        self.assertTrue(monitor.call_args.kwargs["repair"])

        with override_settings(MARKET_DATA_REPAIR_ENABLED=False), patch(
            "apps.markets.tasks.monitor_market_quality", return_value=0
        ) as monitor:
            monitor_and_repair_market_data()
        self.assertFalse(monitor.call_args.kwargs["repair"])

    def test_cross_check_uses_secondary_capable_provider_and_skips_unsupported_timeframes(self):
        instrument = make_instrument()
        for timeframe in ("1h", "1mo"):
            Candle.objects.create(
                instrument=instrument,
                timeframe=timeframe,
                timestamp=utc(2025, 3, 10),
                open=Decimal("100"),
                high=Decimal("110"),
                low=Decimal("95"),
                close=Decimal("105"),
                volume=Decimal("12.5"),
                source="binance",
            )
        adapter = CapabilityFake("kraken", CRYPTO_CAPS)

        with patch(
            "apps.markets.tasks.create_adapter", return_value=adapter
        ) as create, patch(
            "apps.markets.tasks.cross_check_provider", return_value=0
        ) as cross_check:
            result = cross_check_market_data()

        create.assert_called_once_with("kraken")
        self.assertEqual(result, {"checked": 1, "mismatches": 0})
        self.assertEqual(cross_check.call_count, 1)
        args = cross_check.call_args.args
        self.assertEqual(args[0], instrument)
        self.assertEqual(args[1], "1h")
        self.assertIs(args[2], adapter)

    def test_default_repair_adapter_chooses_by_capabilities(self):
        binance = make_instrument()
        self.assertIsInstance(
            _default_repair_adapter(binance, "1h"), BinanceSpotAdapter
        )
        spot = make_instrument(
            symbol="ETHUSDT", name="Ether", exchange="KRAKEN", base_currency="ETH"
        )
        self.assertIsInstance(
            _default_repair_adapter(spot, "1h"), KrakenSpotAdapter
        )
        equity = make_instrument(
            symbol="AAPL",
            name="Apple Inc.",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )
        self.assertIsInstance(
            _default_repair_adapter(equity, "1d"), YahooFinanceAdapter
        )
        # Equities providers have no hourly bars; nobody serves equity 1h repairs.
        with self.assertRaises(RuntimeError):
            _default_repair_adapter(equity, "1h")
        forex = make_instrument(
            symbol="EURUSD",
            name="Euro / US Dollar",
            market=Instrument.Market.FOREX,
            exchange="FX",
            base_currency="EUR",
            quote_currency="USD",
        )
        with self.assertRaises(RuntimeError):
            _default_repair_adapter(forex, "1h")