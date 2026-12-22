"""A post's file: what the post records about it, its place in storage, its thumbnail and GIF copy."""
from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm.attributes import flag_modified

from ..core import calculate_md5, calculate_sha256, settings
from ..media import convert_video_to_gif, create_thumbnail, get_media_info, move_to_storage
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


def inspect_file(path: Path) -> FileFacts:
    extension = path.suffix.lower()
    media = get_media_info(path, extension)
    return FileFacts(
        sha256=calculate_sha256(path),
        md5=calculate_md5(path),
        extension=extension,
        file_size=path.stat().st_size,
        width=media.get("width"),
        height=media.get("height"),
        duration=media.get("duration"),
    )


def make_thumbnail(source: Path, facts: FileFacts) -> tuple[Path, str | None]:
    """Make the thumbnail beside its final place; returns its path and the file's perceptual hash."""
    thumb = _thumb_path(facts.sha256).with_name(f"{uuid.uuid4()}.jpg")
    if not create_thumbnail(source, thumb, facts.extension):
        thumb.unlink(missing_ok=True)
        logger.warning("Failed to create thumbnail for %s", source)
    return thumb, phash_for_media(source, thumb, facts.extension)


def place_file(source: Path, thumb: Path, facts: FileFacts) -> None:
    move_to_storage(source, facts.sha256, facts.extension)
    if thumb.exists():
        thumb.replace(_thumb_path(facts.sha256))


def replace_thumbnail(post: Post, thumb: Path) -> None:
    """Put a thumbnail made again in place of the post's own; ``thumb`` is used up.

    Browsers keep a thumbnail for good, so another picture needs another
    address. The caller commits.
    """
    stored = settings.thumbs_dir / post.thumb_path
    if stored.exists() and stored.read_bytes() == thumb.read_bytes():
        thumb.unlink()
        return
    thumb.replace(stored)
    post.thumb_version = (post.thumb_version or 0) + 1
    # Sync clients hear of the new address, but nobody edited the post: keep its date.
    flag_modified(post, "updated_at")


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


def remove_file(sha256: str, extension: str) -> None:
    for path in (
        settings.posts_dir / sha256[:2] / f"{sha256}{extension}",
        _thumb_path(sha256),
        _gif_path(sha256),
    ):
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:  # e.g. still being served, on Windows
            logger.warning("Could not remove %s: %s", path, exc)


def _gif_path(sha256: str) -> Path:
    return settings.cache_dir / sha256[:2] / f"{sha256}.gif"


def _thumb_path(sha256: str) -> Path:
    return settings.thumbs_dir / sha256[:2] / f"{sha256}.jpg"
