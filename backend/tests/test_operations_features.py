"""Tests for token expiry controls, quality triage and rebalance simulation."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument, MarketQualityIncident
from apps.markets.quality import record_quality_result
from apps.paper_trading.services import create_account, place_order
from apps.workspaces.models import Membership
from apps.workspaces.services import (
    add_member,
    create_api_token,
    create_workspace,
    resolve_api_token,
    update_portfolio_limits,
)

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


class BaseCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.client = APIClient()


class ApiTokenExpiryTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.member)

    def create_url(self):
        return f"/api/v1/workspaces/{self.workspace.id}/api-tokens/"

    def test_expiry_must_be_in_the_future(self):
        past = (timezone.now() - timedelta(hours=1)).isoformat()
        response = self.client.post(
            self.create_url(),
            {"name": "Old", "scopes": ["read"], "expires_at": past},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expires_at", response.data)
        future = (timezone.now() + timedelta(days=7)).isoformat()
        created = self.client.post(
            self.create_url(),
            {"name": "Timed", "scopes": ["read"], "expires_at": future},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["status"], "active")
        self.assertIsNotNone(created.data["expires_at"])

    def test_update_and_clear_expiry_permissions_and_revoked_tokens(self):
        token, _raw = create_api_token(
            workspace=self.workspace, name="Reader", actor=self.owner
        )
        update_url = f"{self.create_url()}{token.id}/"
        new_expiry = (timezone.now() + timedelta(days=30)).isoformat()
        updated = self.client.patch(
            update_url, {"expires_at": new_expiry}, format="json"
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data["status"], "active")
        token.refresh_from_db()
        self.assertIsNotNone(token.expires_at)
        cleared = self.client.patch(update_url, {"expires_at": None}, format="json")
        self.assertEqual(cleared.status_code, status.HTTP_200_OK)
        self.assertIsNone(cleared.data["expires_at"])
        bad = self.client.patch(
            update_url,
            {"expires_at": (timezone.now() - timedelta(minutes=1)).isoformat()},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        viewer = APIClient()
        viewer.force_authenticate(user=self.viewer)
        denied = viewer.patch(
            update_url, {"expires_at": new_expiry}, format="json"
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self.client.post(f"{self.create_url()}{token.id}/revoke/")
        revoked = self.client.patch(
            update_url, {"expires_at": new_expiry}, format="json"
        )
        self.assertEqual(revoked.status_code, status.HTTP_400_BAD_REQUEST)

    def test_operations_list_shows_status_and_last_used(self):
        token, raw = create_api_token(
            workspace=self.workspace, name="Reader", actor=self.owner
        )
        bearer = APIClient()
        bearer.get(
            f"/api/v1/workspaces/{self.workspace.id}/alerts/",
            HTTP_AUTHORIZATION=f"Bearer {raw}",
        )
        listed = self.client.get(self.create_url())
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        row = next(item for item in listed.data if item["id"] == str(token.id))
        self.assertEqual(row["status"], "active")
        self.assertIsNotNone(row["last_used_at"])
        token.expires_at = timezone.now() - timedelta(minutes=1)
        token.save(update_fields=["expires_at"])
        self.assertIsNone(resolve_api_token(raw))
        expired = self.client.get(self.create_url())
        row = next(item for item in expired.data if item["id"] == str(token.id))
        self.assertEqual(row["status"], "expired")


class QualityTriageTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=START,
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        self.incident = MarketQualityIncident.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            reason=MarketQualityIncident.Reason.MISSING_DATA,
            summary="BTCUSDT 1h: no candles are stored.",
        )
        self.client.force_authenticate(user=self.member)

    def url(self, incident, action):
        return f"/api/v1/instruments/quality/incidents/{incident.id}/{action}/"

    def test_close_incident_with_note(self):
        response = self.client.post(
            self.url(self.incident, "resolve"),
            {"note": "Provider backfilled the gap."},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "resolved")
        self.assertIsNotNone(response.data["resolved_at"])
        self.assertEqual(response.data["triage_note"], "Provider backfilled the gap.")
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, MarketQualityIncident.Status.RESOLVED)

    def test_mute_incident_suppresses_new_duplicate_until_expiry(self):
        response = self.client.post(
            self.url(self.incident, "mute"), {"minutes": 120}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "muted")
        self.assertEqual(response.data["muted_by_email"], "member@example.com")
        self.assertIsNotNone(response.data["muted_until"])
        self.incident.refresh_from_db()
        muted_until = self.incident.muted_until
        result = {
            "status": "error",
            "timeframe": "1h",
            "symbol": "BTCUSDT",
            "warnings": ["no candles"],
            "candle_count": 0,
        }
        record_quality_result(
            self.instrument, "1h", result, now=muted_until - timedelta(minutes=1)
        )
        self.assertEqual(MarketQualityIncident.objects.count(), 1)
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, MarketQualityIncident.Status.MUTED)
        record_quality_result(
            self.instrument, "1h", result, now=muted_until + timedelta(minutes=1)
        )
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, MarketQualityIncident.Status.OPEN)
        self.assertIsNone(self.incident.muted_until)

    def test_mute_validation_and_filter(self):
        bad = self.client.post(
            self.url(self.incident, "mute"), {"minutes": 0}, format="json"
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.client.post(self.url(self.incident, "mute"), {"minutes": 30}, format="json")
        muted = self.client.get("/api/v1/instruments/quality/incidents/?status=muted")
        self.assertEqual(muted.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in muted.data], [str(self.incident.id)])
        missing = self.client.post(
            "/api/v1/instruments/quality/incidents/00000000-0000-0000-0000-000000000000/resolve/"
        )
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)


class RebalanceSimulationTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=START,
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Account A",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0"),
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("4"),
        )
        self.client.force_authenticate(user=self.member)

    def url(self):
        return f"/api/v1/workspaces/{self.workspace.id}/paper/portfolio/simulate/"

    def test_simulation_reports_breaches_and_places_no_orders(self):
        update_portfolio_limits(
            workspace=self.workspace,
            limits={
                "max_gross_exposure": Decimal("500"),
                "max_instrument_exposure": Decimal("900"),
            },
        )
        response = self.client.post(
            self.url(),
            {
                "targets": [
                    {
                        "instrument_id": str(self.instrument.id),
                        "target_weight": "0.9",
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data
        self.assertEqual(data["current"]["gross"], "400.0000000000")
        self.assertEqual(data["simulated"]["gross"], "90000.0000000000")
        self.assertEqual(data["trades"][0]["side"], "buy")
        self.assertEqual(data["trades"][0]["delta_quantity"], "896.000000000000")
        self.assertFalse(data["within_limits"])
        codes = {item["code"] for item in data["breaches"]}
        self.assertEqual(codes, {"portfolio_gross", "portfolio_instrument"})
        self.assertEqual(self.account.orders.filter(status="filled").count(), 1)
        reduced = self.client.post(
            self.url(),
            {
                "targets": [
                    {
                        "instrument_id": str(self.instrument.id),
                        "target_weight": "0.001",
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(reduced.status_code, status.HTTP_200_OK)
        self.assertTrue(reduced.data["within_limits"])
        self.assertEqual(reduced.data["trades"][0]["side"], "sell")
        self.assertEqual(reduced.data["simulated"]["gross"], "100.0000000000")

    def test_simulation_validation_and_permissions(self):
        too_much = self.client.post(
            self.url(),
            {
                "targets": [
                    {
                        "instrument_id": str(self.instrument.id),
                        "target_weight": "0.7",
                    },
                    {
                        "instrument_id": str(self.instrument.id),
                        "target_weight": "0.5",
                    },
                ]
            },
            format="json",
        )
        self.assertEqual(too_much.status_code, status.HTTP_400_BAD_REQUEST)
        self.client.force_authenticate(user=self.viewer)
        viewer = self.client.post(
            self.url(),
            {
                "targets": [
                    {
                        "instrument_id": str(self.instrument.id),
                        "target_weight": "0.5",
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(viewer.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.post(
                self.url(),
                {
                    "targets": [
                        {
                            "instrument_id": str(self.instrument.id),
                            "target_weight": "0.5",
                        }
                    ]
                },
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
