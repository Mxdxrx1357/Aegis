"""Encrypt broker credentials at rest with rotating keys.

``BROKER_ENCRYPTION_KEY`` (or ``SECRET_KEY``) is the active key. Set
``BROKER_ENCRYPTION_KEYS`` to a comma-separated list with the new key first
and old keys after it. New data is encrypted with the first key, and old data
still decrypts with any key until ``rotate_broker_credentials`` re-encrypts it.
"""

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings


def _fernet_key(raw: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())


def _keys() -> list[bytes]:
    raw_keys = getattr(settings, "BROKER_ENCRYPTION_KEYS", "") or ""
    keys = [item.strip() for item in raw_keys.split(",") if item.strip()]
    if not keys:
        keys = [
            getattr(settings, "BROKER_ENCRYPTION_KEY", "") or settings.SECRET_KEY
        ]
    return [_fernet_key(raw) for raw in keys]


def _multi_fernet() -> MultiFernet:
    keys = _keys()
    return MultiFernet([Fernet(key) for key in keys])


def encrypt_credentials(data: dict) -> str:
    if not data:
        return ""
    payload = json.dumps(data).encode("utf-8")
    return _multi_fernet().encrypt(payload).decode("utf-8")


def decrypt_credentials(token: str) -> dict:
    if not token:
        return {}
    try:
        return json.loads(_multi_fernet().decrypt(token.encode("utf-8")))
    except (InvalidToken, ValueError):
        return {}


def rotate_token(token: str) -> tuple[str, bool]:
    """Re-encrypt one token with the active key. Return (token, changed)."""
    if not token:
        return token, False
    try:
        data = json.loads(_multi_fernet().decrypt(token.encode("utf-8")))
    except (InvalidToken, ValueError):
        return token, False
    rotated = _multi_fernet().encrypt(json.dumps(data).encode("utf-8")).decode("utf-8")
    return rotated, rotated != token


def credential_needs_rotation(token: str) -> bool:
    """True when the credential is encrypted with a non-primary key."""
    if not token:
        return False
    keys = _keys()
    if len(keys) <= 1:
        return False
    try:
        from cryptography.fernet import Fernet, InvalidToken

        Fernet(keys[0]).decrypt(token.encode("utf-8"))
        return False
    except (InvalidToken, ValueError):
        return True
