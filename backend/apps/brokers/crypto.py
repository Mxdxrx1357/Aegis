"""Encrypt broker credentials at rest with a key derived from settings."""

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _key() -> bytes:
    raw = getattr(settings, "BROKER_ENCRYPTION_KEY", "") or settings.SECRET_KEY
    return base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())


def encrypt_credentials(data: dict) -> str:
    if not data:
        return ""
    payload = json.dumps(data).encode("utf-8")
    return Fernet(_key()).encrypt(payload).decode("utf-8")


def decrypt_credentials(token: str) -> dict:
    if not token:
        return {}
    try:
        return json.loads(Fernet(_key()).decrypt(token.encode("utf-8")))
    except (InvalidToken, ValueError):
        return {}
