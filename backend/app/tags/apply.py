"""Putting tags on a post.

Routers, imports, and auto-tag jobs all go through this module so aliases,
implications, usage counts, categories, and updated_at behave consistently.
"""
from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import Select, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Rights
from ..models import Tag, TagCategory, TagImplication, PostTag
from ..core import normalize_tag, qualified_display_name
from .lookup import alias_named, tag_named

# A social account's handle (twitter_user_name, instagram_user_name): who posted
# the media, not what it shows. Filed under "user" unless the caller names a
# category, so a handle typed by hand lands where an extension upload puts it.
SOCIAL_USER_TAG = re.compile(
    r"^(?:twitter|instagram|youtube|reddit|rumble|odysee|tiktok|bluesky)_user_.+$"
)


def default_category(tag_name: str) -> str:
    return "user" if SOCIAL_USER_TAG.match(tag_name) else "general"


async def process_tags_for_post(
    db: AsyncSession,
    post_id: int,
    tag_names: list[str],
    *,
    owner_id: int,
    rights: Rights | None = None,
    categories: dict[str, str] | None = None,
    display_names: dict[str, str] | None = None,
):
    """Append tags to a post using direct SQL inserts.

    ``rights`` is what whoever adds them may change. Tags belong to the whole library, so a
    tag that is there already gets a category or spelling only from who may change all of it.

    ``owner_id`` scopes every tag/category/alias lookup and new-row creation
    to this user's own library - tags are private per library, shared only
    through a LibraryShare, same as posts. It's always the post's owner
    (mutations are owner-only), never a shared-library viewer.
    """
    if not tag_names:
        return

    categories = {normalize_tag(k): v for k, v in (categories or {}).items()}
    # Source spellings from the tagger, e.g. "miyu (blue archive)" for the
    # stored "miyu_blue_archive". Display only; "name" remains the key.
    display_names = {normalize_tag(k): v for k, v in (display_names or {}).items()}
    resolved_tag_ids = set()

    cat_result = await db.execute(select(TagCategory).where(TagCategory.owner_id == owner_id))
    category_by_name = {cat.name: cat for cat in cat_result.scalars().all()}
    default_cat_id = category_by_name.get("general").id if category_by_name.get("general") else 1

    for raw_name in tag_names:
        tag_name = normalize_tag(raw_name)
        if not tag_name:
            continue

        alias = await alias_named(db, owner_id, tag_name)
        if alias and alias.target:
            tag_name = alias.target.name

        category_name = categories.get(tag_name) or default_category(tag_name)
        category = category_by_name.get(category_name) or category_by_name.get("general")
        category_id = category.id if category else default_cat_id

        tag = await tag_named(db, owner_id, tag_name)

        display_name = display_names.get(tag_name)
        if normalize_tag(display_name) != tag_name:  # nor may a tag be shown as another
            display_name = None
        # An alias's own spelling says nothing about the tag it stands for.
        if not display_name and normalize_tag(raw_name) == tag_name:
            display_name = qualified_display_name(raw_name)
        if not tag:
            tag = Tag(owner_id=owner_id, name=tag_name, category_id=category_id, display_name=display_name)
            db.add(tag)
            await db.flush()
        elif rights is not None and owner_id in rights.libraries:
            if tag.category_id == default_cat_id and category_id != default_cat_id:
                tag.category_id = category_id
            # Backfill older rows, but never overwrite a spelling already stored.
            if display_name and not tag.display_name:
                tag.display_name = display_name

        resolved_tag_ids.add(tag.id)

        impl_result = await db.execute(
            select(TagImplication).where(TagImplication.antecedent_id == tag.id)
        )
        for impl in impl_result.scalars().all():
            resolved_tag_ids.add(impl.consequent_id)

    for tag_id in resolved_tag_ids:
        existing = await db.execute(
            select(PostTag).where(
                PostTag.c.post_id == post_id,
                PostTag.c.tag_id == tag_id,
            )
        )
        if not existing.first():
            await db.execute(insert(PostTag).values(post_id=post_id, tag_id=tag_id))
            await db.execute(
                Tag.__table__.update().where(Tag.id == tag_id).values(
                    usage_count=Tag.usage_count + 1
                )
            )


async def take_tags_off(db: AsyncSession, post_ids: list[int] | Select) -> None:
    """Take every tag off these posts and count its uses down. Nothing is logged for sync clients."""
    tagged = PostTag.c.post_id.in_(post_ids)
    uses = select(func.count()).select_from(PostTag).where(PostTag.c.tag_id == Tag.id, tagged).scalar_subquery()
    await db.execute(
        update(Tag.__table__)
        .where(Tag.id.in_(select(PostTag.c.tag_id).where(tagged)))
        .values(usage_count=func.max(0, func.coalesce(Tag.usage_count, 0) - uses))
    )
    await db.execute(delete(PostTag).where(tagged))


async def change_tags_of_post(
    db: AsyncSession,
    post,
    add: list[str],
    remove: list[str],
    *,
    rights: Rights | None = None,
    categories: dict[str, str] | None = None,
    display_names: dict[str, str] | None = None,
):
    """Take some tags off a post and put others on; the rest stays, whatever the caller last saw of it.

    An alias counts as the tag it stands for, and what is in both lists is put on. The caller has to be the only
    writer already; ``rights`` and the others as for process_tags_for_post().
    """
    on_it = select(Tag.name, Tag.id).join(PostTag, PostTag.c.tag_id == Tag.id).where(PostTag.c.post_id == post.id)
    ids = dict((await db.execute(on_it)).tuples().all())
    for name in {await _stored_name(db, post.owner_id, raw) for raw in remove} & ids.keys():
        await db.execute(delete(PostTag).where(PostTag.c.post_id == post.id, PostTag.c.tag_id == ids[name]))
        await db.execute(
            update(Tag.__table__).where(Tag.id == ids[name]).values(usage_count=func.max(0, func.coalesce(Tag.usage_count, 0) - 1))
        )
    await process_tags_for_post(
        db, post.id, add, owner_id=post.owner_id, rights=rights, categories=categories, display_names=display_names
    )
    post.updated_at = datetime.utcnow()


async def _stored_name(db: AsyncSession, owner_id: int, raw_name: str) -> str:
    name = normalize_tag(raw_name)
    alias = await alias_named(db, owner_id, name)
    return alias.target.name if alias and alias.target else name


async def replace_tags_for_post(
    db: AsyncSession,
    post,
    tag_names: list[str],
    *,
    rights: Rights | None = None,
    categories: dict[str, str] | None = None,
    display_names: dict[str, str] | None = None,
):
    """Replace a post's tag set and adjust usage counts; ``rights`` as for process_tags_for_post()."""
    await take_tags_off(db, [post.id])
    await process_tags_for_post(
        db,
        post.id,
        tag_names,
        owner_id=post.owner_id,
        rights=rights,
        categories=categories,
        display_names=display_names,
    )
    post.updated_at = datetime.utcnow()
