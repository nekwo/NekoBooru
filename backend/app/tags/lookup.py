"""One tag, alias or category of a library, by its stored name."""
from __future__ import annotations

from sqlalchemy import ColumnElement, String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import PublishedBooru, Tag, TagAlias, TagCategory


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


async def booru_closed_without(db: AsyncSession, tag: Tag) -> PublishedBooru | None:
    """The public booru of the tag's library that would show nothing if the tag were deleted.

    It leaves out the posts with this tag, or with one that was merged into it, and could
    no longer tell which those are (publishing/visibility.py).
    """
    booru = await db.scalar(
        select(PublishedBooru).where(PublishedBooru.owner_id == tag.owner_id, PublishedBooru.enabled.is_(True))
    )
    if booru is None:
        return None
    itself = await db.execute(select(Tag.id, when_made()).where(Tag.id == tag.id))
    merged = await db.execute(
        select(TagAlias.replaced_tag_id, TagAlias.replaced_tag_made)
        .where(TagAlias.target_id == tag.id, TagAlias.replaced_tag_id.is_not(None))
    )
    going = {*itself.tuples(), *merged.tuples()}
    return booru if any((tag_id, made) in going for tag_id, made, _name in booru.excluded_tags) else None
