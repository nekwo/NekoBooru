"""One tag, alias or category of a library, by its stored name."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Tag, TagAlias, TagCategory


async def tag_named(db: AsyncSession, owner_id: int, name: str) -> Tag | None:
    found = await db.execute(select(Tag).where(Tag.name == name, Tag.owner_id == owner_id))
    return found.scalars().first()


async def alias_named(db: AsyncSession, owner_id: int, name: str) -> TagAlias | None:
    """The alias with its target loaded."""
    found = await db.execute(
        select(TagAlias)
        .options(selectinload(TagAlias.target))
        .where(TagAlias.alias_name == name, TagAlias.owner_id == owner_id)
    )
    return found.scalars().first()


async def category_named(db: AsyncSession, owner_id: int, name: str) -> TagCategory | None:
    found = await db.execute(
        select(TagCategory).where(TagCategory.name == name, TagCategory.owner_id == owner_id)
    )
    return found.scalars().first()
