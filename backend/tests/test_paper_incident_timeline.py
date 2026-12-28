"""Paper incident timeline tests (M5 slice E)."""

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.paper_trading.models import PaperFill, PaperOrder
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    evaluate_paper_execution_anomalies,
    paper_incident_timeline,
    place_order,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert
from apps.workspaces.services import create_workspace, raise_alert
from tests.test_paper_oms import add_candle, make_instrument


class IncidentTimelineBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="incidents@example.com")
        self.workspace = create_workspace(name="Incident Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100, hour=0)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )
        self.other = create_account(
            workspace=self.workspace,
            name="Second",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )
        strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        version = add_strategy_version(
            strategy=strategy, code="x = 1\n", created_by=self.user
        )
        self.version = version
        self.link = self.make_link(self.account)
        self.other_link = self.make_link(self.other)

    def make_link(self, account):
        return create_strategy_link(
            account=account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("2"),
            created_by=self.user,
        )

    def rejected_order(self, account, *, source_link=None):
        """Place a marketable limit order whose fill fails for lack of cash."""
        with self.assertRaises(ValidationError):
            place_order(
                account=account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("500"),
                order_type=PaperOrder.OrderType.LIMIT,
                limit_price=Decimal("105"),
                source_link=source_link,
            )
        return PaperOrder.objects.filter(account=account).order_by("-created_at").first()

    def timeline(self, **filters):
        return paper_incident_timeline(workspace=self.workspace, limit=200, **filters)


class IncidentTimelineScopeTests(IncidentTimelineBaseTests):
    def test_rejected_order_risk_alert_and_audit_appear_for_its_account(self):
        order = self.rejected_order(self.account)
        alert = Alert.objects.get(source_type="paper_order", source_id=str(order.id))
        self.assertEqual(alert.kind, Alert.Kind.RISK_LIMIT)

        events = self.timeline()
        keys = {(item["type"], item["event"], item["source_id"]) for item in events}
        self.assertIn(("alert", "risk_limit", str(order.id)), keys)
        self.assertIn(("audit", "paper_order.rejected", str(order.id)), keys)

        mine = self.timeline(account_id=self.account.id)
        keys = {(item["type"], item["event"], item["source_id"]) for item in mine}
        self.assertIn(("alert", "risk_limit", str(order.id)), keys)
        self.assertIn(("audit", "paper_order.rejected", str(order.id)), keys)

        theirs = self.timeline(account_id=self.other.id)
        keys = {(item["type"], item["event"], item["source_id"]) for item in theirs}
        self.assertNotIn(("alert", "risk_limit", str(order.id)), keys)
        self.assertNotIn(("audit", "paper_order.rejected", str(order.id)), keys)

    def test_execution_anomaly_alert_and_audit_are_in_the_timeline(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        PaperFill.objects.filter(order=order).update(fee=Decimal("5"))
        self.assertEqual(evaluate_paper_execution_anomalies(), 1)

        events = self.timeline(account_id=self.account.id)
        alert_rows = [
            item
            for item in events
            if item["type"] == "alert" and item["event"] == "execution_anomaly"
        ]
        self.assertEqual(len(alert_rows), 1)
        self.assertEqual(alert_rows[0]["status"], "open")
        self.assertEqual(alert_rows[0]["source_type"], "paper_account")
        self.assertEqual(alert_rows[0]["source_id"], str(self.account.id))
        self.assertTrue(
            any(
                item["type"] == "audit"
                and item["event"] == "paper_account.execution_anomaly"
                for item in events
            )
        )
        # The other account's timeline does not include this alert.
        self.assertFalse(
            any(
                item["type"] == "alert" and item["event"] == "execution_anomaly"
                for item in self.timeline(account_id=self.other.id)
            )
        )
        # Workspace timeline includes it too.
        self.assertTrue(
            any(
                item["type"] == "alert" and item["event"] == "execution_anomaly"
                for item in self.timeline()
            )
        )

    def test_account_filter_scopes_link_alerts_to_its_own_links(self):
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link A failed",
            detail="A",
            source_type="paper_strategy_link",
            source_id=str(self.link.id),
        )
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link B failed",
            detail="B",
            source_type="paper_strategy_link",
            source_id=str(self.other_link.id),
        )

        mine = self.timeline(account_id=self.account.id)
        self.assertIn(str(self.link.id), {item["source_id"] for item in mine})
        self.assertNotIn(str(self.other_link.id), {item["source_id"] for item in mine})

        theirs = self.timeline(account_id=self.other.id)
        self.assertIn(str(self.other_link.id), {item["source_id"] for item in theirs})
        self.assertNotIn(str(self.link.id), {item["source_id"] for item in theirs})

        workspace_events = self.timeline()
        source_ids = {item["source_id"] for item in workspace_events}
        self.assertIn(str(self.link.id), source_ids)
        self.assertIn(str(self.other_link.id), source_ids)

    def test_link_filter_includes_order_alerts_and_audits_for_link_orders(self):
        order = self.rejected_order(self.account, source_link=self.link)
        other_order = self.rejected_order(self.other, source_link=self.other_link)
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link A failed",
            detail="A",
            source_type="paper_strategy_link",
            source_id=str(self.link.id),
        )
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link B failed",
            detail="B",
            source_type="paper_strategy_link",
            source_id=str(self.other_link.id),
        )

        events = self.timeline(link_id=self.link.id)
        alert_sources = {
            item["source_id"] for item in events if item["type"] == "alert"
        }
        self.assertIn(str(order.id), alert_sources)
        self.assertIn(str(self.link.id), alert_sources)
        self.assertNotIn(str(other_order.id), alert_sources)
        self.assertNotIn(str(self.other_link.id), alert_sources)
        self.assertTrue(
            any(
                item["type"] == "audit"
                and item["event"] == "paper_order.rejected"
                and item["source_id"] == str(order.id)
                for item in events
            )
        )
        self.assertFalse(
            any(item["source_id"] == str(other_order.id) for item in events)
        )

    def test_manual_and_other_alert_kinds_stay_out_of_the_timeline(self):
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.WORKER_LAG,
            summary="Worker lag",
            detail="lag",
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.TEST,
            summary="Test",
            detail="test",
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        events = self.timeline(account_id=self.account.id)
        kinds = {item["event"] for item in events if item["type"] == "alert"}
        self.assertNotIn("worker_lag", kinds)
        self.assertNotIn("test", kinds)

    def test_limit_clamps_and_orders_newest_first(self):
        order = self.rejected_order(self.account)
        for index in range(3):
            raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.RISK_LIMIT,
                summary=f"Risk {index}",
                detail="stress",
                source_type="paper_account",
                source_id=str(self.account.id),
            )
        events = paper_incident_timeline(
            workspace=self.workspace, account_id=self.account.id, limit=2
        )
        self.assertEqual(len(events), 2)
        stamps = [item["created_at"] for item in events]
        self.assertEqual(stamps, sorted(stamps, reverse=True))
        self.assertEqual(
            len(
                paper_incident_timeline(
                    workspace=self.workspace, account_id=self.account.id, limit=0
                )
            ),
            1,
        )
        self.assertTrue(order.id)

    def test_invalid_filters_return_no_events(self):
        self.rejected_order(self.account)
        self.assertEqual(self.timeline(account_id="not-a-uuid"), [])
        self.assertEqual(self.timeline(link_id="not-a-uuid"), [])
        self.assertEqual(self.timeline(account_id="00000000-0000-0000-0000-000000000000"), [])

    def test_other_workspace_events_are_not_included(self):
        other_user = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other Desk", owner=other_user)
        other_account = create_account(
            workspace=other_workspace,
            name="Elsewhere",
            initial_cash=Decimal("10000"),
            created_by=other_user,
        )
        raise_alert(
            workspace=other_workspace,
            kind=Alert.Kind.RISK_LIMIT,
            summary="Foreign alert",
            detail="x",
            source_type="paper_account",
            source_id=str(other_account.id),
        )
        events = self.timeline(account_id=other_account.id)
        self.assertEqual(events, [])
        self.assertFalse(
            any(item["summary"] == "Foreign alert" for item in self.timeline())
        )


class IncidentTimelineApiTests(IncidentTimelineBaseTests):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse(
            "paper_trading:incidents", kwargs={"workspace_id": self.workspace.id}
        )

    def test_api_filters_and_permissions(self):
        order = self.rejected_order(self.account, source_link=self.link)
        response = self.client.get(self.url, {"account_id": str(self.account.id)})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {item["source_id"] for item in response.data}
        self.assertIn(str(order.id), ids)
        self.assertIn("risk_limit", {item["event"] for item in response.data})

        by_link = self.client.get(self.url, {"link_id": str(self.link.id)})
        self.assertEqual(by_link.status_code, status.HTTP_200_OK)
        self.assertIn(str(order.id), {item["source_id"] for item in by_link.data})

        invalid = self.client.get(self.url, {"account_id": "nope"})
        self.assertEqual(invalid.status_code, status.HTTP_200_OK)
        self.assertEqual(invalid.data, [])

        outsider = User.objects.create_user(email="outsider@example.com")
        self.client.force_authenticate(user=outsider)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_404_NOT_FOUND)
