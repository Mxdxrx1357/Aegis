"""Storage-failure behaviour of the JSON backup commands (Phase 11)."""

import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core import serializers
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.accounts.models import User


class BackupDatabaseStorageFailureTests(TestCase):
    def setUp(self):
        User.objects.create_user(email="backup@example.com")

    def test_backup_is_written_without_leaving_a_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "nested" / "aegis-backup.json"
            out = StringIO()
            call_command("backup_database", output=str(destination), stdout=out)
            self.assertTrue(destination.is_file())
            self.assertIn(f"Backup written to {destination}", out.getvalue())
            leftovers = list(destination.parent.glob("*.partial"))
            self.assertEqual(leftovers, [])
            # The file is complete JSON that verify_backup accepts.
            verified = StringIO()
            call_command(
                "verify_backup", str(destination), min_objects=1, stdout=verified
            )
            self.assertIn("Backup valid", verified.getvalue())

    def test_failed_write_keeps_the_previous_backup_and_removes_the_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "aegis-backup.json"
            destination.write_text("previous backup", encoding="utf-8")

            def failing_serialize(*args, **kwargs):
                stream = kwargs.get("stream")
                stream.write('[{"partial": ')
                stream.flush()
                raise OSError(28, "No space left on device")

            with patch.object(serializers, "serialize", side_effect=failing_serialize):
                with self.assertRaises(CommandError) as caught:
                    call_command(
                        "backup_database",
                        output=str(destination),
                        stdout=StringIO(),
                    )
            self.assertIn("Could not write backup", str(caught.exception))
            self.assertIn("No space left on device", str(caught.exception))
            self.assertEqual(
                destination.read_text(encoding="utf-8"), "previous backup"
            )
            self.assertEqual(list(Path(tmp).glob("*.partial")), [])

    def test_unwritable_destination_raises_command_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "blocked"
            blocker.write_text("not a directory", encoding="utf-8")
            destination = blocker / "aegis-backup.json"
            with self.assertRaises(CommandError) as caught:
                call_command(
                    "backup_database", output=str(destination), stdout=StringIO()
                )
            self.assertIn("Could not write backup", str(caught.exception))
            self.assertFalse(destination.exists())


class VerifyBackupCorruptionTests(TestCase):
    def write(self, tmp, content):
        path = Path(tmp) / "backup.json"
        path.write_text(content, encoding="utf-8")
        return path

    def test_truncated_json_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, '[{"model": "accounts.user", "pk": ')
            err = StringIO()
            with self.assertRaises(SystemExit) as caught:
                call_command("verify_backup", str(path), stdout=StringIO(), stderr=err)
            self.assertEqual(caught.exception.code, 1)
            self.assertIn("not valid JSON", err.getvalue())

    def test_non_list_backup_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, '{"model": "accounts.user"}')
            err = StringIO()
            with self.assertRaises(SystemExit) as caught:
                call_command("verify_backup", str(path), stdout=StringIO(), stderr=err)
            self.assertEqual(caught.exception.code, 1)
            self.assertIn("JSON list", err.getvalue())

    def test_too_few_objects_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, "[]")
            err = StringIO()
            with self.assertRaises(SystemExit) as caught:
                call_command(
                    "verify_backup", str(path), min_objects=1,
                    stdout=StringIO(), stderr=err,
                )
            self.assertEqual(caught.exception.code, 1)
            self.assertIn("expected at least 1", err.getvalue())

    def test_missing_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            err = StringIO()
            with self.assertRaises(SystemExit) as caught:
                call_command(
                    "verify_backup", str(missing), stdout=StringIO(), stderr=err
                )
            self.assertEqual(caught.exception.code, 1)
            self.assertIn("not found", err.getvalue())
