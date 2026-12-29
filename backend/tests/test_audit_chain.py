"""Tamper-evident audit log hash chain (Phase 11, ADR 0072)."""

import json
import uuid
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.workspaces.audit_chain import verify_audit_chain
from apps.workspaces.models import AuditChainState, AuditLog, Workspace
from apps.workspaces.services import cleanup_old_audit_logs, record_audit_event


class AuditHashChainBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="chain@example.com")
        # Bare workspaces start with an empty chain; create_workspace() itself
        # records a workspace.created audit event.
        self.workspace = Workspace.objects.create(
            name="Chain Desk", slug="chain-desk", created_by=self.user
        )
        self.other = Workspace.objects.create(
            name="Other Chain Desk", slug="other-chain-desk", created_by=self.user
        )

    def append(self, *, workspace=None, action="note.added", metadata=None, actor=True):
        return record_audit_event(
            workspace=workspace or self.workspace,
            action=action,
            actor=self.user if actor else None,
            target_type="note",
            target_id="1",
            metadata={"index": 0} if metadata is None else metadata,
        )

    def seed(self, count=3, workspace=None):
        return [
            self.append(workspace=workspace, metadata={"index": index})
            for index in range(count)
        ]

    def issue_codes(self, report):
        return {issue["code"] for issue in report["issues"]}

    def state(self, workspace=None):
        return AuditChainState.objects.get(
            workspace_id=(workspace or self.workspace).pk
        )


