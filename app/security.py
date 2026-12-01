"""Small local demo credential helpers; state-changing routes never return PIN data."""

import hmac
from hashlib import pbkdf2_hmac, sha256

PIN_ITERATIONS = 260_000


def _salt_for(user_name: str) -> bytes:
    return b"power-monitor-demo:" + user_name.strip().casefold().encode("utf-8")


def hash_pin(pin: str, user_name: str) -> str:
    salt = _salt_for(user_name)
    digest = pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PIN_ITERATIONS)
    return digest.hex()


def verify_pin(pin: str, user_name: str, encoded: str) -> bool:
    if not isinstance(encoded, str):
        return False
    if len(encoded) == 64:
        try:
            expected = bytes.fromhex(encoded)
        except ValueError:
            return False
        actual = pbkdf2_hmac("sha256", pin.encode("utf-8"), _salt_for(user_name), PIN_ITERATIONS)
        if hmac.compare_digest(actual, expected):
            return True
        # Existing starter databases used an unsalted SHA-256 hash. The caller
        # replaces it with PBKDF2 on the next successful authenticated write.
        legacy = sha256(pin.encode("utf-8")).hexdigest()
        return hmac.compare_digest(legacy, encoded)
    return False
