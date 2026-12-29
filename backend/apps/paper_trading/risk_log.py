"""Append-only risk-decision records for paper orders.

The order risk gate evaluates account, strategy-link and workspace portfolio
limits together and calls `record_risk_decision` once per evaluation. The
caller owns the transaction: allowed decisions are written inside the same
transaction as the order step they allowed, while blocked decisions are
written once the caller has settled whether the surrounding transaction
commits or rolls back.
"""

from .models import PaperRiskDecision


def record_risk_decision(
    *,
    account,
    stage,
    outcome,
    reasons=None,
    context=None,
    instrument=None,
    source_link=None,
    order=None,
    side: str = "",
    order_type: str = "",
    quantity=None,
    price=None,
    actor=None,
    correlation_id=None,
) -> PaperRiskDecision:
    """Append one risk decision row for a paper account."""
    decision = PaperRiskDecision.objects.create(
        account=account,
        source_link=source_link,
        order=order,
        instrument=instrument,
        stage=stage,
        outcome=outcome,
        side=side or "",
        order_type=order_type or "",
        quantity=quantity,
        price=price,
        reasons=list(reasons or []),
        context=dict(context or {}),
        created_by=actor,
    )
    if correlation_id is None and order is not None:
        correlation_id = getattr(order, "correlation_id", None)
    _record_risk_journal_event(
        decision,
        account=account,
        correlation_id=correlation_id,
    )
    return decision


def _record_risk_journal_event(decision, *, account, correlation_id=None) -> None:
    """Mirror one risk decision into the unified journal (idempotent)."""
    from apps.journal.services import record_event

    record_event(
        event_type="risk.decision",
        source="paper_trading",
        event_key=f"risk:{decision.id}",
        occurred_at=decision.created_at,
        correlation_id=correlation_id,
        aggregate_type="paper_risk_decision",
        aggregate_id=str(decision.id),
        workspace_id=account.workspace_id,
        payload={
            "decision_id": str(decision.id),
            "account_id": str(decision.account_id),
            "order_id": str(decision.order_id) if decision.order_id else None,
            "source_link_id": (
                str(decision.source_link_id) if decision.source_link_id else None
            ),
            "instrument_id": (
                str(decision.instrument_id) if decision.instrument_id else None
            ),
            "stage": decision.stage,
            "outcome": decision.outcome,
            "side": decision.side,
            "order_type": decision.order_type,
            "quantity": decision.quantity,
            "price": decision.price,
            "reasons": decision.reasons,
            "context": decision.context,
        },
    )
