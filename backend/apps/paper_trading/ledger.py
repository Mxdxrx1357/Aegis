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
    return PaperLedgerEntry.objects.create(
        account=account,
        sequence=_next_sequence(account),
        entry_type=PaperLedgerEntry.EntryType.INITIAL_DEPOSIT,
        amount=_money(account.initial_cash),
        balance_after=_money(account.cash),
        fee=Decimal("0"),
        created_by=actor,
        created_at=at or timezone.now(),
    )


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
    return PaperLedgerEntry.objects.create(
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
