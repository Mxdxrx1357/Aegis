from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

EMAIL = "bind@example.com"
PASSWORD = "Vault-9-River-2026!"
AGENT = "BrowserA/1.0"


class SessionBindingTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)
        self.client = Client()
        response = self.client.post(
            reverse("accounts:login"),
            {"email": EMAIL, "password": PASSWORD},
            content_type="application/json",
            HTTP_USER_AGENT=AGENT,
        )
        self.assertEqual(response.status_code, 200)
        # The first authenticated call records the tracked session row.
        self.assertEqual(self.me().status_code, 200)

    def me(self, **extra):
        extra.setdefault("HTTP_USER_AGENT", AGENT)
        return self.client.get(reverse("accounts:me"), **extra)

    @override_settings(SESSION_BIND_IP=False, SESSION_BIND_USER_AGENT=True)
    def test_ip_change_does_not_end_session_by_default(self):
        response = self.me(REMOTE_ADDR="10.1.2.3")
        self.assertEqual(response.status_code, 200)

    @override_settings(SESSION_BIND_IP=False, SESSION_BIND_USER_AGENT=True)
    def test_user_agent_change_ends_session(self):
        response = self.me(HTTP_USER_AGENT="AnotherBrowser/1.0")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "session_security_event")

    @override_settings(SESSION_BIND_IP=True, SESSION_BIND_USER_AGENT=True)
    def test_ip_binding_can_be_enabled(self):
        response = self.me(REMOTE_ADDR="10.1.2.3")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "session_security_event")

    @override_settings(SESSION_BIND_IP=False, SESSION_BIND_USER_AGENT=False)
    def test_both_bindings_can_be_disabled(self):
        response = self.me(REMOTE_ADDR="10.1.2.3", HTTP_USER_AGENT="Other/2.0")
        self.assertEqual(response.status_code, 200)
