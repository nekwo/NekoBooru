"""Tag aliases: making one name stand for another, and merging the tags behind them."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, insert, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..core import booru_spelling, normalize_tag, qualified_display_name
from ..models import Post, PostTag, SyncLog, Tag, TagAlias, TagImplication


def tag_spelling(tag: Tag) -> str:
    """The booru spelling of a stored tag, recovered from its display name."""
    candidate = booru_spelling(tag.display_name or "")
    return candidate if candidate and normalize_tag(candidate) == tag.name else tag.name


class TagAliasConflict(Exception):
    """The alias name is already taken by another alias."""


@dataclass
class TagAliasResult:
    alias: TagAlias
    merged_posts: int = 0
    renamed: bool = False


async def alias_tag(
    db: AsyncSession,
    owner_id: int,
    alias_raw: str,
    target_raw: str,
    *,
    sankaku_name: str | None = None,
) -> TagAliasResult:
    """Make ``alias_raw`` an alias of ``target_raw``, folding in an existing tag.

    Both names go through normalize_tag(), the same as every tag the library
    stores - an alias typed as ``honoka_(dead_or_alive)`` must match the stored
    ``honoka_dead_or_alive`` that the tagging path looks it up by.

    When the alias name is already a tag, its posts move onto the target and
    the old tag is removed, so a Sankaku spelling joins the Danbooru one. When
    the target does not exist yet, the existing tag is renamed to it instead.

    ``sankaku_name`` is the spelling a Sankaku import arrived with; it is kept
    on the target so Sankaku searches can still find the tag. A merged tag
    whose posts came from Sankaku hands its spelling over the same way.
    Repeating an alias that already points at the same target is not an error,
    so an import can record the Sankaku spelling every time it sees one.
    """
    alias_name = normalize_tag(alias_raw)
    target_name = normalize_tag(target_raw)
    if not alias_name or not target_name:
        raise ValueError("Both the alias and the canonical tag are required")
    if alias_name == target_name:
        raise ValueError("A tag cannot be an alias of itself")

    existing_alias = (
        await db.execute(
            select(TagAlias)
            .options(selectinload(TagAlias.target))
            .where(TagAlias.alias_name == alias_name, TagAlias.owner_id == owner_id)
        )
    ).scalars().first()
    if existing_alias:
        target_alias_name = (
            await db.execute(
                select(TagAlias)
                .options(selectinload(TagAlias.target))
                .where(TagAlias.alias_name == target_name, TagAlias.owner_id == owner_id)
            )
        ).scalars().first()
        wanted = target_alias_name.target.name if target_alias_name and target_alias_name.target else target_name
        if not existing_alias.target or existing_alias.target.name != wanted:
            raise TagAliasConflict(f"{alias_name} is already an alias of another tag")
        if sankaku_name and not existing_alias.target.sankaku_name:
            existing_alias.target.sankaku_name = booru_spelling(sankaku_name)
            await db.commit()
        return TagAliasResult(alias=existing_alias)

    # Point at the end of an existing alias rather than building a chain.
    target_alias = await db.execute(
        select(TagAlias)
        .options(selectinload(TagAlias.target))
        .where(TagAlias.alias_name == target_name, TagAlias.owner_id == owner_id)
    )
    forwarded = target_alias.scalars().first()
    if forwarded and forwarded.target:
        target_name = forwarded.target.name
        if target_name == alias_name:
            raise ValueError(f"{target_raw} is already an alias of {alias_name}")

    source = await _owned_tag(db, owner_id, alias_name)
    target = await _owned_tag(db, owner_id, target_name)
    result = TagAliasResult(alias=None)  # type: ignore[arg-type]

    # The merged-away tag's spelling, when its posts came from Sankaku.
    inherited = None
    if source is not None and await _tag_has_sankaku_posts(db, source):
        inherited = source.sankaku_name or tag_spelling(source)

    if target is None:
        if source is None:
            raise LookupError(f"Target tag not found: {target_raw}")
        source.name = target_name
        source.display_name = qualified_display_name(target_raw)
        target, source = source, None
        result.renamed = True

    if source is not None:
        result.merged_posts = await merge_tag(db, source, target)

    spelling = booru_spelling(sankaku_name) if sankaku_name else inherited
    if spelling and not target.sankaku_name and normalize_tag(spelling) != target.name:
        target.sankaku_name = spelling

    alias = TagAlias(owner_id=owner_id, alias_name=alias_name, target_id=target.id)
    db.add(alias)
    await db.commit()
    await db.refresh(alias, ["target"])
    result.alias = alias
    return result


async def _tag_has_sankaku_posts(db: AsyncSession, tag: Tag) -> bool:
    found = await db.execute(
        select(Post.id)
        .join(PostTag, PostTag.c.post_id == Post.id)
        .where(
            PostTag.c.tag_id == tag.id,
            (Post.source.like("%sankakucomplex.com%")) | (Post.source.like("%sankaku.app%")),
        )
        .limit(1)
    )
    return found.first() is not None


async def _owned_tag(db: AsyncSession, owner_id: int, name: str) -> Tag | None:
    found = await db.execute(select(Tag).where(Tag.name == name, Tag.owner_id == owner_id))
    return found.scalars().first()


def log_posts_with_tag(tag_id: int):
    """The statement that logs every post carrying the tag as changed, for sync clients.

    A post's synced data holds its tags' names, but a merge or a rename never
    writes the post row itself, so nothing else would log it.
    """
    posts = (
        select(literal("post"), Post.sha256, literal("upsert"), literal(datetime.utcnow()), Post.owner_id)
        .join(PostTag, PostTag.c.post_id == Post.id)
        .where(PostTag.c.tag_id == tag_id)
    )
    return insert(SyncLog.__table__).from_select(["entity_type", "entity_key", "op", "ts", "user_id"], posts)


async def merge_tag(db: AsyncSession, source: Tag, target: Tag) -> int:
    """Move every post, alias, and implication from ``source`` onto ``target``."""
    await db.execute(log_posts_with_tag(source.id))
    source_posts = set(
        (await db.execute(select(PostTag.c.post_id).where(PostTag.c.tag_id == source.id))).scalars().all()
    )
    target_posts = set(
        (await db.execute(select(PostTag.c.post_id).where(PostTag.c.tag_id == target.id))).scalars().all()
    )
    moved = sorted(source_posts - target_posts)
    for post_id in moved:
        await db.execute(insert(PostTag).values(post_id=post_id, tag_id=target.id))
    target.usage_count = (target.usage_count or 0) + len(moved)

    await db.execute(
        TagAlias.__table__.update().where(TagAlias.target_id == source.id).values(target_id=target.id)
    )

    # Re-point implications, dropping any that would now imply themselves or
    # duplicate one the target already has.
    implications = (
        await db.execute(
            select(TagImplication).where(
                (TagImplication.antecedent_id == source.id) | (TagImplication.consequent_id == source.id)
            )
        )
    ).scalars().all()
    existing_pairs = {
        (row.antecedent_id, row.consequent_id)
        for row in (
            await db.execute(
                select(TagImplication).where(
                    (TagImplication.antecedent_id == target.id) | (TagImplication.consequent_id == target.id)
                )
            )
        ).scalars().all()
    }
    for implication in implications:
        antecedent = target.id if implication.antecedent_id == source.id else implication.antecedent_id
        consequent = target.id if implication.consequent_id == source.id else implication.consequent_id
        if antecedent == consequent or (antecedent, consequent) in existing_pairs:
            await db.delete(implication)
            continue
        implication.antecedent_id = antecedent
        implication.consequent_id = consequent
        existing_pairs.add((antecedent, consequent))

    await db.execute(delete(PostTag).where(PostTag.c.tag_id == source.id))
    await db.flush()
    await db.delete(source)
    return len(moved)
