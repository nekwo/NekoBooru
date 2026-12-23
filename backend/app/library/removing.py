"""Taking a post out of a library for good, and its file off the disk."""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import record_failure
from ..media import StorageUnavailable
from ..models import Post
from ..tags import replace_tags_for_post
from .cdn_clearing import clear_from_cdn
from .stored_files import remove_copies, remove_file

logger = logging.getLogger(__name__)


async def erase_post(db: AsyncSession, post: Post) -> None:
    """Delete the post with everything on it. The caller commits, and then looks after the file."""
    await replace_tags_for_post(db, post, [])  # so that the tags' counts stay right
    db.expire(post, ["tags"])
    await db.delete(post)
    await db.flush()


async def remove_unused_file(db: AsyncSession, sha256: str, extension: str) -> None:
    """Remove a file from storage unless a post in any library, deleted ones included, still has it."""
    try:
        # An update takes SQLite's write lock even when it matches nothing, so
        # nobody can add a post with this file between the check and the removal.
        await db.execute(Post.__table__.update().where(Post.id < 0).values(sha256=sha256))
        still_used = set((await db.execute(select(Post.extension).where(Post.sha256 == sha256))).scalars())
        if extension not in still_used:
            await asyncio.to_thread(remove_file, sha256, extension, keep_previews=bool(still_used))
        else:  # taken away from one library, or blocked in all of them
            await asyncio.to_thread(remove_copies, sha256)
        await db.commit()
    except StorageUnavailable as exc:
        record_failure(f"Removing the file {sha256}{extension} from the object storage", exc)
        await db.rollback()
    except Exception:
        logger.exception("Could not remove the unused file %s%s", sha256, extension)
        await db.rollback()
    clear_from_cdn(db, sha256)  # whatever became of the file here
    await db.commit()
