"""Opt-in live smoke tests for the market data provider registry.

These tests call the real public endpoints of every registered provider
(Binance, Kraken, Yahoo Finance, Stooq) and validate the answer against the adapter
contract through ``probe_provider``. They need outbound network access, so
they are skipped unless ``AEGIS_TEST_LIVE_PROVIDERS`` is set. Run them from
the backend directory:

    AEGIS_TEST_LIVE_PROVIDERS=1 python manage.py test tests.test_live_provider_smoke

Set ``AEGIS_TEST_LIVE_PROVIDERS`` to a comma-separated list of provider names
(for example ``binance,kraken``) to probe a subset. ``AEGIS_TEST_LIVE_PROVIDER_TIMEOUT``
sets the per-request timeout in seconds (default 10). The probe writes nothing
to the database.
"""

import os
import time
import unittest

from django.test import SimpleTestCase
from django.utils import timezone

from apps.markets.adapters import registry
from apps.markets.provider_health import probe_provider

# A wider window than the scheduled drift check so daily providers return
# rows on Mondays and after market holidays. Still only a few bars.
LIVE_WINDOW_BARS = 12
REQUEST_TIMEOUT = float(os.environ.get("AEGIS_TEST_LIVE_PROVIDER_TIMEOUT", "10"))


def requested_providers() -> list[str]:
    """Provider names selected by ``AEGIS_TEST_LIVE_PROVIDERS`` (empty = off)."""
    raw = (os.environ.get("AEGIS_TEST_LIVE_PROVIDERS") or "").strip().lower()
    if not raw or raw in ("0", "false", "no", "off"):
        return []
    if raw in ("1", "true", "yes", "on", "all"):
        return [spec.name for spec in registry.registered_providers()]
    return [item.strip() for item in raw.split(",") if item.strip()]


LIVE_PROVIDERS = requested_providers()


@unittest.skipUnless(
    LIVE_PROVIDERS,
    "Set AEGIS_TEST_LIVE_PROVIDERS=1 (or a comma-separated list of provider "
    "names) to run the live provider smoke tests.",
)
class LiveProviderSmokeTests(SimpleTestCase):
    def test_every_selected_provider_serves_a_valid_live_window(self):
        specs = {spec.name: spec for spec in registry.registered_providers()}
        unknown = [name for name in LIVE_PROVIDERS if name not in specs]
        self.assertEqual(
            unknown,
            [],
            f"Unknown provider name(s) in AEGIS_TEST_LIVE_PROVIDERS: {unknown}.",
        )

        for name in LIVE_PROVIDERS:
            spec = specs[name]
            with self.subTest(provider=name):
                adapter = registry.create_adapter(name, timeout=REQUEST_TIMEOUT)
                result = probe_provider(
                    spec,
                    now=timezone.now(),
                    adapter=adapter,
                    window_bars=LIVE_WINDOW_BARS,
                )
                if result["status"] != "ok":
                    # One retry absorbs a transient network or rate-limit blip.
                    time.sleep(1)
                    result = probe_provider(
                        spec,
                        now=timezone.now(),
                        adapter=registry.create_adapter(name, timeout=REQUEST_TIMEOUT),
                        window_bars=LIVE_WINDOW_BARS,
                    )
                self.assertEqual(
                    result["status"],
                    "ok",
                    f"{name} live probe failed for {result['instrument']} "
                    f"{result['timeframe']}: {result['problems']}",
                )
                self.assertEqual(result["problems"], [])
                self.assertGreater(result["rows"], 0)
                self.assertEqual(result["provider"], name)