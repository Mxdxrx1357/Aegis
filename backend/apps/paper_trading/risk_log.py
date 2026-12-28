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
) -> PaperRiskDecision:
    """Append one risk decision row for a paper account."""
    return PaperRiskDecision.objects.create(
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
