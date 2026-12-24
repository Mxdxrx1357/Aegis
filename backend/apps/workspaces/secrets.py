"""Encrypt workspace secrets such as OIDC client secrets at rest.

``AEGIS_SECRET_ENCRYPTION_KEYS`` is a comma-separated key list, newest first.
If it is empty, the broker encryption keys or Django ``SECRET_KEY`` are used.
Plain values that are not valid encrypted tokens are returned unchanged so old
rows still work until the data migration encrypts them.
"""

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings


def _fernet_key(raw: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())


def _keys() -> list[bytes]:
    for setting_name in (
        "SECRET_ENCRYPTION_KEYS",
        "BROKER_ENCRYPTION_KEYS",
    ):
        raw_keys = getattr(settings, setting_name, "") or ""
        keys = [item.strip() for item in raw_keys.split(",") if item.strip()]
        if keys:
            return [_fernet_key(raw) for raw in keys]
    return [_fernet_key(settings.SECRET_KEY)]


def _multi_fernet() -> MultiFernet:
    return MultiFernet([Fernet(key) for key in _keys()])


def encrypt_secret(value: str) -> str:
    value = str(value or "")
    if not value:
        return ""
    payload = json.dumps({"secret": value}).encode("utf-8")
    return _multi_fernet().encrypt(payload).decode("utf-8")


def secret_is_encrypted(value: str) -> bool:
    if not value:
        return False
    try:
        _multi_fernet().decrypt(value.encode("utf-8"))
        return True
    except (InvalidToken, ValueError):
        return False


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    try:
        data = json.loads(_multi_fernet().decrypt(value.encode("utf-8")))
        return str(data.get("secret", ""))
    except (InvalidToken, ValueError, AttributeError):
        return value
