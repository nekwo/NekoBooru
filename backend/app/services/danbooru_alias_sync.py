"""Bring Danbooru's tag aliases into a library, preview first.

Danbooru renames tags by aliasing the old name to the new one
(drunken_goddess_reflux -> pukey_goddess_shot_trick), and its search keeps
answering the old name. A library that imported posts before and after the
rename ends up with both names as separate tags. This module downloads
Danbooru's active aliases, works out what each one would do to this library,
and applies the pairs the user kept:

- merge:  both names are tags here - the old tag's posts move to the new one
- rename: only the old name is a tag here - it takes the new name
- alias:  only the new name is a tag here - the old name becomes searchable

Pairs touching neither name are dropped, and an old name the library already
aliases is left alone: the user's own alias wins over Danbooru's.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Tag, TagAlias
from ..utils.tag_names import normalize_tag
from .site_imports import DANBOORU, DANBOORU_USER_AGENT
from .tagging import TagAliasConflict, alias_tag

PAGE_SIZE = 1000
# Danbooru holds about 42 pages of active aliases; this only stops a paging
# bug from running forever.
MAX_PAGES = 400


async def fetch_danbooru_aliases(client: httpx.AsyncClient | None = None) -> list[tuple[str, str]]:
    """Every active Danbooru alias as (old name, new name), Danbooru's spelling."""
    if client is None:
        async with httpx.AsyncClient(headers={"User-Agent": DANBOORU_USER_AGENT}, timeout=30.0) as own:
            return await fetch_danbooru_aliases(own)

    pairs: list[tuple[str, str]] = []
    page: str | None = None
    for _ in range(MAX_PAGES):
        params: dict[str, str | int] = {
            "search[status]": "active",
            "limit": PAGE_SIZE,
            "only": "id,antecedent_name,consequent_name",
        }
        if page:
            params["page"] = page
        response = await client.get(f"{DANBOORU}/tag_aliases.json", params=params)
        response.raise_for_status()
        rows = [row for row in response.json() if isinstance(row, dict)]
        if not rows:
            break
        pairs.extend(
            (str(row["antecedent_name"]), str(row["consequent_name"]))
            for row in rows
            if row.get("antecedent_name") and row.get("consequent_name")
        )
        ids = [int(row["id"]) for row in rows if isinstance(row.get("id"), int)]
        if len(rows) < PAGE_SIZE or not ids:
            break
        # Keyset paging ("before id"): stable while Danbooru adds aliases.
        page = f"b{min(ids)}"
    return pairs


def stored_name(raw: str) -> str:
    """The name a Danbooru spelling is stored under here, or '' when unsafe.

    Stored names drop the parentheses of a qualifier (kaguya_(touhou) is
    kaguya_touhou), and that is the only loss to accept: normalize_tag() also
    strips other punctuation, which can turn a Danbooru name into a different,
    common tag of this library (=_hair_ornament becomes hair_ornament, :<>
    becomes :). Such a pair would merge the wrong tag, so it is skipped.
    """
    name = normalize_tag(raw)
    # Only a matched (...) pair is a qualifier; a stray one is a smiley (:)
    # would otherwise land on the library's ":" tag).
    unqualified = re.sub(r"\(([^()]*)\)", r"_\1_", str(raw or "").strip().lower())
    expected = re.sub(r"_+", "_", unqualified).strip("_")
    return name if name and name == expected else ""


@dataclass
class AliasSyncItem:
    alias: str  # Danbooru's spelling of the old name
    target: str  # Danbooru's spelling of the new name
    action: str  # "merge", "rename" or "alias"
    posts: int  # posts on the old tag here (they move, or are renamed)
    targetPosts: int  # posts already on the new tag here


async def _library_state(db: AsyncSession, owner_id: int) -> tuple[dict[str, int], dict[str, str]]:
    tags = {
        name: int(usage or 0)
        for name, usage in (
            await db.execute(select(Tag.name, Tag.usage_count).where(Tag.owner_id == owner_id))
        ).all()
    }
    aliases = {
        alias_name: target_name
        for alias_name, target_name in (
            await db.execute(
                select(TagAlias.alias_name, Tag.name)
                .join(Tag, TagAlias.target_id == Tag.id)
                .where(TagAlias.owner_id == owner_id)
            )
        ).all()
    }
    return tags, aliases


