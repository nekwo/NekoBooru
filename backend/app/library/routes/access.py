"""The post a request names, if its user may read or change it."""
from fastapi import HTTPException
from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ...accounts import rights_of, visible_to
from ...models import Post, User
from ..lookup import post_by_id, post_dict


async def visible_post(db: AsyncSession, user: User, post_id: int) -> Post:
    """The post, from this user's library or one shared with them; 404 otherwise, or once it is deleted."""
    post = await post_by_id(db, post_id, visible_to(Post.owner_id, user))
    if not post or post.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Post not found")
    return post


async def visible_post_dict(db: AsyncSession, user: User, post_id: int) -> dict:
    """visible_post() as the API shows it."""
    return await post_dict(db, user, await visible_post(db, user, post_id))


async def require_visible_post(db: AsyncSession, user: User, post_id: int) -> None:
    """404 unless the post is in this user's library or one shared with them."""
    await db.run_sync(check_visible_post, user, post_id)


def check_visible_post(db: Session, user: User, post_id: int) -> None:
    """require_visible_post() for work inside for_signed_in_user()."""
    _check_post(db, post_id, visible_to(Post.owner_id, user))


async def require_changeable_post(db: AsyncSession, user: User, post_id: int) -> None:
    """404 unless this user may change the post, as Rights says."""
    await db.run_sync(_check_post, post_id, (await rights_of(db, user)).posts)


def _check_post(db: Session, post_id: int, allowed: ColumnElement[bool]) -> None:
    found = db.execute(select(Post.id).where(Post.id == post_id, Post.deleted_at.is_(None), allowed))
    if found.first() is None:
        raise HTTPException(status_code=404, detail="Post not found")
