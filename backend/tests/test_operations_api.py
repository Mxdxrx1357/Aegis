"""Tests for workspace alerts and audit log endpoints."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperStrategyLink
from apps.paper_trading.services import create_account, create_strategy_link, process_new_candles
from apps.strategies.runner import StrategyRunResult, StrategySandboxError
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert, AuditLog, Membership
from apps.workspaces.services import (
    add_member,
    create_workspace,
    raise_alert,
    resolve_alerts,
)

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


class OperationsApiTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.client = APIClient()

    def alerts_url(self, workspace=None):
        return reverse("workspace-alerts", kwargs={"workspace_id": (workspace or self.workspace).id})

    def audit_url(self, workspace=None):
        return reverse("workspace-audit", kwargs={"workspace_id": (workspace or self.workspace).id})

    def resolve_url(self, alert, workspace=None):
        return reverse(
            "workspace-alert-resolve",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "alert_id": alert.id,
            },
        )

    def test_alerts_are_deduplicated_and_resolved(self):
        first = raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link failed",
            detail="first",
            source_type="paper_strategy_link",
            source_id="abc",
        )
        second = raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link failed again",
            detail="second",
            source_type="paper_strategy_link",
            source_id="abc",
        )
        self.assertEqual(first.id, second.id)
        self.assertEqual(Alert.objects.count(), 1)
        self.assertEqual(second.detail, "second")

        resolved = resolve_alerts(
            workspace=self.workspace,
            source_type="paper_strategy_link",
            source_id="abc",
        )
        self.assertEqual(resolved, 1)
        first.refresh_from_db()
        self.assertTrue(first.is_resolved)
        self.assertIsNotNone(first.resolved_at)

        third = raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="New problem",
            source_type="paper_strategy_link",
            source_id="abc",
        )
        self.assertNotEqual(third.id, first.id)

    def test_alert_api_filters_status_and_roles(self):
        open_alert = raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.RISK_LIMIT,
            summary="Risk block",
            source_type="paper_order",
            source_id="order-1",
        )
        resolved_alert = raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Old failure",
            source_type="paper_strategy_link",
            source_id="link-1",
        )
        resolve_alerts(
            workspace=self.workspace,
            source_type="paper_strategy_link",
            source_id="link-1",
        )

        self.client.force_authenticate(user=self.viewer)
        open_list = self.client.get(self.alerts_url())
        self.assertEqual(open_list.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in open_list.data], [str(open_alert.id)])

        all_list = self.client.get(self.alerts_url(), {"status": "all"})
        self.assertEqual(len(all_list.data), 2)

        resolved_list = self.client.get(self.alerts_url(), {"status": "resolved"})
        self.assertEqual([item["id"] for item in resolved_list.data], [str(resolved_alert.id)])

        bad_status = self.client.get(self.alerts_url(), {"status": "other"})
        self.assertEqual(bad_status.status_code, status.HTTP_400_BAD_REQUEST)

        denied = self.client.post(self.resolve_url(open_alert))
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.member)
        done = self.client.post(self.resolve_url(open_alert))
        self.assertEqual(done.status_code, status.HTTP_200_OK)
        self.assertTrue(done.data["is_resolved"])
        self.assertEqual(self.client.get(self.alerts_url()).data, [])

        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.get(self.alerts_url()).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(self.resolve_url(open_alert)).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_audit_list_filters_by_action_and_limits_rows(self):
        for index in range(3):
            AuditLog.objects.create(
                workspace=self.workspace,
                action="paper_order.filled" if index % 2 else "workspace.created",
                actor=self.owner,
                target_type="paper_order",
                target_id=str(index),
            )
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.audit_url(), {"action": "paper_order.filled"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["actor_email"], "owner@example.com")

        limited = self.client.get(self.audit_url(), {"limit": "2"})
        self.assertEqual(len(limited.data), 2)

        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.get(self.audit_url()).status_code,
            status.HTTP_404_NOT_FOUND,
        )


class SequenceRunner:
    def __init__(self, results):
        self.results = list(results)

    def run(self, request):
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return StrategyRunResult(signals=[result])


class PaperAlertIntegrationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        for hour in range(3):
            price = Decimal("100") + hour
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=START + timedelta(hours=hour),
                open=price,
                high=price,
                low=price,
                close=price,
                volume=Decimal("1"),
            )
        self.account = create_account(workspace=self.workspace, name="Main")
        strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("5"),
            created_by=self.user,
        )
        new_price = Decimal("105")
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=START + timedelta(hours=3),
            open=new_price,
            high=new_price,
            low=new_price,
            close=new_price,
            volume=Decimal("1"),
        )
        self.timestamp = START + timedelta(hours=3)

    def test_link_failure_creates_alert_and_next_success_resolves_it(self):
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[self.timestamp],
            runner=SequenceRunner([StrategySandboxError("down")]),
        )
        self.assertEqual(processed, 1)
        alert = Alert.objects.get(
            workspace=self.workspace,
            source_type="paper_strategy_link",
            source_id=str(self.link.id),
        )
        self.assertEqual(alert.kind, Alert.Kind.LINK_FAILURE)
        self.assertFalse(alert.is_resolved)
        self.assertIn("sandbox failed", alert.summary.lower())

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[self.timestamp],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 1)
        alert.refresh_from_db()
        self.assertTrue(alert.is_resolved)

    def test_risk_limit_link_error_creates_risk_alert(self):
        self.account.max_order_value = Decimal("10")
        self.account.save(update_fields=["max_order_value"])
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[self.timestamp],
            runner=SequenceRunner([1]),
        )
        alert = Alert.objects.get(
            workspace=self.workspace,
            source_type="paper_strategy_link",
            source_id=str(self.link.id),
        )
        self.assertEqual(alert.kind, Alert.Kind.RISK_LIMIT)
        self.assertFalse(alert.is_resolved)
