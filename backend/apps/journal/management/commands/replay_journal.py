"""Replay the unified event journal from the command line."""

import json
import uuid
from datetime import datetime, timezone as dt_timezone

from django.core.management.base import BaseCommand, CommandError

from apps.journal.replay import compare_journal_to_database, replay_journal
from apps.journal.services import json_safe


def _parse_uuid(raw: str, name: str):
    if not raw:
        return None
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:
        raise CommandError(f"Invalid --{name} value {raw!r}: expected a UUID.") from exc


def _parse_datetime(raw: str, name: str):
    if not raw:
        return None
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        value = datetime.fromisoformat(text)
    except ValueError as exc:
        raise CommandError(f"Invalid --{name} value {raw!r}: expected ISO-8601.") from exc
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt_timezone.utc)
    return value


class Command(BaseCommand):
    help = (
        "Replay journal events deterministically: canonical digest, derived order "
        "and account state, and optional verification against the paper tables."
    )

    def add_arguments(self, parser):
        parser.add_argument("--workspace", help="Workspace UUID to scope the replay.")
        parser.add_argument("--account", help="Paper account UUID to scope the replay.")
        parser.add_argument(
            "--correlation",
            help="Correlation UUID: replay one strategy decision with its orders, fills and ledger entries.",
        )
        parser.add_argument(
            "--event-type",
            action="append",
            default=[],
            help="Only include this event type. Repeat for several types.",
        )
        parser.add_argument("--start", help="Inclusive start of occurred_at (ISO-8601).")
        parser.add_argument("--end", help="Inclusive end of occurred_at (ISO-8601).")
        parser.add_argument(
            "--json",
            action="store_true",
            help="Print the full replay summary as JSON.",
        )
        parser.add_argument(
            "--verify",
            action="store_true",
            help="Compare journal-derived state with the stored paper accounts and orders.",
        )

    def handle(self, *args, **options):
        workspace = _parse_uuid(options["workspace"], "workspace")
        account = _parse_uuid(options["account"], "account")
        correlation = _parse_uuid(options["correlation"], "correlation")
        start = _parse_datetime(options["start"], "start")
        end = _parse_datetime(options["end"], "end")
        event_types = options["event_type"] or None

        if options["verify"]:
            if correlation or event_types or start or end:
                raise CommandError(
                    "--verify compares whole account state; do not combine it with "
                    "--correlation, --event-type, --start or --end."
                )
            result = compare_journal_to_database(workspace=workspace, account=account)
            if options["json"]:
                self.stdout.write(json.dumps(result, indent=2, sort_keys=True, default=str))
            else:
                self.stdout.write(
                    "verified: {ok}  events: {event_count}  accounts: {accounts_checked}  "
                    "orders: {orders_checked}  issues: {issues}  digest: {digest}".format(
                        ok=result["ok"],
                        event_count=result["event_count"],
                        accounts_checked=result["accounts_checked"],
                        orders_checked=result["orders_checked"],
                        issues=len(result["issues"]),
                        digest=result["digest"],
                    )
                )
                for issue in result["issues"]:
                    self.stdout.write("  - {code}: {detail}".format(**issue))
            if not result["ok"]:
                raise CommandError(
                    f"Journal replay does not match stored state ({len(result['issues'])} issue(s))."
                )
            return

        replay = replay_journal(
            workspace=workspace,
            account=account,
            correlation_id=correlation,
            event_types=event_types,
            start=start,
            end=end,
        )
        summary = replay.summary()
        if options["json"]:
            self.stdout.write(json.dumps(json_safe(summary), indent=2, sort_keys=True))
        else:
            self.stdout.write(
                "events: {events}  digest: {digest}  orders: {orders}  accounts: {accounts}  "
                "anomalies: {anomalies}".format(
                    events=summary["event_count"],
                    digest=summary["digest"],
                    orders=summary["order_count"],
                    accounts=summary["account_count"],
                    anomalies=len(summary["anomalies"]),
                )
            )
            for account_id, state in summary["accounts"].items():
                self.stdout.write(
                    "  account {id}: cash {cash}  ledger_entries {entries}  fills {fills}".format(
                        id=account_id,
                        cash=state["cash"],
                        entries=state["ledger_entries"],
                        fills=state["fill_count"],
                    )
                )
            for anomaly in summary["anomalies"]:
                self.stdout.write("  anomaly {code}: {detail}".format(**anomaly))