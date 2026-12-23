from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import Update, delete, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..core import settings
from ..models import ApiToken, Session, User

# How stale Session.last_seen_at / ApiToken.last_used_at may get before a
# request rewrites it. Bumping them on every request turned each
# authenticated GET - every search, autocomplete keystroke and thumbnail -
# into a write transaction, serialized with every other writer and queued
# behind any background job's write lock for up to busy_timeout (30 s).
_ACTIVITY_WRITE_INTERVAL = timedelta(minutes=1)


async def create_session(db: AsyncSession, user_id: int, user_agent: str | None = None) -> str:
    """A new session; returns what the cookie holds, which is not kept."""
    session_id = secrets.token_urlsafe(32)
    now = datetime.utcnow()
    await db.execute(delete(Session).where(Session.expires_at < now))  # everybody's that are over
    db.add(
        Session(
            id=hash_token(session_id),
            user_id=user_id,
            expires_at=now + timedelta(days=settings.session_ttl_days),
            user_agent=(user_agent or "")[:255],
        )
    )
    await db.flush()
    return session_id


def get_session_user(db: DbSession, session_id: str) -> User | None:
    # One query: this runs before every request, each thumbnail's included.
    row = db.execute(
        select(User, Session).join(Session, Session.user_id == User.id).where(Session.id == hash_token(session_id))
    ).first()
    now = datetime.utcnow()
    if row is None or not row.User.is_active or row.Session.expires_at < now:
        return None
    if is_stale(row.Session.last_seen_at, now):
        record_activity(db, update(Session).where(Session.id == row.Session.id).values(last_seen_at=now))
    return row.User


async def revoke_session(db: AsyncSession, session_id: str) -> None:
    await db.execute(delete(Session).where(Session.id == hash_token(session_id)))


async def sign_out_everywhere(db: AsyncSession, user_id: int, keep_session: str | None = None) -> None:
    """End every session and API token of an account, except the one given."""
    kept = hash_token(keep_session or "")
    await db.execute(delete(Session).where(Session.user_id == user_id, Session.id != kept))
    await db.execute(delete(ApiToken).where(ApiToken.user_id == user_id))


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


async def generate_api_token(db: AsyncSession, user_id: int, label: str) -> tuple[ApiToken, str]:
    raw_token = secrets.token_urlsafe(32)
    token = ApiToken(user_id=user_id, label=label or "Extension", token_hash=hash_token(raw_token))
    db.add(token)
    await db.flush()
    return token, raw_token


def get_api_token_user(db: DbSession, raw_token: str) -> User | None:
    row = db.execute(
        select(User, ApiToken)
        .join(ApiToken, ApiToken.user_id == User.id)
        .where(ApiToken.token_hash == hash_token(raw_token))
    ).first()
    now = datetime.utcnow()
    if row is None or not row.User.is_active:
        return None
    if is_stale(row.ApiToken.last_used_at, now):
        record_activity(db, update(ApiToken).where(ApiToken.id == row.ApiToken.id).values(last_used_at=now))
    return row.User


async def revoke_api_token(db: AsyncSession, raw_token: str) -> bool:
    """End this one token; false when there is none like it."""
    ended = await db.execute(delete(ApiToken).where(ApiToken.token_hash == hash_token(raw_token)))
    return ended.rowcount > 0


def is_stale(recorded: datetime | None, now: datetime) -> bool:
    """Whether it is time to write down again that something is in use."""
    return recorded is None or now - recorded >= _ACTIVITY_WRITE_INTERVAL


def record_activity(db: DbSession, change: Update) -> None:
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
