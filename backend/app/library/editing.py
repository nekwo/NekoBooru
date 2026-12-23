"""Editing or deleting several posts at once, as far as the user may change them."""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..accounts import Refusal, Rights, record_admin_action, rights_of
from ..core import normalize_tag
from ..models import Post, User
from ..tags import replace_tags_for_post
from .cdn_clearing import clear_from_cdn
from .lookup import among

_PORTION = 500  # posts in memory at once

TAG_MODES = {
    "add": lambda existing, given: [*existing, *(tag for tag in given if tag not in existing)],
    "remove": lambda existing, given: [tag for tag in existing if normalize_tag(tag) not in given],
    "replace": lambda existing, given: given,
    "clear": lambda existing, given: [],
}


async def delete_posts(db: AsyncSession, user: User, post_ids: list[int]) -> int:
    """Soft-delete the posts among these the user may change; returns how many were still there.

    The rows are kept, marked with ``deleted_at``, so the deletion can propagate as
    a tombstone through the sync change log. How long the files stay: deleted_posts.py.
    """
    deleted, of_others, now = 0, [], datetime.utcnow()
    async for posts in _live_posts(db, await rights_of(db, user), post_ids):
        for post in posts:
            post.deleted_at, post.deleted_by_id = now, user.id
        clear_from_cdn(db, *(post.sha256 for post in posts))
        of_others += [f"#{post.id}" for post in posts if user.id not in (post.owner_id, post.added_by_id)]
        deleted += len(posts)
    if of_others:  # only an admin can, in the server library
        record_admin_action(db, user, "server_posts_deleted", ", ".join(of_others))
    await db.commit()
    return deleted


async def restore(db: AsyncSession, post: Post) -> None:
    """Take back the deletion of a post, as long as its file is there. The caller commits."""
    post.deleted_at = post.deleted_by_id = None
    post.updated_at = datetime.utcnow()
    await db.flush()  # from here on nobody else can take its file away
    if await db.scalar(select(Post.file_removed_at).where(Post.id == post.id)):
        raise Refusal(410, "file_gone", "This post was deleted for good. Its file is not here any more.")


async def edit_posts(
    db: AsyncSession, user: User, post_ids: list[int], *, tag_mode: str, tags: list[str], safety: str | None
) -> int:
    """Change the tags, as ``tag_mode`` says ("": not at all), and the rating; returns how many posts it reached."""
    rights = await rights_of(db, user)
    given = list(dict.fromkeys(tag for tag in map(normalize_tag, tags) if tag))
    edited, now = 0, datetime.utcnow()
    async for posts in _live_posts(db, rights, post_ids, selectinload(Post.tags)):
        for post in posts:
            if tag_mode:
                changed = TAG_MODES[tag_mode]([tag.name for tag in post.tags], given)
                await replace_tags_for_post(db, post, changed, rights=rights)
            if safety is not None:
                post.safety = safety
                post.updated_at = now
        edited += len(posts)
    await db.commit()
    return edited


async def _live_posts(db: AsyncSession, rights: Rights, post_ids: list[int], *options) -> AsyncIterator[list[Post]]:
    """In portions, each written to the database before the next one is read. The caller commits them all together."""
    wanted = sorted(set(post_ids))
    for at in range(0, len(wanted), _PORTION):
        result = await db.execute(select(Post).options(*options).where(
            Post.id.in_(among(wanted[at:at + _PORTION])), Post.deleted_at.is_(None), rights.posts
        ))
        yield list(result.scalars())
        await db.flush()
