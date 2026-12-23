"""Adding accounts, and what a new account starts with."""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (
    AutoTagJob,
    BooruFollow,
    BooruGrant,
    Favorite,
    HiddenBooru,
    PieceUpload,
    Pool,
    Post,
    PublishedBooru,
    SavedBooru,
    SyncLog,
    Tag,
    TagAlias,
    TagCategory,
    UploadJob,
    User,
    ensure_default_categories,
)
from .auth import sign_out_everywhere
from .new_accounts import give_start
from .passwords import hash_new_password
from .usernames import UsernameTaken, clean_username, refuse_taken

# Whose something is. Empty only in a database from before there were accounts.
# What names another of these comes before it, so that they can be deleted in this order.
OWNER_COLUMNS = (
    UploadJob.owner_id,
    PieceUpload.owner_id,
    AutoTagJob.owner_id,
    Favorite.user_id,
    Pool.owner_id,
    Post.owner_id,
    TagAlias.owner_id,
    Tag.owner_id,
    TagCategory.owner_id,
    SyncLog.user_id,
    PublishedBooru.owner_id,
    BooruGrant.owner_id,
    BooruFollow.owner_id,
    SavedBooru.owner_id,
    HiddenBooru.owner_id,
)


async def has_any_user(db: AsyncSession) -> bool:
    return bool((await db.execute(select(func.count(User.id)))).scalar())


async def add_first_admin(db: AsyncSession, username: str, password: str) -> User:
    """The account an install starts with. Everything already in the database becomes its library."""
    admin = await new_user(username, password, is_admin=True)
    db.add(admin)
    await db.flush()
    # Before the default categories, or the old ones would come as a second set.
    for column in OWNER_COLUMNS:
        await db.execute(update(column.class_).where(column.is_(None)).values({column: admin.id}))
    await ensure_default_categories(db, admin.id)
    return admin


async def new_user(username: str, password: str, *, is_admin: bool = False) -> User:
    """An account for save_new_user(), its name and password checked.

    A step of its own because hashing takes its time, and saving holds the database.
    """
    name = clean_username(username)
    user = User(username=name, password_hash=await hash_new_password(password), is_admin=is_admin, is_active=True)
    if not is_admin:
        give_start(user)
    return user


async def save_new_user(db: AsyncSession, user: User) -> None:
    """Add the account and commit, with whatever else is in the transaction; raises UsernameTaken."""
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise UsernameTaken from exc
    # From here on this is the only writer, so nobody adds a name like it meanwhile.
    await refuse_taken(db, user.username, user.id)
    await ensure_default_categories(db, user.id)
    await db.commit()


async def set_password(db: AsyncSession, user: User, password: str, *, keep_session: str | None = None) -> None:
    """Give an account a new password and end what the old one opened, except the session given."""
    user.password_hash = await hash_new_password(password)
    await sign_out_everywhere(db, user.id, keep_session=keep_session)
