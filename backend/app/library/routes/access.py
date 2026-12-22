"""The post a request names, if its user may read or change it."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ...accounts import read_visible_owner_ids, visible_owner_ids
from ...models import Post, User
from ..lookup import post_by_id


async def visible_post(db: AsyncSession, user: User, post_id: int) -> Post:
    """The post, from this user's library or one shared with them; 404 otherwise, or once it is deleted."""
    post = await post_by_id(db, post_id, await visible_owner_ids(db, user))
    if not post or post.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Post not found")
    return post


async def require_visible_post(db: AsyncSession, user: User, post_id: int) -> None:
    """404 unless the post is in this user's library or one shared with them."""
    await db.run_sync(check_visible_post, user, post_id)


def check_visible_post(db: Session, user: User, post_id: int) -> None:
    """require_visible_post() for work inside for_signed_in_user()."""
    _check_post(db, post_id, read_visible_owner_ids(db, user))


async def require_own_post(db: AsyncSession, user: User, post_id: int) -> None:
    """404 unless the post is this user's own: a shared library is read-only."""
    await db.run_sync(_check_post, post_id, [user.id])


def _check_post(db: Session, post_id: int, owner_ids: list[int]) -> None:
    found = db.execute(
        select(Post.id).where(Post.id == post_id, Post.owner_id.in_(owner_ids), Post.deleted_at.is_(None))
    )
    if found.first() is None:
        raise HTTPException(status_code=404, detail="Post not found")
