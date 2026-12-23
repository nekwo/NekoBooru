"""One tag, alias or category of a library, by its stored name."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import ColumnElement, Select, String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..core import among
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


async def alias_targets(db: AsyncSession, owner_id: int, names: Iterable[str]) -> dict[str, str]:
    """What those of these names that are aliases stand for."""
    found = await db.execute(
        select(TagAlias.alias_name, Tag.name)
        .join(Tag, Tag.id == TagAlias.target_id)
        .where(TagAlias.owner_id == owner_id, TagAlias.alias_name.in_(among(names)))
    )
    return dict(found.tuples().all())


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
    itself = select(Tag.id, when_made()).where(Tag.id == tag.id)
    return await _booru_excluding(db, tag.owner_id, itself, _merged_by(TagAlias.target_id == tag.id))


async def booru_closed_without_alias(db: AsyncSession, alias: TagAlias) -> PublishedBooru | None:
    """The same for an alias: it alone still tells what became of the tag that was merged into its target."""
    return await _booru_excluding(db, alias.owner_id, _merged_by(TagAlias.id == alias.id))


async def booru_showing_more_without(db: AsyncSession, tag: Tag) -> PublishedBooru | None:
    """The public booru of the tag's library that would let out the posts with this tag if it were deleted.

    It leaves them out by name alone: the library did not have the tag when it was excluded,
    and has it since, or an alias of that name (publishing/visibility.py).
    """
    aliases = await db.scalars(select(TagAlias.alias_name).where(TagAlias.target_id == tag.id))
    return await _booru_excluding_by_name(db, tag.owner_id, {tag.name, *aliases})


async def booru_showing_more_when_renamed(db: AsyncSession, tag: Tag) -> PublishedBooru | None:
    """The same for a tag that gets another name. Its aliases stay."""
    return await _booru_excluding_by_name(db, tag.owner_id, {tag.name})


async def booru_showing_more_without_alias(db: AsyncSession, alias: TagAlias) -> PublishedBooru | None:
    """The same for an alias, and the posts with the tag it stands for."""
    return await _booru_excluding_by_name(db, alias.owner_id, {alias.alias_name})


def _merged_by(which: ColumnElement[bool]) -> Select:
    return select(TagAlias.replaced_tag_id, TagAlias.replaced_tag_made).where(which, TagAlias.replaced_tag_id.is_not(None))


async def _booru_excluding(db: AsyncSession, owner_id: int, *going: Select) -> PublishedBooru | None:
    """The library's open booru, if it leaves out one of the tags selected as (id, when_made())."""
    booru = await _open_booru(db, owner_id)
    if booru is None:
        return None
    tags = {tag for each in going for tag in (await db.execute(each)).tuples()}
    return booru if any((tag_id, made) in tags for tag_id, made, _name in booru.excluded_tags) else None


async def _booru_excluding_by_name(db: AsyncSession, owner_id: int, names: set[str]) -> PublishedBooru | None:
    booru = await _open_booru(db, owner_id)
    return booru if booru and any(tag_id is None and name in names for tag_id, _, name in booru.excluded_tags) else None


async def _open_booru(db: AsyncSession, owner_id: int) -> PublishedBooru | None:
    return await db.scalar(
        select(PublishedBooru).where(PublishedBooru.owner_id == owner_id, PublishedBooru.enabled.is_(True))
    )
