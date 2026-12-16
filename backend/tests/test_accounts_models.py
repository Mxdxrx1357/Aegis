"""Model tests for the custom user model."""

import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import User


def make_user(**overrides) -> User:
    data = {
        "email": "trader@example.com",
        "password": "correct-horse-battery",
        "full_name": "Test Trader",
    }
    data.update(overrides)
    password = data.pop("password")
    return User.objects.create_user(**data, password=password)


class UserModelTests(TestCase):
    def test_auth_user_model_is_accounts_user(self):
        self.assertIs(get_user_model(), User)

    def test_defaults_and_uuid_primary_key(self):
        user = make_user()

        self.assertIsInstance(user.id, uuid.UUID)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(str(user), "trader@example.com")
        self.assertIsNotNone(user.date_joined)
        self.assertIsNotNone(user.created_at)

    def test_password_is_hashed_not_stored_in_plain_text(self):
        user = make_user(password="correct-horse-battery")

        self.assertNotEqual(user.password, "correct-horse-battery")
        self.assertTrue(user.check_password("correct-horse-battery"))
        self.assertFalse(user.check_password("wrong-password"))

    def test_email_is_lowercased_and_trimmed(self):
        user = make_user(email="  Trader@Example.COM ")

        self.assertEqual(user.email, "trader@example.com")

    def test_create_user_requires_email(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(email="", password="x")

    def test_duplicate_email_is_rejected(self):
        make_user(email="trader@example.com")

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user(email="trader@example.com")

    def test_email_uniqueness_is_case_insensitive(self):
        make_user(email="trader@example.com")

        # Bypass the manager so the raw value reaches the database.
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(email="Trader@Example.com", password="x")

    def test_create_superuser_sets_flags(self):
        admin = User.objects.create_superuser(email="admin@example.com", password="admin-pass-123")

        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_active)

    def test_create_superuser_rejects_false_flags(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="admin@example.com", password="admin-pass-123", is_staff=False
            )
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="admin@example.com", password="admin-pass-123", is_superuser=False
            )

    def test_clean_lowercases_email(self):
        user = User(email="  Mixed@Case.COM ")
        user.clean()

        self.assertEqual(user.email, "mixed@case.com")

    def test_clean_rejects_invalid_email(self):
        user = User(email="not-an-email")
        with self.assertRaises(ValidationError) as ctx:
            user.full_clean()
        self.assertIn("email", ctx.exception.message_dict)

    def test_users_ordered_by_email(self):
        second = make_user(email="b@example.com")
        first = make_user(email="a@example.com")

        self.assertEqual(list(User.objects.all()), [first, second])
