"""API tests for signup, login, logout and me endpoints."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User

PASSWORD = "Vault-9-River-2026!"
NEW_PASSWORD = "Harbor-7-Cedar-2026!"


class AuthApiTestCase(TestCase):
    def setUp(self):
        # Throttle counters live in the cache. Start each test with empty counters.
        cache.clear()
        self.client = APIClient()

    def tearDown(self):
        cache.clear()

    def signup(self, email="trader@example.com", password=PASSWORD, **extra):
        payload = {"email": email, "password": password, **extra}
        return self.client.post(reverse("accounts:signup"), payload, format="json")

    def login(self, email="trader@example.com", password=PASSWORD):
        payload = {"email": email, "password": password}
        return self.client.post(reverse("accounts:login"), payload, format="json")

    def make_user(self, email="trader@example.com", password=PASSWORD, **extra):
        return User.objects.create_user(email=email, password=password, **extra)


class SignupApiTests(AuthApiTestCase):
    def test_signup_creates_user_and_starts_session(self):
        response = self.signup(email="  Trader@Example.COM ", full_name="Test Trader")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["email"], "trader@example.com")
        self.assertEqual(response.data["full_name"], "Test Trader")
        self.assertIsInstance(response.data["id"], str)
        self.assertTrue(User.objects.filter(email="trader@example.com").exists())

        # The new user is signed in.
        me = self.client.get(reverse("accounts:me"))
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data["email"], "trader@example.com")

    def test_signup_does_not_expose_password(self):
        response = self.signup()

        self.assertNotIn("password", response.data)

    def test_signup_rejects_duplicate_email_case_insensitive(self):
        self.make_user(email="trader@example.com")
        response = self.signup(email="TRADER@example.com")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)
        self.assertEqual(response.data["email"][0].code, "email_taken")
        self.assertEqual(User.objects.count(), 1)

    def test_signup_rejects_weak_password(self):
        response = self.signup(password="12345678")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)
        self.assertEqual(User.objects.count(), 0)

    def test_signup_rejects_invalid_email(self):
        response = self.signup(email="not-an-email")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_signup_requires_password(self):
        response = self.client.post(
            reverse("accounts:signup"),
            {"email": "trader@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)


class LoginApiTests(AuthApiTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email="trader@example.com", full_name="Test Trader")

    def test_login_returns_user_and_starts_session(self):
        response = self.login()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "trader@example.com")
        self.assertEqual(response.data["full_name"], "Test Trader")
        self.assertNotIn("password", response.data)

        me = self.client.get(reverse("accounts:me"))
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data["email"], "trader@example.com")

    def test_login_email_is_case_insensitive(self):
        response = self.login(email="TRADER@example.com")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_login_rejects_wrong_password(self):
        response = self.login(password="Wrong-Password-99!")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "invalid_credentials")
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, status.HTTP_403_FORBIDDEN)

    def test_login_rejects_unknown_email_with_same_answer(self):
        wrong_password = self.login(password="Wrong-Password-99!")
        unknown_email = self.login(email="nobody@example.com")

        self.assertEqual(unknown_email.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(unknown_email.data, wrong_password.data)

    def test_login_rejects_inactive_user(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.login()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "invalid_credentials")

    def test_login_requires_email_and_password(self):
        response = self.client.post(reverse("accounts:login"), {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)
        self.assertIn("password", response.data)

    def test_login_rate_limited_per_email(self):
        for _ in range(5):
            response = self.login(password="Wrong-Password-99!")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        blocked = self.login(password="Wrong-Password-99!")

        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        # The real password is also blocked while the limit is active.
        self.assertEqual(self.login().status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_other_email_is_not_blocked_by_one_email_limit(self):
        for _ in range(5):
            self.login(password="Wrong-Password-99!")
        self.assertEqual(self.login().status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        other = self.make_user(email="other@example.com")
        response = self.login(email=other.email)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_login_rate_limited_per_ip_address(self):
        for index in range(10):
            response = self.login(email=f"user{index}@example.com", password="Wrong-Password-99!")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        blocked = self.login(email="user10@example.com", password="Wrong-Password-99!")

        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class LogoutApiTests(AuthApiTestCase):
    def setUp(self):
        super().setUp()
        self.make_user()

    def test_logout_clears_session(self):
        self.assertEqual(self.login().status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, status.HTTP_200_OK)

        response = self.client.post(reverse("accounts:logout"))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, status.HTTP_403_FORBIDDEN)

    def test_logout_requires_authentication(self):
        response = self.client.post(reverse("accounts:logout"))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class MeApiTests(AuthApiTestCase):
    def test_me_requires_authentication(self):
        response = self.client.get(reverse("accounts:me"))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_me_returns_current_user(self):
        user = self.make_user(email="trader@example.com", full_name="Test Trader")
        self.client.force_authenticate(user=user)

        response = self.client.get(reverse("accounts:me"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(user.id))
        self.assertEqual(response.data["email"], "trader@example.com")
        self.assertEqual(response.data["full_name"], "Test Trader")
        self.assertIn("date_joined", response.data)
        self.assertNotIn("password", response.data)
