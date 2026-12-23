"""Once per database: take the text out of the thumbnails of pictures.

A thumbnail used to get the comment that stood in its picture, where a camera or
an image generator may have written anything, and everybody who sees the post gets
the thumbnail. New ones say nothing, so this pass runs in the background until it
has seen each once. The picture itself is not compressed again.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from sqlalchemy import select

from ..core import DiskFull, async_session, get_engine
from ..media import MediaRefused, StorageUnavailable, thumbnail, write_without_metadata
from ..models import THUMBNAILS_BARE, Post, data_repair_done, mark_data_repair_done
from .lookup import has_file
from .stored_files import replace_thumbnail

logger = logging.getLogger(__name__)

_BATCH = 50
# Breathing room between batches; the pass is background work, not a job.
_PAUSE_SECONDS = 0.05
# The others have no comment, or lost it already.
_PICTURES = (".jpg", ".jpeg", ".png")


async def bare_old_thumbnails() -> None:
    """Does nothing once it has finished."""
    async with get_engine().connect() as conn:
        if await conn.run_sync(data_repair_done, THUMBNAILS_BARE):
            return
    last, complete = "", True
    while True:
        wanted = select(Post.sha256).where(Post.sha256 > last, has_file(), Post.extension.in_(_PICTURES))
        async with async_session() as db:
            hashes = (await db.scalars(wanted.distinct().order_by(Post.sha256).limit(_BATCH))).all()
        if not hashes:
            break
        last = hashes[-1]
        for sha256 in hashes:
            try:
                await _bare(sha256)
            except (StorageUnavailable, DiskFull):  # says nothing about this one: all of it again at the next start
                raise
            except OSError as exc:  # being sent, on Windows
                logger.warning("The thumbnail of %s keeps its text until the next start: %s", sha256, exc)
                complete = False
        await asyncio.sleep(_PAUSE_SECONDS)
    if complete:
        async with get_engine().begin() as conn:
            await conn.run_sync(mark_data_repair_done, THUMBNAILS_BARE)


async def _bare(sha256: str) -> None:
    # The same name each time, so what a stopped pass left behind is used up by the next.
    bare = thumbnail(sha256).place_to_make(f"{sha256}.bare.jpg")
    try:
        if await asyncio.to_thread(_written_without_text, sha256, bare):
            async with async_session() as db:
                await replace_thumbnail(db, sha256, bare)
                await db.commit()
    finally:
        bare.unlink(missing_ok=True)


def _written_without_text(sha256: str, target: Path) -> bool:
    """False when there is nothing to take out, or no thumbnail."""
    try:
        with thumbnail(sha256).local() as path:
            write_without_metadata(path, target, ".jpg")
            return target.read_bytes() != path.read_bytes()
    except (FileNotFoundError, MediaRefused):
        return False
