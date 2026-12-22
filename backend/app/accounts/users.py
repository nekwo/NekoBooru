"""Adding accounts, and what a new account starts with."""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (
    AutoTagJob,
    Favorite,
    Pool,
    Post,
    SyncLog,
    Tag,
    TagAlias,
    TagCategory,
    UploadJob,
    User,
    ensure_default_categories,
)
from .auth import sign_out_everywhere
from .passwords import hash_new_password

# Whose something is. Empty only in a database from before there were accounts.
_OWNER_COLUMNS = (
    Post.owner_id,
    Pool.owner_id,
    UploadJob.owner_id,
    AutoTagJob.owner_id,
    Favorite.user_id,
    Tag.owner_id,
    TagCategory.owner_id,
    TagAlias.owner_id,
    SyncLog.user_id,
)


async def has_any_user(db: AsyncSession) -> bool:
    return bool((await db.execute(select(func.count(User.id)))).scalar())


async def add_first_admin(db: AsyncSession, username: str, password: str) -> User:
    """The account an install starts with. Everything already in the database becomes its library."""
    admin = await _add(db, username, password, is_admin=True)
    # Before the default categories, or the old ones would come as a second set.
    for column in _OWNER_COLUMNS:
        await db.execute(update(column.class_).where(column.is_(None)).values({column: admin.id}))
    await ensure_default_categories(db, admin.id)
    return admin


async def add_user(db: AsyncSession, username: str, password: str, *, is_admin: bool) -> User:
    user = await _add(db, username, password, is_admin=is_admin)
    await ensure_default_categories(db, user.id)
    return user


async def set_password(db: AsyncSession, user: User, password: str, *, keep_session: str | None = None) -> None:
    """Give an account a new password and end what the old one opened, except the session given."""
    user.password_hash = await hash_new_password(password)
    await sign_out_everywhere(db, user.id, keep_session=keep_session)


async def _add(db: AsyncSession, username: str, password: str, *, is_admin: bool) -> User:
    # Before the insert: a write holds the database, and hashing takes its time.
    password_hash = await hash_new_password(password)
    user = User(username=username, password_hash=password_hash, is_admin=is_admin, is_active=True)
    db.add(user)
    await db.flush()
    return user
