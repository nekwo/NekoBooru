"""The post a request names, if its user may read or change it."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import visible_owner_ids
from ...models import Post, User


async def require_visible_post(db: AsyncSession, user: User, post_id: int, *, include_deleted: bool = False) -> None:
    """404 unless the post is in this user's library or one shared with them."""
    await _require_post(db, post_id, await visible_owner_ids(db, user), include_deleted)


async def require_own_post(db: AsyncSession, user: User, post_id: int, *, include_deleted: bool = False) -> None:
    """404 unless the post is this user's own: a shared library is read-only."""
    await _require_post(db, post_id, [user.id], include_deleted)


async def _require_post(db: AsyncSession, post_id: int, owner_ids: list[int], include_deleted: bool) -> None:
    stmt = select(Post.id).where(Post.id == post_id, Post.owner_id.in_(owner_ids))
    if not include_deleted:
        stmt = stmt.where(Post.deleted_at.is_(None))
    if (await db.execute(stmt)).first() is None:
        raise HTTPException(status_code=404, detail="Post not found")