class AuditHashChainTests(AuditHashChainBaseTests):
    def test_new_entries_are_chained_in_order(self):
        first, second, third = self.seed(3)
        for entry in (first, second, third):
            entry.refresh_from_db()
        self.assertEqual([first.sequence, second.sequence, third.sequence], [1, 2, 3])
        self.assertEqual(first.previous_hash, "")
        self.assertEqual(second.previous_hash, first.entry_hash)
        self.assertEqual(third.previous_hash, second.entry_hash)
        for entry in (first, second, third):
            self.assertEqual(len(entry.entry_hash), 64)
        state = self.state()
        self.assertEqual(state.sequence, 3)
        self.assertEqual(state.entry_hash, third.entry_hash)
        self.assertEqual(state.pruned_through, 0)

    def test_workspaces_have_independent_chains(self):
        mine = self.append()
        theirs = self.append(workspace=self.other)
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertEqual(mine.sequence, 1)
        self.assertEqual(theirs.sequence, 1)
        self.assertEqual(self.append().sequence, 2)
        self.assertEqual(self.state().sequence, 2)
        self.assertEqual(self.state(self.other).sequence, 1)

    def test_direct_model_create_ignores_supplied_chain_fields(self):
        entry = AuditLog.objects.create(
            workspace=self.workspace,
            actor=self.user,
            action="workspace.created",
            sequence=99,
            previous_hash="forged",
            entry_hash="forged",
        )
        entry.refresh_from_db()
        self.assertEqual(entry.sequence, 1)
        self.assertEqual(entry.previous_hash, "")
        self.assertEqual(len(entry.entry_hash), 64)
        self.assertNotEqual(entry.entry_hash, "forged")

    def test_system_events_without_actor_are_chained(self):
        first = self.append(actor=False)
        second = self.append(actor=False, action="system.tick")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual([first.sequence, second.sequence], [1, 2])
        self.assertEqual(second.previous_hash, first.entry_hash)
        self.assertTrue(verify_audit_chain()["ok"])

    def test_verify_clean_chain_passes(self):
        self.seed(3)
        report = verify_audit_chain()
        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["entries"], 3)

    def test_modified_action_is_detected(self):
        first, second, third = self.seed(3)
        AuditLog.objects.filter(pk=second.pk).update(action="tampered.action")
        report = verify_audit_chain(workspace=self.workspace)
        self.assertFalse(report["ok"])
        self.assertIn("hash_mismatch", self.issue_codes(report))
        issue = next(i for i in report["issues"] if i["code"] == "hash_mismatch")
        self.assertEqual(issue["workspace_id"], str(self.workspace.id))
        self.assertEqual(issue["sequence"], 2)
        self.assertEqual([i["workspace_id"] for i in report["issues"]], [str(self.workspace.id)])

    def test_modified_metadata_is_detected(self):
        second = self.seed(2)[1]
        AuditLog.objects.filter(pk=second.pk).update(metadata={"index": 99})
        report = verify_audit_chain(workspace=self.workspace)
        self.assertIn("hash_mismatch", self.issue_codes(report))

    def test_deleted_middle_entry_is_detected(self):
        first, second, third = self.seed(3)
        AuditLog.objects.filter(pk=second.pk).delete()
        report = verify_audit_chain(workspace=self.workspace)
        self.assertFalse(report["ok"])
        codes = self.issue_codes(report)
        self.assertIn("sequence_gap", codes)
        self.assertIn("broken_link", codes)
        self.assertNotIn("missing_tail", codes)

    def test_deleted_latest_entry_is_detected(self):
        first, second, third = self.seed(3)
        AuditLog.objects.filter(pk=third.pk).delete()
        report = verify_audit_chain(workspace=self.workspace)
        self.assertFalse(report["ok"])
        self.assertIn("missing_tail", self.issue_codes(report))
        issue = next(i for i in report["issues"] if i["code"] == "missing_tail")
        self.assertEqual(issue["sequence"], 3)

    def test_deleting_every_entry_is_detected(self):
        self.seed(2)
        AuditLog.objects.filter(workspace=self.workspace).delete()
        report = verify_audit_chain(workspace=self.workspace)
        self.assertFalse(report["ok"])
        self.assertIn("missing_entries", self.issue_codes(report))

    def test_deleted_prefix_without_pruning_is_detected(self):
        first, second, third = self.seed(3)
        AuditLog.objects.filter(pk=first.pk).delete()
        report = verify_audit_chain(workspace=self.workspace)
        self.assertFalse(report["ok"])
        self.assertIn("missing_entries", self.issue_codes(report))

    def test_workspace_without_audit_entries_is_clean(self):
        report = verify_audit_chain(workspace=self.other)
        self.assertTrue(report["ok"])
        self.assertEqual(report["entries"], 0)
        self.assertEqual(report["workspaces"], 1)

    def test_retention_pruning_is_accepted_and_recorded(self):
        old = timezone.now() - timedelta(days=400)
        with patch("django.utils.timezone.now", return_value=old):
            first, second = self.seed(2)
        third = self.append()
        deleted = cleanup_old_audit_logs(retention_days=365)
        self.assertEqual(deleted, 2)
        self.assertEqual(
            list(
                AuditLog.objects.filter(workspace=self.workspace)
                .order_by("sequence")
                .values_list("sequence", flat=True)
            ),
            [3],
        )
        state = self.state()
        self.assertEqual(state.pruned_through, 2)
        self.assertEqual(state.sequence, 3)
        report = verify_audit_chain(workspace=self.workspace)
        self.assertTrue(report["ok"], report["issues"])
        self.assertEqual(report["entries"], 1)

        # Removing the retained entry after pruning is still detected.
        AuditLog.objects.filter(pk=third.pk).delete()
        report = verify_audit_chain(workspace=self.workspace)
        self.assertFalse(report["ok"])
        self.assertIn("missing_entries", self.issue_codes(report))


