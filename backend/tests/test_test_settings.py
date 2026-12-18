from django.conf import settings
from django.test import SimpleTestCase


class TestSettingsTests(SimpleTestCase):
    def test_fast_password_hasher_is_active_during_tests(self):
        self.assertIn(
            "django.contrib.auth.hashers.MD5PasswordHasher",
            settings.PASSWORD_HASHERS,
        )
