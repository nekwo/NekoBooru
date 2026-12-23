"""Once per database: take out of the server library's videos what an older version left in them.

With "Remove hidden details" on, a video used to keep its subtitles, in which drones write where they are,
and the notes in its stream. The first start of this version writes down which videos went through that.
They are worked off in the background, one at a time, so there is one copy at most, and what is written
down is where the next start goes on. A post gets the new file, and so another hash, only when nothing of
the picture or the sound is missing; until then, and whenever something fails, it keeps the one it has.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import replace
from pathlib import Path

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from ..accounts import find_server_library, rights_now
from ..core import async_session, get_engine, require_disk_room, settings
from ..media import (
    VIDEO_EXTENSIONS,
    MediaRefused,
    StorageUnavailable,
    check_ffmpeg_available,
    files_are_here,
    original,
    video_tracks,
    write_without_metadata,
)
from ..models import VIDEOS_LISTED, Post, VideoToClean, data_repair_done, mark_data_repair_done
from .lookup import has_file
from .posts import destination_in, record_file, store_file
from .removing import remove_unused_file
from .stored_files import FileFacts, inspect_file

logger = logging.getLogger(__name__)

_PAUSE_SECONDS = 0.5  # between videos, for whoever else wants the disk


async def clean_old_videos() -> None:
    """Does nothing once every video that was written down is done."""
    await _write_down_once()
    if not await asyncio.to_thread(check_ffmpeg_available):
        return
    post_id, cleaned, left = 0, 0, 0
    while post_id := await _next(post_id):
        try:
            cleaned += await _clean(post_id)
        except StorageUnavailable:  # says nothing about this one: the next start goes on here
            raise
        except Exception as exc:  # noqa: BLE001 - one video must not stop the others
            logger.warning("The video of post %s keeps its hidden details for now: %s", post_id, exc)
            left += 1
        await asyncio.sleep(_PAUSE_SECONDS)
    if cleaned:
        logger.info("Took hidden details out of %d videos of the server library", cleaned)
    if left:
        logger.warning("%d videos of the server library keep hidden details; the next start tries them again", left)


async def _write_down_once() -> None:
    # Of any library: which one is the server's, and whether its files are cleaned, is asked for each video.
    # One without another hash from before was never cleaned, because that was off or the library private.
    went_through = select(Post.id).where(
        Post.original_sha256.is_not(None), Post.extension.in_(VIDEO_EXTENSIONS), has_file()
    )
    async with get_engine().begin() as conn:
        if not await conn.run_sync(data_repair_done, VIDEOS_LISTED):
            await conn.execute(insert(VideoToClean).prefix_with("OR IGNORE").from_select(["post_id"], went_through))
            await conn.run_sync(mark_data_repair_done, VIDEOS_LISTED)


async def _next(after: int) -> int | None:
    async with async_session() as db:
        server = await find_server_library(db)
        if server is None or not server.remove_metadata:
            return None
        # A deleted one waits: it is gone soon, or restored.
        return await db.scalar(
            select(VideoToClean.post_id)
            .join(Post, Post.id == VideoToClean.post_id)
            .where(VideoToClean.post_id > after, Post.owner_id == server.owner_id, Post.deleted_at.is_(None))
            .order_by(VideoToClean.post_id)
            .limit(1)
        )


async def _clean(post_id: int) -> bool:
    """False when there was nothing to take out."""
    async with async_session() as db:
        post = await db.get(Post, post_id)
    if post is None:
        return False
    # Named like any upload, so that one left by a crash is cleared away with those.
    path = settings.uploads_dir / f"{uuid.uuid4()}{post.extension}"
    try:
        facts = await asyncio.to_thread(_write_cleaned, post, path)
        async with async_session() as db:
            if facts is None:
                await _cross_off(db, post_id)
                await db.commit()
                return False
            await _give(db, post, path, facts)
            removed = await remove_unused_file(db, post.sha256, post.extension)
    finally:
        path.unlink(missing_ok=True)
    if not removed and not files_are_here():  # or the library would be in the storage twice in the end
        raise StorageUnavailable("a file that no post has any more could not be removed")
    return True


def _write_cleaned(post: Post, target: Path) -> FileFacts | None:
    """The facts of the new file, or None when the video says no more than it should."""
    with original(post.sha256, post.extension).local() as source:
        before = video_tracks(source)
        if not before.say_more:
            return None
        require_disk_room(post.file_size)
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        try:
            write_without_metadata(source, target, post.extension)
            if video_tracks(target).kept != before.kept:
                raise MediaRefused("The new file is not complete.")
            return replace(
                inspect_file(target), original_sha256=post.original_sha256, original_md5=post.original_md5
            )
        except BaseException:
            target.unlink(missing_ok=True)
            raise


async def _give(db: AsyncSession, cleaned: Post, path: Path, facts: FileFacts) -> None:
    """As replace_post_file(), for a file that is cleaned already, of a post that nobody edits by this."""
    post = await db.get(Post, cleaned.id)
    if post is None:
        raise LookupError("The post was removed meanwhile.")
    to = await destination_in(db, post.owner_id, await rights_now(db, post.owner_id))

    async def write_rows(phash: str | None) -> None:
        # The first change makes this the only writer: what the post is now, it stays until the commit.
        await _cross_off(db, post.id)
        await db.refresh(post)
        if post.sha256 != cleaned.sha256 or post.deleted_at is not None:
            raise LookupError("The post was changed meanwhile.")
        # Copies in other libraries stay as they are, and stay known as the same file.
        await db.execute(
            update(Post).where(Post.sha256 == cleaned.sha256, Post.original_sha256.is_(None))
            .values(
                original_sha256=post.original_sha256, original_md5=post.original_md5, updated_at=Post.updated_at
            )
        )
        edited = post.updated_at
        await record_file(db, post, facts, phash)
        # Sync clients hear of the new file, but nobody edited the post: keep its date.
        post.updated_at = edited
        flag_modified(post, "updated_at")
        await db.flush()

    await store_file(db, path, facts, to, write_rows)


async def _cross_off(db: AsyncSession, post_id: int) -> None:
    """The caller commits."""
    await db.execute(delete(VideoToClean).where(VideoToClean.post_id == post_id))
