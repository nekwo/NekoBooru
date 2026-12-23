"""Taking a post out of a library for good, and its file off the disk."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import async_session, record_failure
from ..media import StorageUnavailable, files_are_here
from ..models import Post
from ..tags import replace_tags_for_post
from .cdn_clearing import clear_from_cdn
from .files_to_remove import cross_off, write_down
from .lookup import has_file
from .stored_files import remove_copies, remove_file

logger = logging.getLogger(__name__)

_PAUSE_SECONDS = 0.05  # between files, for whoever else waits to write


async def erase_post(db: AsyncSession, post: Post) -> None:
    """Delete the post with everything on it, and write down that its file may have to go.

    The caller commits, and then calls remove_unused_file(): the file need not wait for the hourly work.
    """
    await replace_tags_for_post(db, post, [])  # so that the tags' counts stay right
    db.expire(post, ["tags"])
    await db.delete(post)
    await db.flush()
    await write_down(db, [(post.sha256, post.extension)])


async def remove_unused_file(db: AsyncSession, sha256: str, extension: str) -> bool:
    """Remove a file from storage unless a post in any library, a deleted one that can be restored too, still has it.

    False when it could not be removed: then it is written down, and tried again every hour.
    """
    done = False
    try:
        # An update takes SQLite's write lock even when it matches nothing, so
        # nobody can add a post with this file between the check and the removal.
        await db.execute(Post.__table__.update().where(Post.id < 0).values(sha256=sha256))
        still_used = set((await db.execute(select(Post.extension).where(Post.sha256 == sha256, has_file()))).scalars())
        if extension in still_used:  # taken away from one library, or blocked in all of them
            await asyncio.to_thread(remove_copies, sha256)
            done = True
        else:
            done = await asyncio.to_thread(remove_file, sha256, extension, keep_previews=bool(still_used))
        if done:
            await cross_off(db, sha256, extension)
        await db.commit()
    except StorageUnavailable as exc:
        record_failure(f"Removing the file {sha256}{extension} from the object storage", exc)
        await db.rollback()
    except Exception:
        logger.exception("Could not remove the unused file %s%s", sha256, extension)
        await db.rollback()
    if not done:
        await write_down(db, [(sha256, extension)])
    clear_from_cdn(db, sha256)  # whatever became of the file here
    await db.commit()
    return done


async def remove_unused_files(files: Iterable[tuple[str, str]]) -> None:
    """remove_unused_file() for files that are written down already."""
    for sha256, extension in files:
        async with async_session() as db:
            done = await remove_unused_file(db, sha256, extension)
        if not done and not files_are_here():
            return  # the storage is out of reach, and the database locked while each of the others finds out
        await asyncio.sleep(_PAUSE_SECONDS)
