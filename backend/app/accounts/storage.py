"""How much room an account's posts take, and the limit an admin may set on it."""
from __future__ import annotations

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Post, User
from .refusals import NotAllowed, Refusal
from .sharing import rights_of


class StorageLimitReached(Refusal):
    def __init__(self, limit: int):
        super().__init__(
            403,
            "storage_limit_reached",
            f"This account may use {_size(limit)}, and there is no room left for this. "
            "Uploads that are not posts yet take room too, for a week at most. "
            "Remove deleted posts for good to make room, or ask an admin for more.",
        )


def who_added() -> ColumnElement[int]:
    """The account a post counts for, whichever library it is in."""
    return func.coalesce(Post.added_by_id, Post.owner_id)


def counts_for(user_id: int) -> ColumnElement[bool]:
    """The posts whose files take the account's room."""
    return and_(who_added() == user_id, _takes_room(user_id))


def _takes_room(user_id: int | ColumnElement[int]) -> ColumnElement[bool]:
    """Whether a post counts for this account, which added it. What somebody else deleted from
    another's library does not: the account cannot make room by removing it."""
    return or_(Post.deleted_at.is_(None), Post.owner_id == user_id, Post.deleted_by_id == user_id)


async def storage_used(db: AsyncSession, user_id: int) -> int:
    """Bytes of the files of every post that counts for the account, and deleted ones as long as their file is kept."""
    return await db.scalar(
        select(func.coalesce(func.sum(Post.file_size), 0)).where(counts_for(user_id))
    )


async def own_deleted_posts(db: AsyncSession, user: User) -> ColumnElement[bool]:
    """Those that count for the account and that it may remove for good, as a condition for a query on posts."""
    return and_(
        counts_for(user.id), Post.deleted_at.is_not(None), (await rights_of(db, user)).restorable
    )


async def storage_of_deleted(db: AsyncSession, user: User) -> int:
    """The part of storage_used() that removing the deleted posts for good would give back."""
    return await db.scalar(
        select(func.coalesce(func.sum(Post.file_size), 0)).where(await own_deleted_posts(db, user))
    )


async def storage_used_by_all(db: AsyncSession) -> dict[int, int]:
    """storage_used() of every account that has posts."""
    rows = await db.execute(
        select(who_added(), func.sum(Post.file_size)).where(_takes_room(who_added())).group_by(who_added())
    )
    return dict(rows.tuples().all())


async def require_storage(db: AsyncSession, user_id: int, needed: int = 0) -> None:
    """Raise StorageLimitReached unless ``needed`` more bytes still fit within the account's limit.

    Asked early this only saves work. What counts is asking again once the post is
    written but not committed: nobody else can write then, so two uploads at once
    cannot both take the last room. An account that is being deleted gets nothing new.
    """
    limit, leaving_at = (await db.execute(select(User.storage_limit, User.leaving_at).where(User.id == user_id))).one()
    if leaving_at is not None:
        raise NotAllowed("This account is being deleted.")
    if limit is not None and await storage_used(db, user_id) + needed > limit:
        raise StorageLimitReached(limit)


async def require_storage_for(db: AsyncSession, post: Post) -> None:
    """require_storage() for a post that got larger, once that is written: of the account it counts for."""
    await require_storage(db, post.added_by_id or post.owner_id)


def _size(size: float) -> str:
    for unit in ("bytes", "KB", "MB"):
        if size < 1024:
            return f"{size:.4g} {unit}"
        size /= 1024
    return f"{size:.4g} GB"
