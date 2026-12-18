"""Tests for password reset request and confirmation."""

import re
from urllib.parse import parse_qs, urlparse

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User

PASSWORD = "Vault-9-River-2026!"
NEW_PASSWORD = "Harbor-7-Cedar-2026!"


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    FRONTEND_URL="http://frontend.test",
)
class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="trader@example.com", password=PASSWORD
        )

    def tearDown(self):
        cache.clear()

    def request_reset(self, email="trader@example.com"):
        return self.client.post(
            reverse("accounts:password-reset"), {"email": email}, format="json"
        )

    def extract_uid_token(self):
        body = mail.outbox[-1].body
        match = re.search(r"http://frontend\.test/reset-password\?(\S+)", body)
        self.assertIsNotNone(match)
        query = parse_qs(urlparse("http://frontend.test/reset-password?" + match.group(1)).query)
        return query["uid"][0], query["token"][0]

    def test_request_emails_reset_link(self):
        response = self.request_reset(email="TRADER@example.com")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["trader@example.com"])
        self.assertIn("http://frontend.test/reset-password?", mail.outbox[0].body)
        uid, token = self.extract_uid_token()
        self.assertTrue(uid)
        self.assertTrue(token)

    def test_request_unknown_email_has_same_answer_and_no_email(self):
        known = self.request_reset()
        self.assertEqual(len(mail.outbox), 1)
        mail.outbox.clear()

        unknown = self.request_reset(email="nobody@example.com")

        self.assertEqual(unknown.status_code, status.HTTP_200_OK)
        self.assertEqual(unknown.data, known.data)
        self.assertEqual(len(mail.outbox), 0)

    def test_inactive_user_gets_no_email(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.request_reset()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 0)

    def test_confirm_sets_new_password_and_token_stops_working(self):
        self.request_reset()
        uid, token = self.extract_uid_token()
        confirm_url = reverse("accounts:password-reset-confirm")

        response = self.client.post(
            confirm_url,
            {"uid": uid, "token": token, "new_password": NEW_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        login = self.client.post(
            reverse("accounts:login"),
            {"email": "trader@example.com", "password": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)

        # A used token no longer matches after the password changed.
        reused = self.client.post(
            confirm_url,
            {"uid": uid, "token": token, "new_password": "Cedar-8-Meadow-2026!"},
            format="json",
        )
        self.assertEqual(reused.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("token", reused.data)

    def test_confirm_rejects_bad_token_bad_uid_and_weak_password(self):
        self.request_reset()
        uid, token = self.extract_uid_token()
        confirm_url = reverse("accounts:password-reset-confirm")

        bad_token = self.client.post(
            confirm_url,
            {"uid": uid, "token": "bad-token", "new_password": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(bad_token.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("token", bad_token.data)

        bad_uid = self.client.post(
            confirm_url,
            {"uid": "not-a-valid-uid", "token": token, "new_password": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(bad_uid.status_code, status.HTTP_400_BAD_REQUEST)

        weak = self.client.post(
            confirm_url,
            {"uid": uid, "token": token, "new_password": "12345678"},
            format="json",
        )
        self.assertEqual(weak.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("new_password", weak.data)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))
