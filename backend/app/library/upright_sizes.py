"""Once per database: correct the posts of turned photos and videos.

A phone stores a portrait picture on its side with a note to turn it. Posts used
to record the size as stored, and photos got a sideways thumbnail. New posts are
right, so this pass runs in the background until it has seen every post once.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from ..core import DiskFull, async_session, get_engine
from ..media import (
    StorageUnavailable,
    check_ffmpeg_available,
    create_thumbnail,
    get_media_info,
    original,
    photo_is_turned,
    thumbnail,
)
from ..models import SIZES_UPRIGHT, Post, data_repair_done, mark_data_repair_done
from .lookup import has_file
from .similarity import phash_for_media
from .stored_files import replace_thumbnail

logger = logging.getLogger(__name__)

BATCH = 50
# Breathing room between batches; the pass is background work, not a job.
PAUSE_SECONDS = 0.05
# Not PNG: cameras do not write it, and finding its EXIF can mean decoding the whole picture.
PHOTOS = (".jpg", ".jpeg", ".webp")
VIDEOS = (".mp4", ".webm")


@dataclass
class Correction:
    post_id: int
    sha256: str
    width: int
    height: int
    # A turned photo's new thumbnail, beside its final place, and its hash.
    thumb: Path | None = None
    phash: str | None = None


async def correct_turned_posts() -> int:
    """Returns how many posts were corrected; does nothing once it has finished."""
    async with get_engine().connect() as conn:
        if await conn.run_sync(data_repair_done, SIZES_UPRIGHT):
            return 0
    corrected, last_id, extensions = 0, 0, PHOTOS
    # Without FFmpeg the photos are corrected now and the videos on a later start.
    complete = await asyncio.to_thread(check_ffmpeg_available)
    if complete:
        extensions += VIDEOS
    while True:
        async with async_session() as session:
            posts = (
                await session.execute(
                    select(Post).where(Post.id > last_id, has_file(), Post.extension.in_(extensions)).order_by(Post.id).limit(BATCH)
                )
            ).scalars().all()
        if not posts:
            break
        last_id = posts[-1].id
        for correction in await asyncio.to_thread(_corrections, posts):
            try:
                corrected += await _apply(correction)
            except OSError as exc:  # e.g. the old thumbnail is being served, on Windows
                logger.warning("Post %s stays turned until the next start: %s", correction.post_id, exc)
                complete = False
        await asyncio.sleep(PAUSE_SECONDS)
    if complete:
        async with get_engine().begin() as conn:
            await conn.run_sync(mark_data_repair_done, SIZES_UPRIGHT)
    if corrected:
        logger.info("Corrected %d posts of turned photos and videos", corrected)
    return corrected


def _corrections(posts: list[Post]) -> list[Correction]:
    found = []
    for post in posts:
        try:
            correction = _photo_correction(post) if post.extension in PHOTOS else _video_correction(post)
        except (StorageUnavailable, DiskFull):  # says nothing about this post: all of it again at the next start
            raise
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the pass
            logger.warning("Could not check whether post %s is turned: %s", post.id, exc)
            continue
        if correction:
            found.append(correction)
    return found


def _photo_correction(post: Post) -> Correction | None:
    with original(post.sha256, post.extension).local() as source:
        return _turned_photo(post, source)


def _turned_photo(post: Post, source: Path) -> Correction | None:
    if not photo_is_turned(source):
        return None
    size = get_media_info(source, post.extension)
    # The same name each time, so what a stopped pass left behind is used up by the next.
    # One per post, for two of a batch may have the same file.
    thumb = thumbnail(post.sha256).place_to_make(f"{post.sha256}.{post.id}.upright.jpg")
    if not size["width"] or not create_thumbnail(source, thumb, post.extension):
        thumb.unlink(missing_ok=True)
        return None
    phash = phash_for_media(source, thumb, post.extension)
    return Correction(post.id, post.sha256, size["width"], size["height"], thumb, phash)


def _video_correction(post: Post) -> Correction | None:
    if not post.width or not post.height or _thumbnail_agrees(post):
        return None
    with original(post.sha256, post.extension).local() as source:
        size = get_media_info(source, post.extension)
    if (size["width"], size["height"]) != (post.height, post.width):
        return None
    return Correction(post.id, post.sha256, size["width"], size["height"])


def _thumbnail_agrees(post: Post) -> bool:
    """Whether the thumbnail has the shape of the recorded size.

    FFmpeg always made video thumbnails upright, so only the few that disagree,
    or are missing, need the slow look at the video itself.
    """
    try:
        with thumbnail(post.sha256).local() as path, Image.open(path) as thumb:
            width, height = thumb.size
    except OSError:
        return False
    return (width > height, width < height) == (post.width > post.height, post.width < post.height)


async def _apply(correction: Correction) -> bool:
    try:
        async with async_session() as session:
            post = await session.get(Post, correction.post_id)
            if post is None or post.sha256 != correction.sha256:
                return False  # deleted, or given another file meanwhile
            phash = post.phash
            if correction.thumb:
                await replace_thumbnail(session, post.sha256, correction.thumb)
                phash = correction.phash
            if (post.width, post.height, post.phash) != (correction.width, correction.height, phash):
                post.width, post.height, post.phash = correction.width, correction.height, phash
                # Sync clients hear of the new size, but nobody edited the post: keep its date.
                flag_modified(post, "updated_at")
            await session.commit()
            return True
    finally:
        if correction.thumb:
            correction.thumb.unlink(missing_ok=True)
