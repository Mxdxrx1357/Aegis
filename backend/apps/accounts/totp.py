"""Small RFC 6238 time-based one-time password helpers using the standard library."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse


def generate_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decode_secret(secret: str) -> bytes:
    normalized = (secret or "").strip().upper()
    normalized += "=" * ((8 - len(normalized) % 8) % 8)
    return base64.b32decode(normalized)


def totp_code(secret: str, *, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    counter = int((time.time() if at is None else at) // step)
    digest = hmac.new(
        _decode_secret(secret), struct.pack(">Q", counter), hashlib.sha1
    ).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**digits)).zfill(digits)


def verify_totp(
    secret: str, code: str, *, at: float | None = None, window: int = 1
) -> bool:
    code = (code or "").strip()
    if len(code) != 6 or not code.isdigit():
        return False
    current = time.time() if at is None else at
    for offset in range(-window, window + 1):
        expected = totp_code(secret, at=current + offset * 30)
        if hmac.compare_digest(expected, code):
            return True
    return False


def provisioning_uri(*, email: str, secret: str, issuer: str = "Aegis") -> str:
    label = urllib.parse.quote(f"{issuer}:{email}")
    query = urllib.parse.urlencode(
        {"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": 6, "period": 30}
    )
    return f"otpauth://totp/{label}?{query}"


def new_recovery_codes(count: int = 8) -> list[str]:
    return [secrets.token_hex(5) for _ in range(count)]


def hash_recovery_code(code: str) -> str:
    return hashlib.sha256((code or "").strip().lower().encode("utf-8")).hexdigest()
