"""Rate limits for authentication endpoints.

Rates come from ``REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`` in settings.
Login is limited twice: per client IP address and per email address. The email
is hashed before it becomes part of a cache key.
"""

import hashlib

from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle


class LoginIPThrottle(AnonRateThrottle):
    scope = "auth_login_ip"


class LoginEmailThrottle(SimpleRateThrottle):
    scope = "auth_login_email"

    def get_cache_key(self, request, view):
        data = request.data if isinstance(request.data, dict) else {}
        email = str(data.get("email", "")).strip().lower()
        if not email:
            return None
        ident = hashlib.sha256(email.encode("utf-8")).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class SignupThrottle(AnonRateThrottle):
    scope = "auth_signup"


class PasswordResetThrottle(AnonRateThrottle):
    scope = "auth_password_reset"
