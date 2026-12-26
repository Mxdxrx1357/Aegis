from datetime import datetime, timezone as dt_timezone

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.markets.models import Instrument
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Membership, ShareLink
from apps.workspaces.services import add_member, create_workspace, hash_share_token


class ShareLinkTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse("workspace-share-links", kwargs={"workspace_id": self.workspace.id})

    def _revoke_url(self, link_id, workspace=None):
        return reverse(
            "workspace-share-link-revoke",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "link_id": link_id,
            },
        )

    def _create_run(self, workspace=None, owner=None):
        workspace = workspace or self.workspace
        owner = owner or self.user
        instrument, _ = Instrument.objects.get_or_create(
            symbol="BTCUSDT",
            defaults={
                "name": "Bitcoin",
                "market": Instrument.Market.CRYPTO,
                "exchange": "BINANCE",
                "base_currency": "BTC",
                "quote_currency": "USDT",
            },
        )
        strategy = create_strategy(
            workspace=workspace,
            name=f"Momentum {BacktestRun.objects.count()}",
            created_by=owner,
        )
        version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return []\n",
            parameters={},
            created_by=owner,
        )
        return BacktestRun.objects.create(
            workspace=workspace,
            strategy_version=version,
            instrument=instrument,
            timeframe="1h",
            start=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            end=datetime(2025, 1, 2, tzinfo=dt_timezone.utc),
        )

    def test_public_report_link_works_without_login(self):
        created = self.client.post(self.url, {"section": "digest", "expires_in_days": 1}, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        payload = created.json()
        raw = payload["token"]
        self.assertEqual(payload["path"], f"/api/v1/public/reports/{raw}/")
        self.assertNotIn(raw, ShareLink.objects.get(pk=payload["id"]).token_hash)
        self.assertEqual(
            ShareLink.objects.get(pk=payload["id"]).token_hash, hash_share_token(raw)
        )
        self.assertLessEqual(
            ShareLink.objects.get(pk=payload["id"]).expires_at,
            timezone.now() + timezone.timedelta(days=1, minutes=1),
        )
        response = APIClient().get(payload["path"])
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn(b"open_alerts", response.content)

    def test_unknown_token_returns_404(self):
        response = APIClient().get("/api/v1/public/reports/not-a-token/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_expired_and_revoked_links_fail(self):
        created = self.client.post(self.url, {"section": "digest"}, format="json")
        path = created.json()["path"]
        link_id = created.json()["id"]
        ShareLink.objects.filter(pk=link_id).update(expires_at=timezone.now() - timezone.timedelta(minutes=1))
        self.assertEqual(APIClient().get(path).status_code, status.HTTP_410_GONE)
        ShareLink.objects.filter(pk=link_id).update(expires_at=timezone.now() + timezone.timedelta(days=1))
        self.assertEqual(self.client.delete(self._revoke_url(link_id)).status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(APIClient().get(path).status_code, status.HTTP_404_NOT_FOUND)
        # Revoking a link again is harmless and stays revoked.
        self.assertEqual(self.client.delete(self._revoke_url(link_id)).status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(APIClient().get(path).status_code, status.HTTP_404_NOT_FOUND)

    def test_backtest_share_link_returns_run_summary(self):
        run = self._create_run()
        created = self.client.post(self.url, {"backtest_run_id": str(run.id)}, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        response = APIClient().get(created.json()["path"])
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["kind"], "backtest_run")
        self.assertEqual(response.json()["run"]["id"], str(run.id))

    def test_backtest_from_another_workspace_is_rejected(self):
        other_owner = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other_owner)
        other_run = self._create_run(workspace=other_workspace, owner=other_owner)
        response = self.client.post(
            self.url, {"backtest_run_id": str(other_run.id)}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_share_link_create_and_revoke_write_audit_events(self):
        from apps.workspaces.models import AuditLog

        created = self.client.post(self.url, {"section": "digest"}, format="json")
        link_id = created.json()["id"]
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="share_link.created"
            ).exists()
        )
        revoked = self.client.delete(self._revoke_url(link_id))
        self.assertEqual(revoked.status_code, status.HTTP_204_NO_CONTENT)
        # Revoking again must not write a second audit event.
        self.client.delete(self._revoke_url(link_id))
        events = AuditLog.objects.filter(
            workspace=self.workspace, action="share_link.revoked"
        )
        self.assertEqual(events.count(), 1)
        self.assertEqual(events.first().target_id, str(link_id))

    def test_share_links_can_filter_by_backtest_run(self):
        run = self._create_run()
        other_run = self._create_run()
        matching = self.client.post(
            self.url, {"backtest_run_id": str(run.id)}, format="json"
        ).json()
        self.client.post(self.url, {"backtest_run_id": str(other_run.id)}, format="json")
        listed = self.client.get(self.url, {"backtest_run_id": str(run.id)})
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in listed.json()], [matching["id"]])
        invalid = self.client.get(self.url, {"backtest_run_id": "not-a-uuid"})
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_shows_only_active_links_and_validates_input(self):
        created = self.client.post(self.url, {"section": "performance"}, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        link_id = created.json()["id"]
        expired = self.client.post(self.url, {"section": "digest"}, format="json")
        ShareLink.objects.filter(pk=expired.json()["id"]).update(
            expires_at=timezone.now() - timezone.timedelta(minutes=1)
        )
        listed = self.client.get(self.url)
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in listed.json()], [link_id])
        self.assertNotIn("token", listed.json()[0])
        self.assertNotIn("path", listed.json()[0])

        self.assertEqual(self.client.delete(self._revoke_url(link_id)).status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(self.client.get(self.url).json(), [])
        for data in (
            {},
            {"backtest_run_id": link_id, "section": "digest"},
            {"section": "digest", "expires_in_days": 0},
            {"section": "digest", "expires_in_days": 91},
            {"section": "unknown"},
            {"section": "   "},
        ):
            response = self.client.post(self.url, data, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, data)

    def test_viewer_cannot_create_or_revoke_links(self):
        viewer = User.objects.create_user(email="viewer@example.com")
        add_member(workspace=self.workspace, user=viewer, role=Membership.Role.VIEWER)
        admin = User.objects.create_user(email="admin@example.com")
        add_member(workspace=self.workspace, user=admin, role=Membership.Role.ADMIN)
        created = self.client.post(self.url, {"section": "digest"}, format="json")
        link_id = created.json()["id"]
        revoke_url = self._revoke_url(link_id)
        self.client.force_authenticate(user=viewer)
        self.assertEqual(
            self.client.post(self.url, {"section": "digest"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(self.client.delete(revoke_url).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(user=admin)
        self.assertEqual(self.client.delete(revoke_url).status_code, status.HTTP_204_NO_CONTENT)