class AuditChainBackfillMigrationTests(TransactionTestCase):
    def test_existing_audit_rows_are_chained_by_the_data_migration(self):
        before = [("workspaces", "0029_scheduledjobrun")]
        executor = MigrationExecutor(connection)
        # Reversing workspaces 0030 also reverses migrations that depend on it
        # (for example journal.0001), so migrate all the way back to the
        # current leaf nodes afterwards to leave the schema complete.
        leaves = executor.loader.graph.leaf_nodes()
        executor.migrate(before)
        old_apps = executor.loader.project_state(before).apps
        OldWorkspace = old_apps.get_model("workspaces", "Workspace")
        OldAuditLog = old_apps.get_model("workspaces", "AuditLog")
        user = User.objects.create_user(email="legacy@example.com")
        workspace = OldWorkspace.objects.create(
            name="Legacy Desk", slug="legacy-desk", created_by_id=user.pk
        )
        OldAuditLog.objects.create(
            workspace=workspace, actor_id=user.pk, action="legacy.first",
            metadata={"n": 1},
        )
        OldAuditLog.objects.create(
            workspace=workspace, action="legacy.second", metadata={}
        )
        OldAuditLog.objects.create(
            workspace=workspace, action="legacy.third", metadata={"n": 3}
        )

        executor = MigrationExecutor(connection)
        executor.migrate(leaves)

        rows = list(
            AuditLog.objects.filter(workspace_id=workspace.pk).order_by("sequence")
        )
        self.assertEqual([row.sequence for row in rows], [1, 2, 3])
        self.assertEqual(
            [row.action for row in rows],
            ["legacy.first", "legacy.second", "legacy.third"],
        )
        self.assertEqual(rows[0].previous_hash, "")
        self.assertEqual(rows[1].previous_hash, rows[0].entry_hash)
        self.assertEqual(rows[2].previous_hash, rows[1].entry_hash)
        state = AuditChainState.objects.get(workspace_id=workspace.pk)
        self.assertEqual(state.sequence, 3)
        self.assertEqual(state.entry_hash, rows[2].entry_hash)
        report = verify_audit_chain(workspace=workspace.pk)
        self.assertTrue(report["ok"], report["issues"])
        self.assertEqual(report["entries"], 3)


class VerifyAuditChainCommandTests(AuditHashChainBaseTests):
    def test_clean_chain_exits_zero(self):
        self.seed(2)
        out = StringIO()
        call_command("verify_audit_chain", stdout=out)
        output = out.getvalue()
        self.assertIn("Verified 2 audit entries in 2 workspace(s): 0 issue(s).", output)

    def test_tampered_chain_reports_issue_and_exits_nonzero(self):
        second = self.seed(2)[1]
        AuditLog.objects.filter(pk=second.pk).update(action="tampered.action")
        out = StringIO()
        with self.assertRaises(SystemExit) as caught:
            call_command("verify_audit_chain", stdout=out)
        self.assertEqual(caught.exception.code, 1)
        output = out.getvalue()
        self.assertIn(str(self.workspace.id), output)
        self.assertIn("hash_mismatch", output)
        self.assertIn("1 issue(s)", output)

    def test_workspace_filter_ignores_other_tampered_workspaces(self):
        self.seed(2)
        other_second = self.seed(2, workspace=self.other)[1]
        AuditLog.objects.filter(pk=other_second.pk).update(action="tampered.action")
        out = StringIO()
        call_command(
            "verify_audit_chain", workspace=str(self.workspace.id), stdout=out
        )
        self.assertIn("0 issue(s)", out.getvalue())

    def test_json_output_contains_report(self):
        second = self.seed(2)[1]
        AuditLog.objects.filter(pk=second.pk).update(action="tampered.action")
        out = StringIO()
        with self.assertRaises(SystemExit):
            call_command("verify_audit_chain", as_json=True, stdout=out)
        report = json.loads(out.getvalue())
        self.assertFalse(report["ok"])
        self.assertEqual(report["entries"], 2)
        self.assertIn("hash_mismatch", {issue["code"] for issue in report["issues"]})

    def test_unknown_or_invalid_workspace_raises_command_error(self):
        with self.assertRaises(CommandError):
            call_command("verify_audit_chain", workspace="not-a-uuid", stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command(
                "verify_audit_chain", workspace=str(uuid.uuid4()), stdout=StringIO()
            )
