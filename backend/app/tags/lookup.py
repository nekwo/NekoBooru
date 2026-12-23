"""One tag, alias or category of a library, by its stored name."""
from __future__ import annotations

from sqlalchemy import ColumnElement, String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Tag, TagAlias, TagCategory


def when_made(tag=Tag) -> ColumnElement[str]:
    """What tells a tag from a later one with its id: SQLite gives that of the newest, once deleted, to the next.

    As the text in the database, for older versions wrote dates in other ways.
    """
    return cast(tag.created_at, String)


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
