from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta

from sqlalchemy import Update, delete, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..core import settings
from ..models import ApiToken, Session, User

_PBKDF2_ITERATIONS = 600_000
_PBKDF2_ALGO = "sha256"
# How stale Session.last_seen_at / ApiToken.last_used_at may get before a
# request rewrites it. Bumping them on every request turned each
# authenticated GET - every search, autocomplete keystroke and thumbnail -
# into a write transaction, serialized with every other writer and queued
# behind any background job's write lock for up to busy_timeout (30 s).
_ACTIVITY_WRITE_INTERVAL = timedelta(minutes=1)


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


async def create_session(db: AsyncSession, user_id: int, user_agent: str | None = None) -> str:
    session_id = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(days=settings.session_ttl_days)
    db.add(
        Session(
            id=session_id,
            user_id=user_id,
            expires_at=expires_at,
            user_agent=(user_agent or "")[:255],
        )
    )
    await db.flush()
    return session_id


def get_session_user(db: DbSession, session_id: str) -> User | None:
    # One query: this runs before every request, each thumbnail's included.
    row = db.execute(
        select(User, Session).join(Session, Session.user_id == User.id).where(Session.id == session_id)
    ).first()
    now = datetime.utcnow()
    if row is None or not row.User.is_active or row.Session.expires_at < now:
        return None
    if _is_stale(row.Session.last_seen_at, now):
        _record_activity(db, update(Session).where(Session.id == session_id).values(last_seen_at=now))
    return row.User


async def revoke_session(db: AsyncSession, session_id: str) -> None:
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalars().first()
    if session is not None:
        await db.delete(session)


async def sign_out_everywhere(db: AsyncSession, user_id: int, keep_session: str | None = None) -> None:
    """End every session and API token of an account, except the one given."""
    await db.execute(delete(Session).where(Session.user_id == user_id, Session.id != (keep_session or "")))
    await db.execute(delete(ApiToken).where(ApiToken.user_id == user_id))


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


async def generate_api_token(db: AsyncSession, user_id: int, label: str) -> tuple[ApiToken, str]:
    raw_token = secrets.token_urlsafe(32)
    token = ApiToken(user_id=user_id, label=label or "Extension", token_hash=_hash_token(raw_token))
    db.add(token)
    await db.flush()
    return token, raw_token


def get_api_token_user(db: DbSession, raw_token: str) -> User | None:
    row = db.execute(
        select(User, ApiToken)
        .join(ApiToken, ApiToken.user_id == User.id)
        .where(ApiToken.token_hash == _hash_token(raw_token))
    ).first()
    now = datetime.utcnow()
    if row is None or not row.User.is_active:
        return None
    if _is_stale(row.ApiToken.last_used_at, now):
        _record_activity(db, update(ApiToken).where(ApiToken.id == row.ApiToken.id).values(last_used_at=now))
    return row.User


def _is_stale(recorded: datetime | None, now: datetime) -> bool:
    return recorded is None or now - recorded >= _ACTIVITY_WRITE_INTERVAL


def _record_activity(db: DbSession, change: Update) -> None:
    """Best effort: while something else is writing, a later request records it instead."""
    db.expunge_all()  # or a rollback would forget the user just read
    db.execute(text("PRAGMA busy_timeout=0"))
    try:
        db.execute(change.execution_options(synchronize_session=False))
        db.commit()
    except OperationalError:
        db.rollback()
    finally:
        db.execute(text("PRAGMA busy_timeout=5000"))
