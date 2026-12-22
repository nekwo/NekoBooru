"""How much room an account's posts take, and the limit an admin may set on it."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import async_session
from ..models import Post, User


class AccountLeaving(HTTPException):
    def __init__(self):
        message = "This account is being deleted."
        super().__init__(status_code=403, detail={"code": "not_allowed", "message": message})

    def __str__(self) -> str:
        return self.detail["message"]


class StorageLimitReached(HTTPException):
    def __init__(self, limit: int):
        super().__init__(
            status_code=403,
            detail={
                "code": "storage_limit_reached",
                "message": f"This account may use {_size(limit)}, and there is no room left for this. "
                "Delete posts to make room, or ask an admin for more.",
            },
        )

    def __str__(self) -> str:
        return self.detail["message"]


def who_added() -> ColumnElement[int]:
    """The account a post counts for."""
    return Post.owner_id


async def storage_used(db: AsyncSession, user_id: int) -> int:
    """Bytes of the files of every post the account added; deleted posts do not count."""
    return await db.scalar(
        select(func.coalesce(func.sum(Post.file_size), 0)).where(who_added() == user_id, Post.deleted_at.is_(None))
    )


async def storage_used_by_all(db: AsyncSession) -> dict[int, int]:
    """storage_used() of every account that has posts."""
    rows = await db.execute(
        select(who_added(), func.sum(Post.file_size)).where(Post.deleted_at.is_(None)).group_by(who_added())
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
        raise AccountLeaving
    if limit is not None and await storage_used(db, user_id) + needed > limit:
        raise StorageLimitReached(limit)


async def require_storage_left(user: User, needed: int = 0) -> None:
    """require_storage() before a file is taken in or fetched; at least some room has to be left."""
    if user.storage_limit is not None:
        async with async_session() as db:
            await require_storage(db, user.id, max(needed, 1))


def _size(size: float) -> str:
    for unit in ("bytes", "KB", "MB"):
        if size < 1024:
            return f"{size:.4g} {unit}"
        size /= 1024
    return f"{size:.4g} GB"
