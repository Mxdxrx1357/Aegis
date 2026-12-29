"""Deterministic replay of the unified event journal.

Replaying a stored journal reads rows in insertion order (``id``), renders
each row as canonical JSON and derives the simulated state Aegis responded
with: order status and filled quantity from order and fill events, and cash
balances from cash ledger events. The same stored rows always produce the
same digest and the same derived state. Replay performs no network access
and never writes to the database.

``compare_journal_to_database`` checks the derived values against the live
paper-trading tables and reports every difference. It answers one question:
did Aegis respond to exactly the events it recorded?
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from .models import JournalEvent
from .services import json_safe

DIGEST_ALGORITHM = "sha256"


def canonical_json(payload) -> str:
    """Serialize a replay object with stable key order and separators."""
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _timestamp(value: datetime) -> str:
    from .services import json_safe as _safe

    return _safe(value)


def canonical_event(event: JournalEvent) -> dict:
    """Return the replay representation of one journal row."""
    return {
        "event_id": str(event.event_id),
        "event_type": event.event_type,
        "schema_version": event.schema_version,
        "source": event.source,
        "event_key": event.event_key or None,
        "occurred_at": _timestamp(event.occurred_at),
        "received_at": _timestamp(event.received_at),
        "correlation_id": str(event.correlation_id) if event.correlation_id else None,
        "aggregate_type": event.aggregate_type or None,
        "aggregate_id": event.aggregate_id or None,
        "payload": event.payload or {},
    }


def load_events(
    *,
    workspace=None,
    account=None,
    correlation_id=None,
    event_types=None,
    start=None,
    end=None,
    aggregate_type: str | None = None,
    aggregate_id: str | None = None,
) -> list[JournalEvent]:
    """Load journal events for replay in insertion order.

    ``workspace`` and ``account`` accept a model instance or a primary key.
    With ``account`` the events are narrowed to that account's aggregate and
    payload ``account_id`` values. Market data events have no workspace and
    are therefore outside a workspace-scoped replay.
    """
    queryset = JournalEvent.objects.all()
    workspace_id = getattr(workspace, "pk", workspace) if workspace is not None else None
    account_obj = None
    if account is not None:
        from apps.paper_trading.models import PaperAccount

        account_obj = (
            account
            if hasattr(account, "workspace_id")
            else PaperAccount.objects.filter(pk=account).first()
        )
        if account_obj is None:
            return []
        if workspace_id is None:
            workspace_id = account_obj.workspace_id
    if workspace_id is not None:
        queryset = queryset.filter(workspace_id=workspace_id)
    if correlation_id is not None:
        queryset = queryset.filter(correlation_id=correlation_id)
    if event_types:
        queryset = queryset.filter(event_type__in=list(event_types))
    if aggregate_type:
        queryset = queryset.filter(aggregate_type=aggregate_type)
    if aggregate_id:
        queryset = queryset.filter(aggregate_id=str(aggregate_id))
    if start is not None:
        queryset = queryset.filter(occurred_at__gte=start)
    if end is not None:
        queryset = queryset.filter(occurred_at__lte=end)
    events = list(queryset.order_by("id"))
    if account_obj is not None:
        account_id = str(account_obj.id)
        events = [
            event
            for event in events
            if (event.payload or {}).get("account_id") == account_id
            or (
                event.aggregate_type == "paper_account"
                and event.aggregate_id == account_id
            )
        ]
    return events


def replay_digest(events: list[JournalEvent]) -> str:
    """Return the SHA-256 digest of the canonical JSON lines for events."""
    hasher = hashlib.sha256()
    for index, event in enumerate(events):
        if index:
            hasher.update(b"\n")
        hasher.update(canonical_json(canonical_event(event)).encode("utf-8"))
    return hasher.hexdigest()


def _new_account_state(account_id: str) -> dict:
    return {
        "account_id": account_id,
        "cash": Decimal("0"),
        "ledger_entries": 0,
        "order_count": 0,
        "fill_count": 0,
        "initial_cash": None,
        "last_balance_after": None,
        "ledger_from_start": None,
    }


def _order_state(order_states: dict, order_id: str, account_id, correlation_id) -> dict:
    state = order_states.get(order_id)
    if state is None:
        state = {
            "order_id": order_id,
            "account_id": account_id,
            "status": None,
            "filled_quantity": Decimal("0"),
            "fill_count": 0,
            "event_count": 0,
            "correlation_id": correlation_id,
            "last_event_type": None,
            "last_event_at": None,
        }
        order_states[order_id] = state
    return state


@dataclass
class JournalReplay:
    """Result of replaying a set of journal events."""

    events: list = field(default_factory=list)
    digest: str = ""
    order_states: dict = field(default_factory=dict)
    account_states: dict = field(default_factory=dict)
    anomalies: list = field(default_factory=list)
    event_type_counts: dict = field(default_factory=dict)

    @property
    def event_count(self) -> int:
        return len(self.events)

    def summary(self) -> dict:
        return {
            "event_count": self.event_count,
            "digest_algorithm": DIGEST_ALGORITHM,
            "digest": self.digest,
            "first_occurred_at": (
                json_safe(self.events[0].occurred_at) if self.events else None
            ),
            "last_occurred_at": (
                json_safe(self.events[-1].occurred_at) if self.events else None
            ),
            "event_types": dict(sorted(self.event_type_counts.items())),
            "order_count": len(self.order_states),
            "account_count": len(self.account_states),
            "orders": {
                order_id: json_safe(self.order_states[order_id])
                for order_id in sorted(self.order_states)
            },
            "accounts": {
                account_id: json_safe(self.account_states[account_id])
                for account_id in sorted(self.account_states)
            },
            "anomalies": list(self.anomalies),
        }


def replay_events(events: list[JournalEvent]) -> JournalReplay:
    """Derive simulated order and account state from journal events only."""
    ordered = sorted(events, key=lambda event: event.id)
    result = JournalReplay(events=ordered, digest=replay_digest(ordered))
    for event in ordered:
        result.event_type_counts[event.event_type] = (
            result.event_type_counts.get(event.event_type, 0) + 1
        )
        payload = event.payload or {}
        if event.event_type == "account.reset":
            account_id = payload.get("account_id") or event.aggregate_id
            result.account_states[account_id] = _new_account_state(account_id)
            for order_id in [
                key
                for key, state in result.order_states.items()
                if state["account_id"] == account_id
            ]:
                del result.order_states[order_id]
            continue
        if event.event_type.startswith("order."):
            order_id = str(payload.get("order_id") or event.aggregate_id)
            account_id = payload.get("account_id")
            state = _order_state(
                result.order_states,
                order_id,
                account_id,
                str(event.correlation_id) if event.correlation_id else None,
            )
            to_status = payload.get("to_status") or ""
            if to_status:
                state["status"] = to_status
            state["event_count"] += 1
            state["last_event_type"] = event.event_type
            state["last_event_at"] = event.occurred_at
            if event.event_type == "order.created" and account_id:
                account_state = result.account_states.setdefault(
                    account_id, _new_account_state(account_id)
                )
                account_state["order_count"] += 1
            continue
        if event.event_type == "fill.recorded":
            order_id = str(payload.get("order_id") or event.aggregate_id)
            account_id = payload.get("account_id")
            state = _order_state(
                result.order_states,
                order_id,
                account_id,
                str(event.correlation_id) if event.correlation_id else None,
            )
            state["filled_quantity"] += Decimal(str(payload.get("quantity", "0")))
            state["fill_count"] += 1
            if account_id:
                account_state = result.account_states.setdefault(
                    account_id, _new_account_state(account_id)
                )
                account_state["fill_count"] += 1
            continue
        if event.event_type == "ledger.entry.recorded":
            account_id = str(payload.get("account_id") or event.aggregate_id)
            account_state = result.account_states.setdefault(
                account_id, _new_account_state(account_id)
            )
            entry_type = payload.get("entry_type")
            amount = Decimal(str(payload.get("amount", "0")))
            sequence = int(payload.get("sequence", 0) or 0)
            if account_state["ledger_entries"] == 0:
                account_state["ledger_from_start"] = sequence == 1
                if entry_type == "initial_deposit":
                    account_state["initial_cash"] = amount
            elif entry_type == "initial_deposit":
                result.anomalies.append(
                    {
                        "code": "duplicate_initial_deposit",
                        "account_id": account_id,
                        "detail": (
                            f"Initial deposit event at ledger sequence {sequence} "
                            "is not the first ledger entry."
                        ),
                    }
                )
            if entry_type == "initial_deposit" and sequence != 1:
                result.anomalies.append(
                    {
                        "code": "initial_deposit_mismatch",
                        "account_id": account_id,
                        "detail": f"Initial deposit has ledger sequence {sequence}.",
                    }
                )
            account_state["cash"] += amount
            account_state["ledger_entries"] += 1
            balance_after = Decimal(str(payload.get("balance_after", "0")))
            if (
                account_state["ledger_from_start"]
                and balance_after != account_state["cash"]
            ):
                result.anomalies.append(
                    {
                        "code": "ledger_balance_mismatch",
                        "account_id": account_id,
                        "detail": (
                            f"Ledger sequence {sequence} shows balance {balance_after}, "
                            f"journal running sum is {account_state['cash']}."
                        ),
                    }
                )
            account_state["last_balance_after"] = balance_after
            continue
    return result


def replay_journal(**filters) -> JournalReplay:
    """Load events for the filters and replay them (see ``load_events``)."""
    return replay_events(load_events(**filters))


def compare_journal_to_database(*, workspace=None, account=None) -> dict:
    """Compare journal-derived state with the stored paper-trading tables.

    Every existing paper account and order in scope must have a matching
    journal history: same cash, same ledger entry count, same order status and
    filled quantity, same fill count. A difference means either the business
    tables changed without a journaled event or the journal is incomplete.
    """
    from apps.paper_trading.models import (
        PaperAccount,
        PaperLedgerEntry,
        PaperOrder,
    )

    account_obj = None
    workspace_id = getattr(workspace, "pk", workspace) if workspace is not None else None
    if account is not None:
        account_obj = (
            account
            if hasattr(account, "workspace_id")
            else PaperAccount.objects.filter(pk=account).first()
        )
        if account_obj is None:
            return {
                "ok": False,
                "orders_checked": 0,
                "accounts_checked": 0,
                "event_count": 0,
                "digest": "",
                "issues": [
                    {
                        "code": "account_not_found",
                        "detail": "The selected paper account does not exist.",
                    }
                ],
            }
        if workspace_id is None:
            workspace_id = account_obj.workspace_id

    replay = replay_journal(workspace=workspace_id, account=account_obj)
    issues: list[dict] = [dict(item) for item in replay.anomalies]

    accounts = PaperAccount.objects.filter(pk=account_obj.pk) if account_obj is not None else PaperAccount.objects.filter(workspace_id=workspace_id)
    account_ids: set[str] = set()
    for item in accounts.order_by("created_at", "id"):
        account_id = str(item.id)
        account_ids.add(account_id)
        derived = replay.account_states.get(account_id)
        if derived is None:
            issues.append(
                {
                    "code": "account_not_journaled",
                    "account_id": account_id,
                    "detail": "The account has no journal history.",
                }
            )
            continue
        if Decimal(derived["cash"]) != Decimal(item.cash):
            issues.append(
                {
                    "code": "cash_mismatch",
                    "account_id": account_id,
                    "detail": (
                        f"Journal cash {derived['cash']} differs from stored cash {item.cash}."
                    ),
                }
            )
        entry_count = PaperLedgerEntry.objects.filter(account=item).count()
        if derived["ledger_entries"] != entry_count:
            issues.append(
                {
                    "code": "ledger_entry_count_mismatch",
                    "account_id": account_id,
                    "detail": (
                        f"Journal has {derived['ledger_entries']} ledger entries, "
                        f"stored ledger has {entry_count}."
                    ),
                }
            )

    orders = (
        PaperOrder.objects.filter(account_id__in=account_ids)
        .prefetch_related("fills")
        .order_by("created_at", "id")
    )
    order_ids: set[str] = set()
    orders_checked = 0
    for order in orders:
        order_id = str(order.id)
        order_ids.add(order_id)
        orders_checked += 1
        derived = replay.order_states.get(order_id)
        if derived is None:
            issues.append(
                {
                    "code": "order_not_journaled",
                    "order_id": order_id,
                    "account_id": str(order.account_id),
                    "detail": "The order has no journal history.",
                }
            )
            continue
        if derived["status"] != order.status:
            issues.append(
                {
                    "code": "status_mismatch",
                    "order_id": order_id,
                    "account_id": str(order.account_id),
                    "detail": (
                        f"Journal status {derived['status']} differs from stored {order.status}."
                    ),
                }
            )
        fills = list(order.fills.all())
        stored_filled = sum((fill.quantity for fill in fills), Decimal("0"))
        if Decimal(derived["filled_quantity"]) != Decimal(stored_filled):
            issues.append(
                {
                    "code": "filled_quantity_mismatch",
                    "order_id": order_id,
                    "account_id": str(order.account_id),
                    "detail": (
                        f"Journal filled quantity {derived['filled_quantity']} differs "
                        f"from stored fills {stored_filled}."
                    ),
                }
            )
        if derived["fill_count"] != len(fills):
            issues.append(
                {
                    "code": "fill_count_mismatch",
                    "order_id": order_id,
                    "account_id": str(order.account_id),
                    "detail": (
                        f"Journal has {derived['fill_count']} fills, stored order has "
                        f"{len(fills)}."
                    ),
                }
            )
    for order_id, state in replay.order_states.items():
        if state.get("account_id") in account_ids and order_id not in order_ids:
            issues.append(
                {
                    "code": "journal_order_missing",
                    "order_id": order_id,
                    "account_id": state.get("account_id"),
                    "detail": "The journal has history for an order that is not stored.",
                }
            )
    return {
        "ok": not issues,
        "orders_checked": orders_checked,
        "accounts_checked": len(account_ids),
        "event_count": replay.event_count,
        "digest": replay.digest,
        "issues": issues,
    }