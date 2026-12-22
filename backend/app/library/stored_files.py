"""A post's file: what the post records about it, its place in storage, its thumbnail and GIF copy."""
from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from ..core import calculate_md5, calculate_sha256, settings
from ..media import check_media, convert_video_to_gif, create_thumbnail, move_to_storage, write_without_metadata
from ..models import Post
from .similarity import phash_for_media

logger = logging.getLogger(__name__)

# One conversion at a time: FFmpeg uses every core, and two requests for the
# same post would otherwise both make its GIF.
_gif_lock = asyncio.Lock()


@dataclass(frozen=True)
class FileFacts:
    sha256: str
    md5: str
    extension: str
    file_size: int
    width: int | None
    height: int | None
    duration: float | None
    # What the file was before its metadata was taken out; None when nothing was.
    original_sha256: str | None = None


def inspect_file(path: Path) -> FileFacts:
    """What a post records about a file. Raises MediaRefused for one that no library may hold."""
    media = check_media(path)
    return FileFacts(
        sha256=calculate_sha256(path),
        md5=calculate_md5(path),
        extension=media.extension,
        file_size=path.stat().st_size,
        width=media.width,
        height=media.height,
        duration=media.duration,
    )


def remove_metadata(path: Path, facts: FileFacts) -> FileFacts:
    """Take out of a file that is not stored yet what it says about itself; returns its facts from then on."""
    # Named like any upload, so that one left by a crash is cleared away with those.
    cleaned = settings.uploads_dir / f"{uuid.uuid4()}{facts.extension}"
    cleaned.parent.mkdir(parents=True, exist_ok=True)
    try:
        write_without_metadata(path, cleaned, facts.extension)
        after = inspect_file(cleaned)
        if after.sha256 == facts.sha256:
            return facts
        shutil.move(cleaned, path)
        return replace(after, original_sha256=facts.sha256)
    finally:
        cleaned.unlink(missing_ok=True)


def make_thumbnail(source: Path, facts: FileFacts) -> tuple[Path, str | None]:
    """Make the thumbnail beside its final place; returns its path and the file's perceptual hash."""
    thumb = _thumb_path(facts.sha256).with_name(f"{uuid.uuid4()}.jpg")
    if not create_thumbnail(source, thumb, facts.extension):
        thumb.unlink(missing_ok=True)
        logger.warning("Failed to create thumbnail for %s", source)
    return thumb, phash_for_media(source, thumb, facts.extension)


def place_file(source: Path, thumb: Path, facts: FileFacts) -> None:
    """Move both into storage. What another library's post of this file put there stays as it is."""
    move_to_storage(source, facts.sha256, facts.extension)
    stored = _thumb_path(facts.sha256)
    if thumb.exists() and not stored.exists():
        thumb.replace(stored)


async def replace_thumbnail(db: AsyncSession, sha256: str, thumb: Path) -> None:
    """Put a thumbnail made again in place of the file's own; ``thumb`` is used up.

    Browsers keep a thumbnail for good, so another picture needs another
    address, in every library that has the file. The caller commits.
    """
    stored = _thumb_path(sha256)
    if stored.exists() and stored.read_bytes() == thumb.read_bytes():
        thumb.unlink()
        return
    for post in (await db.execute(select(Post).where(Post.sha256 == sha256))).scalars():
        post.thumb_version = (post.thumb_version or 0) + 1
        # Sync clients hear of the new address, but nobody edited the post: keep its date.
        flag_modified(post, "updated_at")
    await db.flush()  # from here on nobody else can add a post of this file
    thumb.replace(stored)


async def gif_copy(video: Path, sha256: str) -> Path | None:
    """The stored video as an animated GIF, made once and kept; None if the conversion failed."""
    gif = _gif_path(sha256)
    if gif.exists():
        return gif
    async with _gif_lock:
        if gif.exists():  # made while this waited
            return gif
        # Under another name until it is complete.
        partial = gif.with_name(f"{gif.stem}.{uuid.uuid4().hex}.gif")
        if not await asyncio.to_thread(convert_video_to_gif, video, partial):
            return None
        partial.replace(gif)
        return gif


def remove_file(sha256: str, extension: str, *, keep_previews: bool = False) -> None:
    """``keep_previews``: a post still has this file under another extension (.jpg and .jpeg)."""
    previews = () if keep_previews else (_thumb_path(sha256), _gif_path(sha256))
    for path in (settings.posts_dir / sha256[:2] / f"{sha256}{extension}", *previews):
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:  # e.g. still being served, on Windows
            logger.warning("Could not remove %s: %s", path, exc)


def _gif_path(sha256: str) -> Path:
    return settings.cache_dir / sha256[:2] / f"{sha256}.gif"


def _thumb_path(sha256: str) -> Path:
    return settings.thumbs_dir / sha256[:2] / f"{sha256}.jpg"
