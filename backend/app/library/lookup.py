"""Finding stored posts."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Post, Tag


async def post_by_sha256(db: AsyncSession, sha256: str, owner_ids: list[int] | None = None) -> Post | None:
    stmt = (
        select(Post)
        .options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))
        .where(Post.sha256 == sha256)
    )
    if owner_ids is not None:
        stmt = stmt.where(Post.owner_id.in_(owner_ids))
    result = await db.execute(stmt)
    return result.scalars().first()
