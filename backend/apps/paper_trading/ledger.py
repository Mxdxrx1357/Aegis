"""Append-only cash ledger helpers for simulated paper accounts.

The ledger records every cash movement on a paper account: opening funding,
trade settlements and manual adjustments. Entries are sequence-numbered per
account, store the signed cash change and the balance after it, and are
append-only. Callers must hold a row lock on the account and run inside a
transaction so the cash field and the ledger stay in step.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Max
from django.utils import timezone

from .models import PaperLedgerEntry

MONEY_QUANT = Decimal("0.0000000001")


def _money(value) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANT)


def _next_sequence(account) -> int:
    last = (
        PaperLedgerEntry.objects.filter(account=account).aggregate(
            last=Max("sequence")
        )["last"]
        or 0
    )
    return last + 1


def record_initial_deposit(account, *, actor=None, at=None) -> PaperLedgerEntry:
    """Record the opening funding for a new or reset paper account."""
    if _money(account.cash) != _money(account.initial_cash):
        raise ValueError(
            "Account cash must equal initial cash before the opening ledger entry."
        )
    entry = PaperLedgerEntry.objects.create(
        account=account,
        sequence=_next_sequence(account),
        entry_type=PaperLedgerEntry.EntryType.INITIAL_DEPOSIT,
        amount=_money(account.initial_cash),
        balance_after=_money(account.cash),
        fee=Decimal("0"),
        created_by=actor,
        created_at=at or timezone.now(),
    )
    _record_ledger_journal_entry(account, entry)
    return entry


def apply_cash_movement(
    account,
    entry_type: str,
    amount,
    *,
    fee=Decimal("0"),
    quantity=None,
    price=None,
    order=None,
    fill=None,
    reason: str = "",
    actor=None,
    at=None,
) -> PaperLedgerEntry:
    """Apply a signed cash change and append the matching ledger entry."""
    amount = _money(amount)
    if amount == 0:
        raise ValueError("A cash ledger movement must not be zero.")
    new_balance = _money(Decimal(account.cash) + amount)
    if new_balance < 0:
        raise ValidationError(
            {"amount": "Cash movement would make the account cash negative."}
        )
    account.cash = new_balance
    account.save(update_fields=["cash", "updated_at"])
    entry = PaperLedgerEntry.objects.create(
        account=account,
        sequence=_next_sequence(account),
        entry_type=entry_type,
        amount=amount,
        balance_after=new_balance,
        fee=_money(fee or Decimal("0")),
        quantity=quantity,
        price=price,
        order=order,
        fill=fill,
        reason=(reason or "")[:200],
        created_by=actor,
        created_at=at or timezone.now(),
    )
    _record_ledger_journal_entry(account, entry, order=order)
    return entry


def _record_ledger_journal_entry(account, entry, *, order=None) -> None:
    """Mirror one ledger entry into the unified journal (idempotent)."""
    from apps.journal.services import record_event

    correlation_id = getattr(order, "correlation_id", None) if order is not None else None
    record_event(
        event_type="ledger.entry.recorded",
        source="paper_trading",
        event_key=f"ledger:{entry.id}",
        occurred_at=entry.created_at,
        correlation_id=correlation_id,
        aggregate_type="paper_account",
        aggregate_id=str(account.id),
        workspace_id=account.workspace_id,
        payload={
            "entry_id": str(entry.id),
            "account_id": str(account.id),
            "sequence": entry.sequence,
            "entry_type": entry.entry_type,
            "amount": entry.amount,
            "balance_after": entry.balance_after,
            "fee": entry.fee,
            "quantity": entry.quantity,
            "price": entry.price,
            "order_id": str(entry.order_id) if entry.order_id else None,
            "fill_id": str(entry.fill_id) if entry.fill_id else None,
            "reason": entry.reason,
        },
    )
