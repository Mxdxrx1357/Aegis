"""Tests for the transactional email outbox and retry worker."""

import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import request_email_verification, request_password_reset
from apps.mailer.models import QueuedEmail
from apps.mailer.services import process_due_queued_emails, send_email_reliably
from apps.workspaces.models import Membership
from apps.workspaces.services import (
    accept_workspace_invitation,
    create_workspace,
    create_workspace_invitation,
)

PASSWORD = "Vault-9-River-2026!"


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_OUTBOX_MAX_ATTEMPTS=3,
    EMAIL_OUTBOX_RETRY_BASE_SECONDS=60,
    EMAIL_OUTBOX_RETRY_MAX_SECONDS=3600,
)
class EmailOutboxTests(TestCase):
    def setUp(self):
        mail.outbox = []
        self.now = timezone.now()

    def test_immediate_delivery_marks_email_sent(self):
        queued = send_email_reliably(
            to=["trader@example.com"],
            subject="Hello",
            body="Body text.",
            kind="test",
            now=self.now,
        )
        queued.refresh_from_db()
        self.assertEqual(queued.status, QueuedEmail.Status.SENT)
        self.assertEqual(queued.attempt_count, 1)
        self.assertIsNotNone(queued.sent_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["trader@example.com"])

    def test_failed_email_is_queued_and_retried_when_due(self):
        with patch(
            "apps.mailer.services.send_mail", side_effect=RuntimeError("smtp down")
        ):
            queued = send_email_reliably(
                to=["trader@example.com"],
                subject="Hello",
                body="Body text.",
                kind="test",
                now=self.now,
            )
        queued.refresh_from_db()
        self.assertEqual(queued.status, QueuedEmail.Status.PENDING)
        self.assertEqual(queued.attempt_count, 1)
        self.assertEqual(queued.next_attempt_at, self.now + timedelta(seconds=60))
        self.assertIn("smtp down", queued.last_error)
        self.assertEqual(len(mail.outbox), 0)

        not_due = process_due_queued_emails(now=self.now + timedelta(seconds=30))
        self.assertEqual(not_due["processed"], 0)

        with patch("apps.mailer.services.send_mail", return_value=1) as sender:
            result = process_due_queued_emails(now=self.now + timedelta(seconds=60))
        self.assertEqual(result, {"processed": 1, "sent": 1, "pending": 0, "failed": 0})
        queued.refresh_from_db()
        self.assertEqual(queued.status, QueuedEmail.Status.SENT)
        self.assertEqual(queued.attempt_count, 2)
        self.assertIsNotNone(queued.sent_at)
        sender.assert_called_once()

    def test_email_marks_failed_after_max_attempts(self):
        with patch(
            "apps.mailer.services.send_mail", side_effect=RuntimeError("smtp down")
        ):
            queued = send_email_reliably(
                to=["trader@example.com"],
                subject="Hello",
                body="Body text.",
                kind="test",
                now=self.now,
            )
            second = process_due_queued_emails(
                now=self.now + timedelta(seconds=60)
            )
            self.assertEqual(second["pending"], 1)
            result = process_due_queued_emails(
                now=self.now + timedelta(seconds=180)
            )
        self.assertEqual(result["failed"], 1)
        queued.refresh_from_db()
        self.assertEqual(queued.status, QueuedEmail.Status.FAILED)
        self.assertEqual(queued.attempt_count, 3)
        self.assertIsNone(queued.next_attempt_at)
        with patch("apps.mailer.services.send_mail") as sender:
            later = process_due_queued_emails(now=self.now + timedelta(days=1))
        self.assertEqual(later["processed"], 0)
        sender.assert_not_called()

    def test_invitation_survives_smtp_failure_and_retry_sends_link(self):
        owner = User.objects.create_user(email="owner@example.com", password=PASSWORD)
        workspace = create_workspace(name="Desk", owner=owner)
        with patch(
            "apps.mailer.services.send_mail", side_effect=RuntimeError("smtp down")
        ):
            invitation = create_workspace_invitation(
                workspace=workspace,
                email="invited@example.com",
                role=Membership.Role.MEMBER,
                actor=owner,
            )
        self.assertTrue(
            QueuedEmail.objects.filter(
                kind="workspace_invitation",
                status=QueuedEmail.Status.PENDING,
            ).exists()
        )
        queued = QueuedEmail.objects.get(kind="workspace_invitation")
        token = re.search(r"token=([^\s]+)", queued.body).group(1)
        invited = User.objects.create_user(
            email="invited@example.com", password=PASSWORD
        )
        membership, created = accept_workspace_invitation(token=token, user=invited)[1:]
        self.assertTrue(created)
        self.assertEqual(membership.role, Membership.Role.MEMBER)

        with patch("apps.mailer.services.send_mail", return_value=1):
            result = process_due_queued_emails(
                now=timezone.now() + timedelta(minutes=5)
            )
        self.assertEqual(result["sent"], 1)
        queued.refresh_from_db()
        self.assertEqual(queued.status, QueuedEmail.Status.SENT)

    def test_password_reset_and_verification_use_outbox(self):
        user = User.objects.create_user(email="trader@example.com", password=PASSWORD)
        with patch(
            "apps.mailer.services.send_mail", side_effect=RuntimeError("smtp down")
        ):
            self.assertTrue(request_password_reset(email=user.email))
        queued = QueuedEmail.objects.get(kind="password_reset")
        self.assertEqual(queued.status, QueuedEmail.Status.PENDING)
        self.assertIn("/reset-password?", queued.body)

        user.email_verified = False
        user.save(update_fields=["email_verified"])
        with patch(
            "apps.mailer.services.send_mail", side_effect=RuntimeError("smtp down")
        ):
            request_email_verification(user)
        verification = QueuedEmail.objects.get(kind="email_verification")
        self.assertEqual(verification.status, QueuedEmail.Status.PENDING)
        self.assertIn("/verify-email?token=", verification.body)

    def test_empty_recipient_list_is_rejected(self):
        with self.assertRaises(ValueError):
            send_email_reliably(to=[], subject="No one", body="Body", kind="test")
