"""Adding what the models found to a post that somebody may have changed since the models were asked.

The one owner of that rule: the queue of saved posts, bulk jobs and applying suggestions go by it.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import rights_now
from ..models import Post, PostTag, PostTagging, Tag, TagAlias, TagImplication
from ..tags import process_tags_for_post
from .auto_tagger import AutoTagOptions, promote_safety


async def hold_writes(db: AsyncSession) -> None:
    """From here to the commit nobody else can change a post. Read it again after this."""
    # Takes SQLite's write lock although it matches nothing.
    await db.execute(update(PostTagging).where(PostTagging.id < 0).values(state="waiting"))


async def tag_names(db: AsyncSession, post_id: int) -> set[str]:
    names = select(Tag.name).join(PostTag, PostTag.c.tag_id == Tag.id).where(PostTag.c.post_id == post_id)
    return set(await db.scalars(names))


async def what_is_new(
    db: AsyncSession,
    post: Post,
    found: list[str],
    verdict: str | None,
    opts: AutoTagOptions,
    *,
    tags_before: set[str],
    safety_before: str | None,
    unsafe_seen: bool = False,
) -> tuple[list[str], str]:
    """The tags to add to the post and the rating to give it.

    ``tags_before`` and ``safety_before`` are the post as it was when the models were asked. A tag it
    has no more was taken off since and stays off; a rating that is another one by now stays too.
    """
    leave_alone = await tag_names(db, post.id) | tags_before
    added = [tag for tag, target in zip(found, await _targets(db, post.owner_id, found)) if target not in leave_alone]
    if post.safety != safety_before:
        return added, post.safety
    return added, promote_safety(post.safety or "safe", verdict, opts, unsafe_seen)


async def add_to_post(
    db: AsyncSession,
    post: Post,
    found: list[str],
    added: list[str],
    safety: str,
    *,
    user_id: int,
    categories: dict[str, str],
    display_names: dict[str, str],
) -> bool:
    """Write what what_is_new() returned for ``found``; False when that is nothing."""
    if not added and safety == post.safety:
        return False
    await process_tags_for_post(
        db,
        post.id,
        [*added, *await _on_the_post(db, post.id, found)],
        owner_id=post.owner_id,
        rights=await rights_now(db, user_id),
        categories=categories,
        display_names=display_names,
    )
    post.safety = safety
    post.updated_at = datetime.utcnow()
    return True


async def take_off(db: AsyncSession, post: Post, names: list[str]) -> None:
    """Take these tags off the post, those it has. Its other tags are not touched."""
    names = await _targets(db, post.owner_id, names)
    here = select(PostTag.c.tag_id).where(PostTag.c.post_id == post.id)
    tag_ids = list(await db.scalars(select(Tag.id).where(Tag.id.in_(here), Tag.name.in_(names))))
    if not tag_ids:
        return
    await db.execute(delete(PostTag).where(PostTag.c.post_id == post.id, PostTag.c.tag_id.in_(tag_ids)))
    await db.execute(
        update(Tag.__table__).where(Tag.id.in_(tag_ids)).values(usage_count=func.max(0, Tag.usage_count - 1))
    )
    post.updated_at = datetime.utcnow()


async def _targets(db: AsyncSession, owner_id: int, names: list[str]) -> list[str]:
    """The same names, with what an alias stands for in its place."""
    stands_for = await db.execute(
        select(TagAlias.alias_name, Tag.name)
        .join(Tag, Tag.id == TagAlias.target_id)
        .where(TagAlias.owner_id == owner_id, TagAlias.alias_name.in_(names))
    )
    aliases = dict(stands_for.tuples().all())
    return [aliases.get(name, name) for name in names]


async def _on_the_post(db: AsyncSession, post_id: int, found: list[str]) -> list[str]:
    """Those found that the post has: they may get the category and spelling the models know.

    Not one that implies a tag the post does not have: that would be added, and somebody may have taken it off.
    """
    here = select(PostTag.c.tag_id).where(PostTag.c.post_id == post_id)
    implies_more = select(TagImplication.antecedent_id).where(TagImplication.consequent_id.not_in(here))
    return list(await db.scalars(
        select(Tag.name).where(Tag.id.in_(here), Tag.name.in_(found), Tag.id.not_in(implies_more)).order_by(Tag.id)
    ))
