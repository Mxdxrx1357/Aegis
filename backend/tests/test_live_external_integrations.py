"""Opt-in live checks against real provider endpoints.

Run from ``backend/`` with:

    AEGIS_TEST_LIVE_PROVIDERS=1 python manage.py test tests.test_live_external_integrations

The test contacts the real Microsoft and Google OpenID Connect discovery and
JWKS endpoints and the real Alpaca and Binance APIs. It never places orders.
When real broker credential environment variables are set, it also verifies
those accounts:

- ``AEGIS_TEST_ALPACA_API_KEY`` and ``AEGIS_TEST_ALPACA_API_SECRET``
  (optional ``AEGIS_TEST_ALPACA_MODE``, default ``paper``)
- ``AEGIS_TEST_BINANCE_API_KEY`` and ``AEGIS_TEST_BINANCE_API_SECRET``
- ``AEGIS_TEST_IBKR_BASE_URL``, ``AEGIS_TEST_IBKR_ACCOUNT_ID`` and optional
  ``AEGIS_TEST_IBKR_TOKEN``
- ``AEGIS_TEST_MT5_BASE_URL`` and optional ``AEGIS_TEST_MT5_TOKEN``
"""

import json
import os
import unittest
import urllib.request
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase

from apps.accounts.services import _fetch_oidc_discovery, build_sso_authorize_url
from apps.brokers.adapters import (
    AlpacaBrokerAdapter,
    BinanceBrokerAdapter,
    BrokerError,
    InteractiveBrokersAdapter,
    MT5BridgeAdapter,
)
from apps.brokers.models import BrokerConnection
from apps.workspaces.models import WorkspaceSSOSettings
from apps.workspaces.services import create_workspace


