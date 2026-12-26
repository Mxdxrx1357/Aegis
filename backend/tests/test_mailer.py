from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.mailer.models import QueuedEmail
from apps.mailer.services import (
    deliver_queued_email,
    process_due_queued_emails,
    send_email_reliably,
)


class MailerTests(TestCase):
    def test_send_email_reliably_sends_and_marks_sent(self):
        with patch("apps.mailer.services.send_mail") as mock_send:
            mock_send.return_value = 1
            email = send_email_reliably(
                to="user@example.com",
                subject="Hi",
                body="Body",
                kind="test",
            )
        self.assertEqual(email.status, QueuedEmail.Status.SENT)
        self.assertEqual(email.attempt_count, 1)
        mock_send.assert_called_once()

    def test_send_email_reliably_keeps_pending_on_failure(self):
        with patch("apps.mailer.services.send_mail", side_effect=RuntimeError("smtp down")):
            email = send_email_reliably(
                to="user@example.com",
                subject="Hi",
                body="Body",
            )
        self.assertEqual(email.status, QueuedEmail.Status.PENDING)
        self.assertIn("smtp down", email.last_error)
        self.assertIsNotNone(email.next_attempt_at)

    def test_deliver_queued_email_marks_failed_after_max_attempts(self):
        email = QueuedEmail.objects.create(
            recipients=["user@example.com"],
            subject="Hi",
            body="Body",
            max_attempts=1,
            next_attempt_at=timezone.now(),
        )
        with patch("apps.mailer.services.send_mail", side_effect=RuntimeError("nope")):
            ok = deliver_queued_email(email)
        self.assertFalse(ok)
        email.refresh_from_db()
        self.assertEqual(email.status, QueuedEmail.Status.FAILED)

    def test_process_due_queued_emails_retries_pending(self):
        QueuedEmail.objects.create(
            recipients=["user@example.com"],
            subject="Hi",
            body="Body",
            status=QueuedEmail.Status.PENDING,
            next_attempt_at=timezone.now(),
            max_attempts=3,
        )
        with patch("apps.mailer.services.send_mail") as mock_send:
            mock_send.return_value = 1
            result = process_due_queued_emails()
        self.assertEqual(result["processed"], 1)
        self.assertEqual(result["sent"], 1)