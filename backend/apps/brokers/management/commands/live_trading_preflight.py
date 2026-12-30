"""Read-only live-trading readiness preflight command."""

import json

from django.core.management.base import BaseCommand, CommandError

from apps.brokers.preflight import run_live_trading_preflight


class Command(BaseCommand):
    help = (
        "Check live-trading readiness without changing data, contacting a "
        "broker or printing credentials."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Print the report as JSON.",
        )
        parser.add_argument(
            "--strict",
            action="store_true",
            help="Exit non-zero when live trading is not ready.",
        )

    def handle(self, *args, **options):
        report = run_live_trading_preflight()
        if options["as_json"]:
            self.stdout.write(json.dumps(report, indent=2, sort_keys=True))
        else:
            self._write_text(report)
        if options["strict"] and not report["ready"]:
            raise CommandError(
                "Live trading readiness preflight failed; review the report "
                "above."
            )

    def _write_text(self, report):
        write = self.stdout.write
        write("Live trading readiness preflight (read-only)")
        write("")
        write("Server checks:")
        for item in report["checks"]:
            status = "PASS" if item["ok"] else "FAIL"
            write(f"  [{status}] {item['key']}: {item['detail']}")
        if report["warnings"]:
            write("")
            write("Warnings:")
            for warning in report["warnings"]:
                write(f"  - {warning}")
        write("")
        write(
            "Live connections: "
            f"{report['connections_checked']} checked, "
            f"{report['connections_ready']} ready"
        )
        for connection in report["connections"]:
            state = "READY" if connection["ready"] else "NOT READY"
            write(
                f"  {connection['name']} ({connection['provider']}, "
                f"workspace {connection['workspace_id']}): {state}"
            )
            for item in connection["checks"]:
                if not item["ok"]:
                    write(f"    [FAIL] {item['key']}: {item['detail']}")
        write("")
        write(
            "Ready for live trading: "
            f"{'yes' if report['ready'] else 'no'}"
            + (" (paper-only default is active)" if report["paper_only"] else "")
        )