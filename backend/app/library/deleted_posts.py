"""Deleted posts giving up their file for good: some days after the deletion when the admin wants that, or one's own at once.

What stays is a mark, so that a phone that syncs later still hears of the deletion. It has
neither file nor tags nor text, cannot be restored, and makes way when the file is added again.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Row, and_, delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ..accounts import record_admin_action, who_added
from ..core import SettingsManager, async_session, settings, watched
from ..models import Post, PostTag, Tag, User
from .files_to_remove import write_down
from .lookup import among, has_file
from .optimize_previews import forget_previews
from .removing import remove_unused_files

_PORTION = 200
_PAUSE_SECONDS = 0.05  # between portions, for whoever else waits to write

# The event loop alone would not keep them alive.
_tasks: set[asyncio.Task] = set()


def kept_days() -> int | None:
    """How long deleted posts keep their file; None: for good."""
    return SettingsManager(settings.config_file).get_deleted_posts_settings().get("days")


async def keep_for(db: AsyncSession, admin: User, days: int | None) -> None:
    """Goes for what was deleted before too. The files go within the hour."""
    if days == kept_days():
        return
    record_admin_action(db, admin, "deleted_posts_kept", "for good" if days is None else f"{days} days")
    await db.flush()
    SettingsManager(settings.config_file).set_deleted_posts_settings({"days": days})
    await db.commit()


async def what_would_go(db: AsyncSession, days: int) -> dict:
    """``{posts, bytes}``: the posts that would lose their file now, and the room that makes on the disk."""
    going, other = _deleted_before(days), aliased(Post)
    others_going = and_(other.deleted_at.is_not(None), other.deleted_at < _cutoff(days))
    still_needed = exists().where(
        other.sha256 == Post.sha256, other.extension == Post.extension, other.file_removed_at.is_(None), ~others_going
    )
    files = (
        select(func.max(Post.file_size).label("size")).where(going, ~still_needed).group_by(Post.sha256, Post.extension)
    ).subquery()
    return {
        "posts": await db.scalar(select(func.count(Post.id)).where(going)),
        "bytes": await db.scalar(select(func.coalesce(func.sum(files.c.size), 0))),
    }


async def remove_old_files() -> None:
    """The hourly work: what was deleted longer ago than the admin allows."""
    days = kept_days()
    if days is not None:
        async for posts in _turn_into_marks(_deleted_before(days)):
            await remove_unused_files(_files_of(posts))


async def remove_own(user: User) -> dict:
    """Everything this account added and deleted: ``{removed, bytes}``, which its storage limit has back."""
    posts = [post async for some in _turn_into_marks(who_added() == user.id) for post in some]
    if posts:
        task = asyncio.create_task(watched("Removing the files of deleted posts", remove_unused_files(_files_of(posts))))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    return {"removed": len(posts), "bytes": sum(post.file_size for post in posts)}


def _cutoff(days: int) -> datetime:
    return datetime.utcnow() - timedelta(days=days)


def _deleted_before(days: int) -> ColumnElement[bool]:
    return and_(Post.deleted_at < _cutoff(days), has_file())


async def _turn_into_marks(which: ColumnElement[bool]) -> AsyncIterator[list[Row]]:
    """In portions; yields the posts of each as they were, once it is saved. Their files are still there then,
    and written down to be removed."""
    columns = select(Post.id, Post.sha256, Post.extension, Post.file_size)
    while True:
        async with async_session() as db:
            # Takes SQLite's write lock although it matches nothing: none of these is restored meanwhile.
            await db.execute(update(Post.__table__).where(Post.id < 0).values(sha256=""))
            posts = (await db.execute(columns.where(Post.deleted_at.is_not(None), has_file(), which).limit(_PORTION))).all()
            if not posts:
                return
            await _empty(db, posts)
            await db.commit()
        for path in forget_previews({post.id for post in posts}):
            path.unlink(missing_ok=True)
        yield posts
        await asyncio.sleep(_PAUSE_SECONDS)


async def _empty(db: AsyncSession, posts: list[Row]) -> None:
    """Straight in the tables: sync clients were told of the deletion when it happened."""
    ids = [post.id for post in posts]
    tagged = PostTag.c.post_id.in_(among(ids))
    count = select(func.count()).select_from(PostTag).where(PostTag.c.tag_id == Tag.id, tagged).scalar_subquery()
    changes = [
        update(Tag.__table__)
        .where(Tag.id.in_(select(PostTag.c.tag_id).where(tagged)))
        .values(usage_count=func.max(0, Tag.usage_count - count))
    ]
    # Tags, notes, comments, places in pools, favorites, what the AI said: all that would go with the row.
    for table in Post.metadata.tables.values():
        for key in table.foreign_keys:
            if key.column is Post.__table__.c.id and key.ondelete == "CASCADE":
                changes.append(delete(table).where(key.parent.in_(among(ids))))
    changes.append(update(Post.__table__).where(Post.id.in_(among(ids))).values(
        file_removed_at=datetime.utcnow(), updated_at=Post.updated_at, file_size=0, filename="",
        original_name=None, original_sha256=None, source=None, md5=None, phash=None, width=None, height=None, duration=None,
    ))
    for change in changes:
        await db.execute(change)
    await write_down(db, _files_of(posts))


def _files_of(posts: list[Row]) -> set[tuple[str, str]]:
    return {(post.sha256, post.extension) for post in posts}
