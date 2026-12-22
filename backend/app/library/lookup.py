"""Finding stored posts, ready for Post.to_dict()."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Post, Tag


def select_posts():
    """SELECT posts with everything Post.to_dict() reads, which cannot be loaded later under async."""
    return select(Post).options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))


async def post_by_id(db: AsyncSession, post_id: int, owner_ids: list[int]) -> Post | None:
    result = await db.execute(select_posts().where(Post.id == post_id, Post.owner_id.in_(owner_ids)))
    return result.scalars().first()


async def post_by_sha256(db: AsyncSession, sha256: str, owner_ids: list[int] | None = None) -> Post | None:
    stmt = select_posts().where(Post.sha256 == sha256)
    if owner_ids is not None:
        stmt = stmt.where(Post.owner_id.in_(owner_ids))
    result = await db.execute(stmt)
    return result.scalars().first()
