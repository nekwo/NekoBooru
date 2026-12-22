"""Finding tags by a part of their name."""
from __future__ import annotations

from sqlalchemy import case, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..accounts import visible_owner_ids
from ..boorus import booru_suggest_enabled, suggest_tags
from ..core import normalize_tag
from ..models import Tag, TagCategory, User


def _escape_like(value: str) -> str:
    """Escape user text for SQL LIKE patterns that use backslash escaping."""
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


async def search_tags(
    db: AsyncSession, owner_ids: list[int], q: str, page: int, limit: int, sort: str, order: str
) -> tuple[list[Tag], int]:
    """One page of the tags whose name contains ``q``, and how many there are in all."""
    conditions = [Tag.owner_id.in_(owner_ids)]
    if q:
        normalized = normalize_tag(q)
        # Nothing but punctuation names no tag, rather than every tag.
        conditions.append(
            func.lower(Tag.name).like(f"%{_escape_like(normalized)}%", escape="\\") if normalized else false()
        )
    total = (await db.execute(select(func.count(Tag.id)).where(*conditions))).scalar() or 0

    column = {"usage": Tag.usage_count, "name": Tag.name}.get(sort, Tag.created_at)
    result = await db.execute(
        select(Tag)
        .options(selectinload(Tag.category))
        .where(*conditions)
        .order_by(column.asc() if order == "asc" else column.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    return list(result.scalars().all()), total


async def autocomplete(
    db: AsyncSession,
    user: User,
    q: str,
    limit: int,
    *,
    name_parts: bool = False,
    include_remote: bool = False,
    force_remote: bool = False,
) -> list[dict]:
    """Suggestions for a half-typed tag: the user's visible tags, then the boorus' if asked for."""
    match_condition, rank = _autocomplete_match(q, name_parts)
    if match_condition is None:
        return []

    result = await db.execute(
        select(Tag)
        .options(selectinload(Tag.category))
        .where(match_condition, Tag.owner_id.in_(await visible_owner_ids(db, user)))
        .order_by(rank.asc(), Tag.usage_count.desc(), Tag.name.asc())
        .limit(limit)
    )
    rows = [tag.to_dict() for tag in result.scalars().all()]
    if not include_remote or len(rows) >= limit:
        return rows
    if not force_remote and not booru_suggest_enabled():
        return rows

    known = {row["name"] for row in rows}
    remote = [row for row in await suggest_tags(q, limit=limit) if row["name"] not in known]
    if remote:
        # Colour them from this library's own palette so a character reads as a
        # character whether the row came from here or from Danbooru.
        palette = await db.execute(
            select(TagCategory.name, TagCategory.color).where(TagCategory.owner_id == user.id)
        )
        colors = dict(palette.tuples().all())
        for row in remote:
            row["categoryColor"] = colors.get(row["category"], "#808080")
    # Your own tags always rank above a remote guess, and a remote row for a tag
    # you already have would just be a duplicate with a stranger's usage count.
    return [*rows, *remote][:limit]


def _autocomplete_match(q: str, name_parts: bool):
    """Which tags match a half-typed name, and how well; (None, None) when it is only punctuation."""
    normalized = normalize_tag(q)
    if not normalized:
        return None, None

    pattern = _escape_like(normalized)
    name = func.lower(Tag.name)
    # SQLite's LIKE already ignores ASCII case and its lower() only folds
    # ASCII, so LIKE on the raw column matches exactly what lower(name) LIKE
    # did - minus a lower() call per tag per pattern on every keystroke.
    if name_parts:
        match_condition = Tag.name.like(f"%{pattern}%", escape="\\")
    else:
        # Prefix match, or the term as a whole "_"-separated segment
        # (equal / "_term" suffix / "_term_" infix) in one instr().
        match_condition = Tag.name.like(f"{pattern}%", escape="\\") | (
            func.instr("_" + name + "_", f"_{normalized}_") > 0
        )
    rank = case(
        (name == normalized, 0),
        (name.like(f"{pattern}\\_%", escape="\\"), 1),
        (name.like(f"%\\_{pattern}", escape="\\"), 2),
        (name.like(f"%\\_{pattern}\\_%", escape="\\"), 3),
        (name.like(f"{pattern}%", escape="\\"), 4),
        else_=5,
    )
    return match_condition, rank
