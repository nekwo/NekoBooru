"""Finding tags by a part of their name."""
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import ColumnElement, case, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, selectinload

from ..accounts import read_visible_libraries
from ..boorus import booru_suggest_enabled, suggest_tags
from ..core import NO_MATCH, match_rank, normalize_tag
from ..models import Post, PostTag, Tag, TagCategory, User

# How many of the best matches suggest_tags_of() counts to find those worth showing.
_COUNTED_SUGGESTIONS = 40
# So many lines of a full list go to the boorus' tags, if as many fit what was typed.
_BOORU_LINES = 3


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
            Tag.name.like(f"%{_escape_like(normalized)}%", escape="\\") if normalized else false()
        )
    total = (await db.execute(select(func.count(Tag.id)).where(*conditions))).scalar() or 0

    column = {"usage": Tag.usage_count, "name": Tag.name}.get(sort, Tag.created_at)
    ids = await db.execute(
        select(Tag.id)
        .where(*conditions)
        .order_by(column.asc() if order == "asc" else column.desc(), Tag.owner_id.asc(), Tag.id.asc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    return await db.run_sync(_tags_by_id, ids.scalars().all()), total


def _tags_by_id(db: Session, ids: Sequence[int]) -> list[Tag]:
    """These tags in this order, ready for Tag.to_dict().

    Picking the ids first lets SQLite search and sort inside an index
    instead of reading the row of every tag in the library.
    """
    result = db.execute(select(Tag).options(selectinload(Tag.category)).where(Tag.id.in_(ids)))
    by_id = {tag.id: tag for tag in result.scalars()}
    return [by_id[tag_id] for tag_id in ids if tag_id in by_id]


def suggest_visible_tags(
    db: Session, user: User, q: str, limit: int, *, name_parts: bool = False, library: str | None = None
) -> list[dict]:
    """The tags this user can see that a half-typed name may mean. For work inside for_signed_in_user().

    ``library`` is as in visible_libraries().
    """
    match_condition, rank = _autocomplete_match(q, name_parts)
    if match_condition is None:
        return []
    ids = db.scalars(
        select(Tag.id)
        .where(match_condition, Tag.owner_id.in_(read_visible_libraries(db, user, library)))
        .order_by(rank.asc(), Tag.usage_count.desc(), Tag.name.asc(), Tag.id.asc())
        .limit(limit)
    )
    return [tag.to_dict() for tag in _tags_by_id(db, ids.all())]


def suggest_tags_of(
    db: Session, owner_id: int, posts: ColumnElement[bool], q: str, limit: int
) -> list[tuple[dict, int]]:
    """The tags of one library that a half-typed name may mean, each with how many of these posts have it.

    A tag that none of them has is left out: that it exists is told to nobody.
    """
    match_condition, rank = _autocomplete_match(q, False)
    if match_condition is None:
        return []
    ranks = dict(db.execute(
        select(Tag.id, rank)
        .where(match_condition, Tag.owner_id == owner_id)
        .order_by(rank.asc(), Tag.usage_count.desc(), Tag.id.asc())
        .limit(_COUNTED_SUGGESTIONS)
    ).tuples().all())
    counts = dict(db.execute(
        # The posts are found once. "+ 0" keeps SQLite from looking up each of them under every tag.
        select(PostTag.c.tag_id, func.count())
        .where(PostTag.c.tag_id.in_(ranks), (PostTag.c.post_id + 0).in_(select(Post.id).where(posts)))
        .group_by(PostTag.c.tag_id)
    ).tuples().all())
    shown = sorted(counts, key=lambda tag_id: (ranks[tag_id], -counts[tag_id], tag_id))[:limit]
    return [(tag.to_dict(), counts[tag.id]) for tag in _tags_by_id(db, shown)]


def category_colors(db: Session, user: User) -> dict[str, str]:
    """This library's own palette. For work inside for_signed_in_user()."""
    palette = db.execute(select(TagCategory.name, TagCategory.color).where(TagCategory.owner_id == user.id))
    return dict(palette.tuples().all())


async def add_booru_suggestions(
    rows: list[dict], colors: dict[str, str], q: str, limit: int, *, force: bool = False
) -> tuple[list[dict], list[str]]:
    """The library's suggestions with the boorus' among them, coloured from ``colors``, and the boorus that did not answer."""
    typed = normalize_tag(q)
    if not typed or not (force or booru_suggest_enabled()):
        return rows, []

    def rank(row: dict) -> int:
        return match_rank(row["name"], typed)

    found = await suggest_tags(q, limit=limit)
    known = {row["name"] for row in rows}
    # A remote row for a tag you already have would just be a duplicate with a stranger's usage count.
    remote = sorted((row for row in found.tags if row["name"] not in known), key=rank)
    # So a character reads as a character whether the row came from here or from Danbooru.
    for row in remote:
        row["categoryColor"] = colors.get(row["category"], "#808080")
    fitting = sum(rank(row) < NO_MATCH for row in remote)
    own = rows[: limit - min(_BOORU_LINES, fitting)]
    # Your own tags come first among those that fit as well.
    return sorted([*own, *remote[: limit - len(own)]], key=rank), list(found.unanswered)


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
        # The first LIKE is implied by either; it rules out most tags cheaply.
        match_condition = Tag.name.like(f"%{pattern}%", escape="\\") & (
            Tag.name.like(f"{pattern}%", escape="\\")
            | (func.instr("_" + name + "_", f"_{normalized}_") > 0)
        )
    rank = case(
        (name == normalized, 0),
        (Tag.name.like(f"{pattern}\\_%", escape="\\"), 1),
        (Tag.name.like(f"%\\_{pattern}", escape="\\"), 2),
        (Tag.name.like(f"%\\_{pattern}\\_%", escape="\\"), 3),
        (Tag.name.like(f"{pattern}%", escape="\\"), 4),
        else_=NO_MATCH,
    )  # as core's match_rank()
    return match_condition, rank