def plan_alias_sync(
    pairs: list[tuple[str, str]], tags: dict[str, int], aliases: dict[str, str]
) -> list[AliasSyncItem]:
    """What each Danbooru alias would do here.

    Works on copies and plays each step forward, so a second alias onto a name
    the first one just renamed into reads as a merge. Applying does not depend
    on this order: alias_tag() works from the library as it is at that moment.
    """
    tags = dict(tags)
    aliases = dict(aliases)
    items: list[AliasSyncItem] = []
    for raw_old, raw_new in pairs:
        old = stored_name(raw_old)
        new = stored_name(raw_new)
        if not old or not new or old == new or old in aliases:
            continue
        new = aliases.get(new, new)
        if new == old:
            continue
        has_old = old in tags
        has_new = new in tags
        if has_old and has_new:
            action = "merge"
        elif has_old:
            action = "rename"
        elif has_new:
            action = "alias"
        else:
            continue
        items.append(AliasSyncItem(raw_old, raw_new, action, tags.get(old, 0), tags.get(new, 0)))
        if has_old:
            tags[new] = tags.get(new, 0) + tags.pop(old)
        aliases[old] = new
    # The changes that move posts first, largest first; plain aliases after.
    order = {"merge": 0, "rename": 1, "alias": 2}
    items.sort(key=lambda item: (order[item.action], -(item.posts or item.targetPosts)))
    return items


async def preview_alias_sync(db: AsyncSession, owner_id: int, pairs: list[tuple[str, str]]) -> dict:
    tags, aliases = await _library_state(db, owner_id)
    items = plan_alias_sync(pairs, tags, aliases)
    counts = {action: sum(1 for item in items if item.action == action) for action in ("merge", "rename", "alias")}
    return {"fetched": len(pairs), "counts": counts, "items": [asdict(item) for item in items]}


async def apply_alias_sync(db: AsyncSession, owner_id: int, pairs: list[tuple[str, str]]) -> dict:
    """Apply the pairs the user kept from a preview, re-planned against now.

    The library may have changed since the preview, so each pair is planned
    again rather than trusted. Merges and renames go through alias_tag(), the
    same path as the Tags page's "Alias of..."; plain aliases, which can run to
    thousands, are inserted together.
    """
    tags, aliases = await _library_state(db, owner_id)
    planned = plan_alias_sync(pairs, tags, aliases)
    summary = {"merged": 0, "renamed": 0, "aliased": 0, "movedPosts": 0, "failed": []}

    for item in (item for item in planned if item.action != "alias"):
        try:
            result = await alias_tag(db, owner_id, item.alias, item.target)
        except (TagAliasConflict, LookupError, ValueError) as exc:
            await db.rollback()
            summary["failed"].append({"alias": item.alias, "target": item.target, "error": str(exc)})
            continue
        # Counted by what happened, which can differ from the plan's label when
        # an earlier step already created or took a name.
        if result.renamed:
            summary["renamed"] += 1
        else:
            summary["merged"] += 1
            summary["movedPosts"] += result.merged_posts

    # Merges and renames above may have created targets or taken names, so
    # look again before adding the plain aliases.
    tags, aliases = await _library_state(db, owner_id)
    target_ids = {
        name: tag_id
        for name, tag_id in (await db.execute(select(Tag.name, Tag.id).where(Tag.owner_id == owner_id))).all()
    }
    for item in (item for item in planned if item.action == "alias"):
        old = stored_name(item.alias)
        new = stored_name(item.target)
        new = aliases.get(new, new)
        if old in aliases or old in tags or new not in target_ids:
            continue
        db.add(TagAlias(owner_id=owner_id, alias_name=old, target_id=target_ids[new]))
        aliases[old] = new
        summary["aliased"] += 1
    await db.commit()
    return summary
