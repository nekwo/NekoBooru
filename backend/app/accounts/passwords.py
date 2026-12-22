"""How passwords are stored and checked.

Both take a good part of a second on purpose, so the server does them through
``hash_new_password`` and ``password_matches``, in threads of their own.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException

MIN_PASSWORD_LENGTH = 8

_PBKDF2_ITERATIONS = 600_000
_PBKDF2_ALGO = "sha256"
# Checked when nobody has the name, so that the wait does not tell which names exist.
_NOBODY = f"pbkdf2_{_PBKDF2_ALGO}${_PBKDF2_ITERATIONS}${'00' * 16}${'00' * 32}"
# Few, so that a flood of sign-ins leaves the machine's other cores alone.
_threads = ThreadPoolExecutor(max_workers=2, thread_name_prefix="passwords")


class PasswordTooShort(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=422,
            detail={
                "code": "password_too_short",
                "message": f"A password needs at least {MIN_PASSWORD_LENGTH} characters.",
            },
        )


def hash_password(raw: str) -> str:
    """How a new password is stored. Every way to set one comes through here, so this is where a short one stops."""
    if len(raw) < MIN_PASSWORD_LENGTH:
        raise PasswordTooShort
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


async def hash_new_password(raw: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_threads, hash_password, raw)


async def password_matches(raw: str, stored: str | None) -> bool:
    """Whether this is the password; ``None`` stands for an account that does not exist."""
    return await asyncio.get_running_loop().run_in_executor(_threads, verify_password, raw, stored or _NOBODY)
