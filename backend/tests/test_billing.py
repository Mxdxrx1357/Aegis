import hashlib
import hmac
import json
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.billing import (
    apply_plan,
    handle_webhook_event,
    verify_webhook_signature,
)
from apps.workspaces.models import WorkspaceBilling, WorkspaceUsage
from apps.workspaces.services import create_workspace


def sign(payload: bytes, secret: str, timestamp: int) -> str:
    signed = f"{timestamp}.".encode("utf-8") + payload
    signature = hmac.new(
        secret.encode("utf-8"), signed, hashlib.sha256
    ).hexdigest()
    return f"t={timestamp},v1={signature}"


class BillingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="bill@example.com", password="pass12345"
        )
        self.workspace = create_workspace(name="Billing WS", owner=self.user)

    def test_apply_plan_sets_usage_limits(self):
        billing = apply_plan(self.workspace, "pro")
        self.assertEqual(billing.plan, "pro")
        usage = WorkspaceUsage.objects.get(workspace=self.workspace)
        self.assertEqual(usage.backtests_limit, 5000)
        self.assertEqual(usage.api_requests_limit, 500000)

    def test_verify_webhook_signature(self):
        payload = b'{"type":"checkout.session.completed"}'
        now = int(timezone.now().timestamp())
        header = sign(payload, "whsec_test", now)
        self.assertTrue(verify_webhook_signature(payload, header, "whsec_test", now=now))
        self.assertFalse(verify_webhook_signature(payload, header, "wrong", now=now))
        self.assertFalse(
            verify_webhook_signature(payload, header, "whsec_test", now=now + 1000)
        )

    def test_subscription_webhook_updates_plan(self):
        apply_plan(self.workspace, "free")
        event = {
            "type": "customer.subscription.updated",
            "data": {
                "object": {
                    "id": "sub_1",
                    "customer": "cus_1",
                    "status": "active",
                    "current_period_end": int(timezone.now().timestamp()) + 86400,
                    "metadata": {"plan": "pro", "workspace_id": str(self.workspace.id)},
                }
            },
        }
        billing = handle_webhook_event(event)
        self.assertEqual(billing.plan, "pro")
        self.assertEqual(billing.status, "active")
        self.assertEqual(billing.stripe_subscription_id, "sub_1")
        usage = WorkspaceUsage.objects.get(workspace=self.workspace)
        self.assertEqual(usage.paper_orders_limit, 50000)

    def test_subscription_deleted_returns_to_free(self):
        apply_plan(self.workspace, "pro")
        event = {
            "type": "customer.subscription.deleted",
            "data": {
                "object": {
                    "id": "sub_1",
                    "customer": "cus_1",
                    "status": "canceled",
                    "metadata": {"workspace_id": str(self.workspace.id)},
                }
            },
        }
        billing = handle_webhook_event(event)
        self.assertEqual(billing.plan, "free")
        self.assertEqual(billing.status, "canceled")

    def test_webhook_endpoint_rejects_bad_signature(self):
        client = APIClient()
        response = client.post(
            "/api/v1/billing/webhook/",
            data=json.dumps({"type": "checkout.session.completed"}),
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="t=1,v1=bad",
        )
        self.assertEqual(response.status_code, 400)

    @override_settings(STRIPE_WEBHOOK_SECRET="whsec_test")
    def test_webhook_endpoint_accepts_valid_signature(self):
        payload = json.dumps({"type": "ignored.event"}).encode("utf-8")
        header = sign(payload, "whsec_test", int(timezone.now().timestamp()))
        client = APIClient()
        response = client.post(
            "/api/v1/billing/webhook/",
            data=payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=header,
        )
        self.assertEqual(response.status_code, 200)

    def test_billing_view_get(self):
        client = APIClient()
        client.force_login(self.user)
        response = client.get(f"/api/v1/workspaces/{self.workspace.id}/billing/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["plan"], WorkspaceBilling.Plan.FREE)

    @override_settings(STRIPE_SECRET_KEY="sk_test", STRIPE_PRICE_PRO="price_pro")
    @mock.patch("apps.workspaces.billing.urllib.request.urlopen")
    def test_checkout_returns_url(self, mock_urlopen):
        response = mock.MagicMock()
        response.read.return_value = b'{"id": "cs_1", "url": "https://checkout"}'
        response.__enter__.return_value = response
        mock_urlopen.return_value = response
        client = APIClient()
        client.force_login(self.user)
        result = client.post(
            f"/api/v1/workspaces/{self.workspace.id}/billing/",
            {"plan": "pro"},
            format="json",
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["url"], "https://checkout")
