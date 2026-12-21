"""Repair tags stored while booru imports did not decode HTML entities.

``girls&#039;_frontline`` was flattened to ``girls_039_frontline``. Imports
decode entities now, but the tags stored before that keep the entity's digits
or name. Each one is merged into the tag a fixed import would have produced,
or renamed to it when that tag does not exist yet.

Emoticons (``&gt;_&lt;`` stored as ``gt_lt``) are left alone: decoded, they
flatten to nothing or onto a different emoticon, so there is no name to move to.
"""
from __future__ import annotations

import html
import re
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Tag, TagAlias, TagCategory
from ..utils.tag_names import normalize_tag
from .tagging import _merge_tag

ENTITY = re.compile(r"&(?:#\d+|#x[0-9a-f]+|[a-z]+);", re.I)
# What normalize_tag() left of an apostrophe or ampersand. Only between two
# underscores: a trailing number ("twitter_user_dyn_39") is part of the name.
RESIDUE = re.compile(r"_(039|amp)(?=_)")


@dataclass
class EntityFix:
    old: str
    new: str
    display_name: str | None
    action: str  # merge | rename
    posts: int


def repaired_name(name: str, display_name: str | None) -> tuple[str, str | None] | None:
    """The (name, display name) a decoded import would have stored, or None."""
    display = display_name or ""
    if ENTITY.search(display):
        decoded = html.unescape(display)
        fixed = normalize_tag(decoded)
        return (fixed, decoded) if fixed and normalize_tag(display) == name else None
    # A readable spelling without an entity vouches for the name as it is.
    if display or not RESIDUE.search(name):
        return None
    fixed = normalize_tag(RESIDUE.sub("_", name))
    return (fixed, _readable(name)) if fixed else None


def _readable(name: str) -> str | None:
    """Put the apostrophe back where its place is certain.

    The flattening lost whether a space followed it: ``another_039_s`` can only
    be "another's" and ``girls_039_frontline`` "girls' frontline", but
    ``pop_039_n`` is anyone's guess and keeps the plain fallback.
    """
    text = re.sub(r"_039_(?=(?:s|t|re|ll|ve)(?:[_-]|$))", "'", name)
    text = re.sub(r"(?<=s)_039_", "'_", text)
    return None if RESIDUE.search(text) else text.replace("_", " ")


async def clean_entity_tags(
    db: AsyncSession, owner_id: int, *, apply: bool = False, skip: Collection[str] = ()
) -> list[EntityFix]:
    """Plan the repairs and, with ``apply``, make them in one transaction."""
    tags = {
        tag.name: tag
        for tag in (await db.execute(select(Tag).where(Tag.owner_id == owner_id).order_by(Tag.id))).scalars()
    }
    aliases = {
        alias.alias_name: alias.target.name
        for alias in (
            await db.execute(
                select(TagAlias).options(selectinload(TagAlias.target)).where(TagAlias.owner_id == owner_id)
            )
        ).scalars()
        if alias.target
    }
    general_id = (
        await db.execute(
            select(TagCategory.id).where(TagCategory.owner_id == owner_id, TagCategory.name == "general")
        )
    ).scalar()

    fixes: list[EntityFix] = []
    for source in list(tags.values()):
        repaired = None if source.name in skip else repaired_name(source.name, source.display_name)
        if repaired is None:
            continue
        old = source.name
        new, display = repaired
        new = aliases.get(new, new)
        if new == old:
            continue
        # ``tags`` follows each step, so a second broken spelling of a name
        # that was just renamed into merges with it.
        target = tags.get(new)
        fixes.append(EntityFix(old, new, display, "merge" if target else "rename", source.usage_count or 0))
        del tags[old]
        if target is None:
            tags[new] = source
        if not apply:
            continue
        if target is None:
            source.name = new
            source.display_name = display
        else:
            if display and not target.display_name and normalize_tag(display) == target.name:
                target.display_name = display
            if target.category_id == general_id and source.category_id is not None:
                target.category_id = source.category_id
            await _merge_tag(db, source, target)
        await db.flush()
    if apply:
        await db.commit()
    return fixes