@unittest.skipUnless(
    os.environ.get("AEGIS_TEST_LIVE_PROVIDERS") == "1",
    "Set AEGIS_TEST_LIVE_PROVIDERS=1 to run live provider checks.",
)
class LiveExternalProviderTests(TestCase):
    def setUp(self):
        self.owner = self._user()

    def _user(self):
        from apps.accounts.models import User

        return User.objects.create_user(email="live-provider@example.com")

    def test_microsoft_discovery_jwks_and_authorize_url(self):
        issuer_url = "https://login.microsoftonline.com/common/v2.0"
        discovery = _fetch_oidc_discovery(issuer_url)
        self.assertIn("login.microsoftonline.com", discovery["issuer"])
        self.assertTrue(discovery["authorization_endpoint"].startswith("https://"))
        self.assertTrue(discovery["token_endpoint"].startswith("https://"))
        self.assertTrue(discovery["jwks_uri"].startswith("https://"))
        with urllib.request.urlopen(discovery["jwks_uri"], timeout=15) as response:
            jwks = json.loads(response.read().decode("utf-8"))
        rsa_keys = [key for key in jwks.get("keys", []) if key.get("kty") == "RSA"]
        self.assertTrue(rsa_keys)
        self.assertTrue(all(key.get("n") and key.get("e") for key in rsa_keys))

        workspace = create_workspace(name="Live SSO", owner=self.owner)
        WorkspaceSSOSettings.objects.create(
            workspace=workspace,
            provider="microsoft",
            domain="example.com",
            client_id="live-test-client-id",
            tenant_id="common",
        )
        result = build_sso_authorize_url(
            workspace=workspace,
            redirect_uri="http://127.0.0.1:3000/sso/callback",
        )
        parsed = urlsplit(result["authorize_url"])
        self.assertEqual(parsed.hostname, "login.microsoftonline.com")
        query = parse_qs(parsed.query)
        self.assertEqual(query["client_id"], ["live-test-client-id"])
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["state"], [result["state"]])

    def test_google_oidc_discovery_and_jwks(self):
        discovery = _fetch_oidc_discovery("https://accounts.google.com")
        self.assertIn("accounts.google.com", discovery["issuer"])
        self.assertTrue(discovery["jwks_uri"].startswith("https://"))
        with urllib.request.urlopen(discovery["jwks_uri"], timeout=15) as response:
            jwks = json.loads(response.read().decode("utf-8"))
        rsa_keys = [key for key in jwks.get("keys", []) if key.get("kty") == "RSA"]
        self.assertTrue(rsa_keys)

    def test_binance_public_endpoint_is_reachable(self):
        with urllib.request.urlopen(
            "https://api.binance.com/api/v3/time", timeout=15
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertIsInstance(payload.get("serverTime"), int)

    def test_broker_auth_errors_come_from_real_servers(self):
        alpaca = AlpacaBrokerAdapter(
            BrokerConnection(provider="alpaca", mode="paper"),
            {"api_key": "invalid-key", "api_secret": "invalid-secret"},
        )
        with self.assertRaises(BrokerError) as raised:
            alpaca.verify()
        message = str(raised.exception)
        self.assertIn("Alpaca returned", message)
        self.assertTrue("401" in message or "403" in message, message)

        binance = BinanceBrokerAdapter(
            BrokerConnection(provider="binance", mode="paper"),
            {"api_key": "invalid-key", "api_secret": "invalid-secret"},
        )
        with self.assertRaises(BrokerError) as raised:
            binance.verify()
        message = str(raised.exception)
        self.assertIn("Binance returned", message)
        self.assertNotIn("Cannot reach", message)

    def test_configured_live_broker_credentials(self):
        checked = []

        alpaca_key = os.environ.get("AEGIS_TEST_ALPACA_API_KEY", "").strip()
        alpaca_secret = os.environ.get("AEGIS_TEST_ALPACA_API_SECRET", "").strip()
        if alpaca_key and alpaca_secret:
            mode = os.environ.get("AEGIS_TEST_ALPACA_MODE", "paper").strip() or "paper"
            adapter = AlpacaBrokerAdapter(
                BrokerConnection(provider="alpaca", mode=mode),
                {"api_key": alpaca_key, "api_secret": alpaca_secret},
            )
            result = adapter.verify()
            self.assertTrue(result["ok"])
            checked.append("alpaca")

        binance_key = os.environ.get("AEGIS_TEST_BINANCE_API_KEY", "").strip()
        binance_secret = os.environ.get("AEGIS_TEST_BINANCE_API_SECRET", "").strip()
        if binance_key and binance_secret:
            adapter = BinanceBrokerAdapter(
                BrokerConnection(provider="binance", mode="live"),
                {"api_key": binance_key, "api_secret": binance_secret},
            )
            result = adapter.verify()
            self.assertTrue(result["ok"])
            checked.append("binance")

        ibkr_base = os.environ.get("AEGIS_TEST_IBKR_BASE_URL", "").strip()
        ibkr_account = os.environ.get("AEGIS_TEST_IBKR_ACCOUNT_ID", "").strip()
        if ibkr_base and ibkr_account:
            adapter = InteractiveBrokersAdapter(
                BrokerConnection(provider="interactive_brokers", mode="paper", base_url=ibkr_base),
                {
                    "account_id": ibkr_account,
                    "token": os.environ.get("AEGIS_TEST_IBKR_TOKEN", ""),
                    "base_url": ibkr_base,
                },
            )
            result = adapter.verify()
            self.assertTrue(result["ok"])
            checked.append("interactive_brokers")

        mt5_base = os.environ.get("AEGIS_TEST_MT5_BASE_URL", "").strip()
        if mt5_base:
            adapter = MT5BridgeAdapter(
                BrokerConnection(provider="mt5_bridge", mode="paper", base_url=mt5_base),
                {
                    "base_url": mt5_base,
                    "token": os.environ.get("AEGIS_TEST_MT5_TOKEN", ""),
                },
            )
            result = adapter.verify()
            self.assertTrue(result["ok"])
            checked.append("mt5_bridge")

        if not checked:
            self.skipTest(
                "No AEGIS_TEST_* broker credential variables are set. "
                "Public endpoint and auth-error checks still ran in the other tests."
            )
        self.assertTrue(checked)
