"""How passwords are stored and checked."""
from __future__ import annotations

import hashlib
import hmac
import os

_PBKDF2_ITERATIONS = 600_000
_PBKDF2_ALGO = "sha256"


def hash_password(raw: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(_PBKDF2_ALGO, raw.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_{_PBKDF2_ALGO}${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(raw: str, stored: str) -> bool:
    try:
        algo_label, iterations_str, salt_hex, digest_hex = stored.split("$")
        algo = algo_label.split("_", 1)[1]
        iterations = int(iterations_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, IndexError):
        return False
    candidate = hashlib.pbkdf2_hmac(algo, raw.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)
