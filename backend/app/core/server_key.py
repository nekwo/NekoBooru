"""This server's own key (Ed25519), with which it signs what it tells other servers.

It is made when it is first needed and stays in a file beside the settings, so that a
backup of those has it too. Without the ``cryptography`` package there is no key: the
server runs, but signs nothing and believes no signature.
"""
from __future__ import annotations

import base64
import binascii
import functools
import logging
import os
import threading
import uuid
from pathlib import Path

from .config import settings

logger = logging.getLogger(__name__)

_making = threading.Lock()


class NoServerKey(RuntimeError):
    """There is none, and none can be made. Whatever needs it cannot be done."""


def sign(message: bytes) -> tuple[str, str]:
    """The signature and the public key it goes with, both as text. Raises NoServerKey."""
    key = _own_key()
    return _text(key.sign(message)), _text(key.public_key().public_bytes_raw())


def is_signed_by(public_key: str, signature: str, message: bytes) -> bool:
    """Whether the holder of this key signed exactly this. Raises NoServerKey where that cannot be told."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:
        raise NoServerKey("The cryptography package is not installed.") from exc
    try:
        Ed25519PublicKey.from_public_bytes(_bytes(public_key)).verify(_bytes(signature), message)
    except (InvalidSignature, ValueError):
        return False
    return True


def public_key() -> str | None:
    """The half that everybody may know; None where there is no key."""
    try:
        return _text(_own_key().public_key().public_bytes_raw())
    except NoServerKey as exc:
        _tell_once(str(exc))
        return None


@functools.cache
def _tell_once(why: str) -> None:
    logger.warning("This server has no key: %s", why)


def _own_key():
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError as exc:
        raise NoServerKey("The cryptography package is not installed.") from exc
    file = settings.config_file.parent / "server.key"
    try:
        with _making:
            if not file.exists():
                _save(file, Ed25519PrivateKey.generate().private_bytes_raw())
            return Ed25519PrivateKey.from_private_bytes(_bytes(file.read_text(encoding="ascii").strip()))
    except (OSError, ValueError) as exc:
        # Never replaced by itself: other servers know this one by its key.
        raise NoServerKey(f"The file {file.name} cannot be read or written: {exc}") from exc


def _save(file: Path, private: bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_name(f"{file.name}.{uuid.uuid4().hex}.tmp")
    try:
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as out:
            out.write(_text(private))
        new.replace(file)
    finally:
        new.unlink(missing_ok=True)


def _text(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _bytes(text: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("not base64") from exc
