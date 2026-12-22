"""Computing a column from the stored files, for posts saved before it existed."""
from __future__ import annotations

import asyncio
from collections.abc import Callable

from sqlalchemy import select, update

from ..core import async_session
from ..models import Post

BATCH = 50


async def fill_missing(
    column: str,
    compute: Callable[[Post], str | None],
    *,
    owner_ids: list[int] | None = None,
    pause: float = 0,
    progress: Callable[[bool], None] | None = None,
) -> int:
    """Set ``column`` on every live post where it is NULL; returns how many got a value.

    ``owner_ids`` keeps to those libraries (None: every library).
    ``compute`` reads one post's files in a worker thread. When it has no answer
    the column becomes "", so the post is not selected again. ``pause`` is
    breathing room between files; ``progress`` hears after each one whether it
    got a value.
    """
    missing = getattr(Post, column).is_(None)
    wanted = [missing, Post.deleted_at.is_(None)]
    if owner_ids is not None:
        wanted.append(Post.owner_id.in_(owner_ids))
    filled = 0
    while True:
        async with async_session() as session:
            batch = (
                await session.execute(select(Post).where(*wanted).limit(BATCH))
            ).scalars().all()
        if not batch:
            return filled
        values: dict[int, str] = {}
        for post in batch:
            value = values[post.id] = await asyncio.to_thread(compute, post) or ""
            filled += bool(value)
            if progress:
                progress(bool(value))
            await asyncio.sleep(pause)
        async with async_session() as session:
            for post_id, value in values.items():
                # Not through the ORM, which would log the post as changed for
                # sync clients and move its date. Still NULL, or the post got a
                # new file, and its value, while the old one was being read.
                await session.execute(
                    update(Post.__table__)
                    .where(Post.id == post_id, missing)
                    .values({column: value, "updated_at": Post.updated_at})
                )
            await session.commit()
