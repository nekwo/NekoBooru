"""Editing or deleting several posts at once, as far as the user may change them."""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Row, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Refusal, Rights, record_admin_action, rights_now, rights_of
from ..core import among, normalize_tag
from ..models import Post, User, log_posts
from ..tags import replace_tags_of_posts
from .cdn_clearing import clear_from_cdn

_PORTION = 2000  # posts whose tags are changed at once, which takes a second or so
_PAUSE_SECONDS = 0.1  # between portions, as long as SQLite sleeps before it asks again whether it may write

TAG_MODES = {
    "add": lambda existing, given: [*existing, *(tag for tag in given if tag not in existing)],
    "remove": lambda existing, given: [tag for tag in existing if normalize_tag(tag) not in given],
    "replace": lambda existing, given: given,
    "clear": lambda existing, given: [],
}


async def become_only_writer(db: AsyncSession) -> None:
    """From here until the caller commits, nobody else can write, so what it reads now stays true."""
    await db.execute(update(Post.__table__).where(Post.id < 0).values(sha256=""))


async def delete_posts(db: AsyncSession, user: User, post_ids: list[int]) -> int:
    """Soft-delete the posts among these the user may change; returns how many were still there.

    The rows are kept, marked with ``deleted_at``, so the deletion can propagate as
    a tombstone through the sync change log. How long the files stay: deleted_posts.py.
    """
    await become_only_writer(db)
    posts = await _live_posts(db, await rights_of(db, user), post_ids)
    await _write(db, [post.id for post in posts], deleted_at=datetime.utcnow(), deleted_by_id=user.id)
    clear_from_cdn(db, *(post.sha256 for post in posts))
    of_others = [f"#{post.id}" for post in posts if user.id not in (post.owner_id, post.added_by_id)]
    if of_others:  # only an admin can, in the server library
        record_admin_action(db, user, "server_posts_deleted", ", ".join(of_others))
    await db.commit()
    return len(posts)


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
    """Change the tags, as ``tag_mode`` says ("": not at all), and the rating; returns how many posts it reached.

    A rating alone is changed in all of them or in none. Tags take longer, and others want to write
    meanwhile: they go in portions, by the posts' ids. A portion is changed completely, rating and all, or
    not at all. If the work is cut off, the portions before stay changed and those after are as they were,
    and the same request again does the rest: a post that has been changed already comes out the same.
    """
    given = list(dict.fromkeys(tag for tag in map(normalize_tag, tags) if tag))
    wanted, user_id = sorted(set(post_ids)), user.id
    portion = _PORTION if tag_mode else max(1, len(wanted))
    edited = 0
    for at in range(0, len(wanted), portion):
        if at:
            await asyncio.sleep(_PAUSE_SECONDS)
        await become_only_writer(db)
        rights = await rights_now(db, user_id)
        posts = await _live_posts(db, rights, wanted[at:at + portion])
        if tag_mode:
            for owner_id in {post.owner_id for post in posts}:
                ids = [post.id for post in posts if post.owner_id == owner_id]
                await replace_tags_of_posts(db, owner_id, ids, lambda has: TAG_MODES[tag_mode](has, given), rights)
        if tag_mode or safety is not None:
            await _write(db, [post.id for post in posts], **({} if safety is None else {"safety": safety}))
        await db.commit()
        edited += len(posts)
    return edited


async def _live_posts(db: AsyncSession, rights: Rights, post_ids: list[int]) -> Sequence[Row]:
    return (await db.execute(
        select(Post.id, Post.sha256, Post.owner_id, Post.added_by_id)
        .where(Post.id.in_(among(post_ids)), Post.deleted_at.is_(None), rights.posts)
        .order_by(Post.id)
    )).all()


async def _write(db: AsyncSession, post_ids: list[int], **values) -> None:
    """Set these columns of all the posts, and tell the sync clients. Post by post, the ORM took a minute for 35,000."""
    these = Post.id.in_(among(post_ids))
    await db.execute(update(Post.__table__).where(these).values(updated_at=datetime.utcnow(), **values))
    await db.execute(log_posts(these))
