"""Stripe billing helpers for workspace plans and usage quotas.

The module calls the Stripe REST API with urllib, so the backend does not need
the Stripe SDK. It works with no configured key and raises a ValidationError
when a paid action needs one.
"""

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from django.conf import settings
from django.core.exceptions import ValidationError

from .models import WorkspaceBilling, WorkspaceUsage

PLAN_LIMITS = {
    WorkspaceBilling.Plan.FREE: {
        "backtests_limit": 100,
        "paper_orders_limit": 1000,
        "api_requests_limit": 10000,
    },
    WorkspaceBilling.Plan.PRO: {
        "backtests_limit": 5000,
        "paper_orders_limit": 50000,
        "api_requests_limit": 500000,
    },
    WorkspaceBilling.Plan.ENTERPRISE: {
        "backtests_limit": None,
        "paper_orders_limit": None,
        "api_requests_limit": None,
    },
}
WEBHOOK_TOLERANCE_SECONDS = 300


def get_billing(workspace) -> WorkspaceBilling:
    billing, _ = WorkspaceBilling.objects.get_or_create(workspace=workspace)
    return billing


def apply_plan(workspace, plan: str) -> WorkspaceBilling:
    """Store the plan and apply its usage limits to the workspace."""
    if plan not in PLAN_LIMITS:
        raise ValidationError({"plan": "Unknown plan."})
    billing = get_billing(workspace)
    billing.plan = plan
    billing.save(update_fields=["plan", "updated_at"])
    usage, _ = WorkspaceUsage.objects.get_or_create(workspace=workspace)
    for field, value in PLAN_LIMITS[plan].items():
        setattr(usage, field, value)
    usage.save(update_fields=[*PLAN_LIMITS[plan].keys(), "updated_at"])
    return billing


def _stripe_secret_key() -> str:
    return str(getattr(settings, "STRIPE_SECRET_KEY", "") or "").strip()


def _stripe_post(path: str, params: list[tuple[str, str]]) -> dict:
    api_key = _stripe_secret_key()
    if not api_key:
        raise ValidationError({"billing": "Stripe is not configured."})
    request = urllib.request.Request(
        f"https://api.stripe.com/v1{path}",
        data=urllib.parse.urlencode(params).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    timeout = float(getattr(settings, "STRIPE_HTTP_TIMEOUT_SECONDS", 10))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raise ValidationError({"billing": f"Stripe returned {exc.code}."}) from exc
    except urllib.error.URLError as exc:
        raise ValidationError({"billing": "Cannot reach Stripe."}) from exc


def create_checkout_session(*, workspace, plan: str, success_url: str, cancel_url: str) -> dict:
    """Create a Stripe Checkout session for a paid plan and return its URL."""
    if plan not in PLAN_LIMITS or plan == WorkspaceBilling.Plan.FREE:
        raise ValidationError({"plan": "Choose pro or enterprise."})
    price_id = str(getattr(settings, f"STRIPE_PRICE_{plan.upper()}", "") or "").strip()
    if not price_id:
        raise ValidationError({"plan": "Stripe price is not configured for this plan."})
    billing = get_billing(workspace)
    params = [
        ("mode", "subscription"),
        ("line_items[0][price]", price_id),
        ("line_items[0][quantity]", "1"),
        ("success_url", success_url),
        ("cancel_url", cancel_url),
        ("client_reference_id", str(workspace.id)),
        ("metadata[plan]", plan),
        ("subscription_data[metadata][plan]", plan),
    ]
    if billing.stripe_customer_id:
        params.append(("customer", billing.stripe_customer_id))
    else:
        params.append(
            ("customer_email", getattr(workspace.created_by, "email", "") or "")
        )
    session = _stripe_post("/checkout/sessions", params)
    return {"url": session.get("url", ""), "id": session.get("id", "")}


def create_portal_session(*, workspace, return_url: str) -> dict:
    billing = get_billing(workspace)
    if not billing.stripe_customer_id:
        raise ValidationError(
            {"billing": "No billing customer exists for this workspace."}
        )
    session = _stripe_post(
        "/billing_portal/sessions",
        [
            ("customer", billing.stripe_customer_id),
            ("return_url", return_url),
        ],
    )
    return {"url": session.get("url", "")}


def verify_webhook_signature(payload: bytes, header: str, secret: str, *, now=None) -> bool:
    """Verify a Stripe-Signature header against the raw request body."""
    if not header or not secret:
        return False
    timestamp = None
    signatures = []
    for item in header.split(","):
        key, _, value = item.partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    if timestamp is None or not signatures:
        return False
    try:
        timestamp_int = int(timestamp)
    except ValueError:
        return False
    now = time.time() if now is None else now
    if abs(now - timestamp_int) > WEBHOOK_TOLERANCE_SECONDS:
        return False
    signed = f"{timestamp}.".encode("utf-8") + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, value) for value in signatures)


def _workspace_for_event(event: dict):
    obj = event.get("data", {}).get("object", {})
    metadata = obj.get("metadata") or {}
    workspace_id = (
        metadata.get("workspace_id")
        or obj.get("client_reference_id")
        or dict(obj.get("subscription_details") or {})
        .get("metadata", {})
        .get("workspace_id")
    )
    if workspace_id:
        from .models import Workspace

        return Workspace.objects.filter(pk=workspace_id).first()
    customer_id = obj.get("customer")
    if customer_id:
        billing = (
            WorkspaceBilling.objects.filter(stripe_customer_id=str(customer_id))
            .select_related("workspace")
            .first()
        )
        return billing.workspace if billing else None
    return None


def _plan_from_event(obj: dict) -> str:
    metadata = obj.get("metadata") or {}
    plan = str(metadata.get("plan") or "").strip().lower()
    if plan in PLAN_LIMITS:
        return plan
    items = obj.get("items")
    items = items.get("data", []) if isinstance(items, dict) else []
    price_id = str(items[0].get("price", {}).get("id", "")) if items else ""
    for candidate in (
        WorkspaceBilling.Plan.PRO,
        WorkspaceBilling.Plan.ENTERPRISE,
    ):
        configured = str(getattr(settings, f"STRIPE_PRICE_{candidate.upper()}", "") or "")
        if price_id and price_id == configured:
            return candidate
    return WorkspaceBilling.Plan.FREE


def handle_webhook_event(event: dict) -> WorkspaceBilling | None:
    """Update billing state from one verified Stripe event."""
    event_type = str(event.get("type") or "")
    obj = event.get("data", {}).get("object", {})
    if event_type not in {
        "checkout.session.completed",
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    }:
        return None
    workspace = _workspace_for_event(event)
    if workspace is None:
        return None
    billing = get_billing(workspace)
    if obj.get("customer"):
        billing.stripe_customer_id = str(obj["customer"])
    if obj.get("subscription"):
        billing.stripe_subscription_id = str(obj["subscription"])
    if "subscription" in event_type:
        if obj.get("id"):
            billing.stripe_subscription_id = str(obj["id"])
        billing.status = str(obj.get("status") or "")
        period_end = obj.get("current_period_end")
        if isinstance(period_end, (int, float)):
            billing.current_period_end = datetime.fromtimestamp(
                period_end, tz=timezone.utc
            )
        plan = _plan_from_event(obj)
        if event_type == "customer.subscription.deleted":
            plan = WorkspaceBilling.Plan.FREE
            billing.status = "canceled"
        billing.save()
        apply_plan(workspace, plan)
        return get_billing(workspace)
    billing.save()
    return billing
