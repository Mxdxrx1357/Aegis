"""Global paper-trading data integrity command (Phase 11)."""

import json
import uuid
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.accounts.models import User
from apps.paper_trading.integrity import verify_paper_accounts
from apps.paper_trading.models import PaperAccount
from apps.paper_trading.services import (
    create_account,
    place_order,
    process_pending_orders,
)
from apps.workspaces.services import create_workspace
from tests.test_paper_oms import add_candle, make_instrument


class VerifyIntegrityCommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="integrity@example.com")
        self.workspace = create_workspace(name="Integrity Desk", owner=self.user)
        self.other_workspace = create_workspace(name="Other Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = self._make_account(self.workspace, "Main")
        self.other_account = self._make_account(self.other_workspace, "Other")

    def _make_account(self, workspace, name):
        account = create_account(
            workspace=workspace,
            name=name,
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )
        place_order(
            account=account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        process_pending_orders(account=account)
        account.refresh_from_db()
        return account

    def _tamper_cash(self, account):
        PaperAccount.objects.filter(pk=account.pk).update(
            cash=account.cash + Decimal("1")
        )

    def test_clean_accounts_pass_with_success_output(self):
        out = StringIO()
        call_command("verify_integrity", stdout=out)
        self.assertIn(
            "Checked 2 paper account(s): 2 clean, 0 with issues.", out.getvalue()
        )

    def test_tampered_account_is_reported_and_command_exits_nonzero(self):
        self._tamper_cash(self.account)
        out = StringIO()
        with self.assertRaises(SystemExit) as caught:
            call_command("verify_integrity", stdout=out)
        self.assertEqual(caught.exception.code, 1)
        output = out.getvalue()
        self.assertIn(str(self.account.id), output)
        self.assertIn("cash_mismatch", output)
        self.assertIn(
            "Checked 2 paper account(s): 1 clean, 1 with issues.", output
        )
        self.assertNotIn(str(self.other_account.id), output)

    def test_workspace_and_account_filters_limit_the_check(self):
        self._tamper_cash(self.account)

        out = StringIO()
        call_command(
            "verify_integrity", workspace=str(self.other_workspace.id), stdout=out
        )
        self.assertIn(
            "Checked 1 paper account(s): 1 clean, 0 with issues.", out.getvalue()
        )

        out = StringIO()
        with self.assertRaises(SystemExit):
            call_command("verify_integrity", account=str(self.account.id), stdout=out)
        self.assertIn(
            "Checked 1 paper account(s): 0 clean, 1 with issues.", out.getvalue()
        )

    def test_json_output_lists_accounts_and_issues(self):
        self._tamper_cash(self.account)
        out = StringIO()
        with self.assertRaises(SystemExit):
            call_command("verify_integrity", as_json=True, stdout=out)
        report = json.loads(out.getvalue())
        self.assertFalse(report["ok"])
        self.assertEqual(report["checked"], 2)
        self.assertEqual(report["clean"], 1)
        self.assertEqual(report["with_issues"], 1)
        bad = [entry for entry in report["accounts"] if not entry["ok"]]
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0]["account_id"], str(self.account.id))
        self.assertEqual(bad[0]["workspace_id"], str(self.workspace.id))
        self.assertIn("cash_mismatch", bad[0]["issues"])
        self.assertNotEqual(Decimal(bad[0]["cash_difference"]), Decimal("0"))
        self.assertIn("order_issues", bad[0])

    def test_unknown_or_invalid_ids_raise_command_error(self):
        with self.assertRaises(CommandError):
            call_command("verify_integrity", workspace="not-a-uuid", stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command(
                "verify_integrity", workspace=str(uuid.uuid4()), stdout=StringIO()
            )
        with self.assertRaises(CommandError):
            call_command(
                "verify_integrity", account=str(uuid.uuid4()), stdout=StringIO()
            )

    def test_account_outside_the_workspace_is_rejected(self):
        with self.assertRaises(CommandError):
            call_command(
                "verify_integrity",
                workspace=str(self.other_workspace.id),
                account=str(self.account.id),
                stdout=StringIO(),
            )

    def test_service_function_reports_accounts_in_creation_order(self):
        report = verify_paper_accounts(workspace=self.workspace)
        self.assertTrue(report["ok"])
        self.assertEqual(report["checked"], 1)
        self.assertEqual(report["accounts"][0]["account_id"], str(self.account.id))
        full = verify_paper_accounts()
        self.assertEqual(
            [entry["account_id"] for entry in full["accounts"]],
            [str(self.account.id), str(self.other_account.id)],
        )
