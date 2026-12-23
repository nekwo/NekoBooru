"""A post's file: what the post records about it, its place in storage, its thumbnail and GIF copy."""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from ..core import require_disk_room, settings, sha256_and_md5
from ..media import (
    MediaFacts,
    StoredFile,
    check_media,
    checked_in_turn,
    convert_video_to_gif,
    create_thumbnail,
    decoded_in_turn,
    files_are_here,
    original,
    thumbnail,
    transcode_slots,
    write_without_metadata,
)
from ..models import Post
from .similarity import phash_for_media

logger = logging.getLogger(__name__)

_copies_elsewhere: list[Callable[[str], None]] = []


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
    original_md5: str | None = None


async def inspect_in_turn(user_id: int, path: Path) -> FileFacts:
    """inspect_file() in a worker thread, for a file that this account brings."""
    media = await checked_in_turn(user_id, path, check_media, path)
    return await asyncio.to_thread(inspect_file, path, media)


def inspect_file(path: Path, media: MediaFacts | None = None) -> FileFacts:
    """What a post records about a file. Raises MediaRefused for one that no library may hold."""
    media = media or check_media(path)
    sha256, md5 = sha256_and_md5(path)
    return FileFacts(
        sha256=sha256,
        md5=md5,
        extension=media.extension,
        file_size=path.stat().st_size,
        width=media.width,
        height=media.height,
        duration=media.duration,
    )


def link_or_copy(source: Path, target: Path) -> None:
    """The same file for whoever uses it up. Under a second name it takes no more room, and no time."""
    try:
        os.link(source, target)
    except OSError:  # on another disk, or one that cannot do this
        require_disk_room(source.stat().st_size)
        shutil.copy2(source, target)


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
        path.unlink()  # not written over: an upload job may have the same file under another name
        shutil.move(cleaned, path)
        return replace(after, original_sha256=facts.sha256, original_md5=facts.md5)
    finally:
        cleaned.unlink(missing_ok=True)


async def make_thumbnail_in_turn(user_id: int, source: Path, facts: FileFacts) -> tuple[Path, str | None]:
    """make_thumbnail() in a worker thread, for a file that this account brings."""
    return await decoded_in_turn(user_id, source, make_thumbnail, source, facts)


def make_thumbnail(source: Path, facts: FileFacts) -> tuple[Path, str | None]:
    """Make the thumbnail where place_file() takes it from; returns its path and the file's perceptual hash."""
    thumb = thumbnail(facts.sha256).place_to_make(f"{uuid.uuid4()}.jpg")
    if not create_thumbnail(source, thumb, facts.extension):
        thumb.unlink(missing_ok=True)
        logger.warning("Failed to create thumbnail for %s", source)
    return thumb, phash_for_media(source, thumb, facts.extension)


def send_ahead(source: Path, thumb: Path, facts: FileFacts) -> None:
    """Copy both to an object storage, which can take long, before the database is locked for place_file()."""
    stored, preview = original(facts.sha256, facts.extension), thumbnail(facts.sha256)
    if stored.size() != facts.file_size:
        stored.copy_from(source)
    if thumb.exists() and not preview.exists():
        preview.copy_from(thumb)


def place_file(source: Path, thumb: Path, facts: FileFacts) -> None:
    """Move both into storage. What another library's post of this file put there stays as it is."""
    stored = original(facts.sha256, facts.extension)
    if stored.size() == facts.file_size:  # it may be being read
        source.unlink()
    else:
        stored.put(source)
    preview = thumbnail(facts.sha256)
    if thumb.exists() and not preview.exists():
        preview.put(thumb)


async def replace_thumbnail(db: AsyncSession, sha256: str, thumb: Path) -> None:
    """Put a thumbnail made again in place of the file's own; ``thumb`` is used up.

    Browsers keep a thumbnail for good, so another picture needs another
    address, in every library that has the file. The caller commits.
    """
    stored = thumbnail(sha256)
    if await asyncio.to_thread(_same_content, stored, thumb):
        thumb.unlink()
        return
    for post in (await db.execute(select(Post).where(Post.sha256 == sha256))).scalars():
        post.thumb_version = (post.thumb_version or 0) + 1
        # Sync clients hear of the new address, but nobody edited the post: keep its date.
        flag_modified(post, "updated_at")
    await db.flush()  # from here on nobody else can add a post of this file
    await asyncio.to_thread(stored.put, thumb)


def _same_content(stored: StoredFile, path: Path) -> bool:
    if stored.size() != path.stat().st_size:
        return False
    with stored.local() as there:
        return there.read_bytes() == path.read_bytes()


async def gif_copy(video: StoredFile, sha256: str, user_id: int) -> Path | None:
    """The stored video as an animated GIF, made once and kept; None if the conversion failed.

    Raises ServerBusy when it is not this user's turn in time.
    """
    gif = _gif_path(sha256)
    if gif.exists():
        return gif
    async with transcode_slots.turn_for_request(user_id):
        if gif.exists():  # made while this waited
            return gif
        # Under another name until it is complete.
        partial = gif.with_name(f"{gif.stem}.{uuid.uuid4().hex}.gif")
        async with video.local_async() as source:
            made = await asyncio.to_thread(convert_video_to_gif, source, partial)
        if not made:
            return None
        partial.replace(gif)
        return gif


def remove_with_file(remove: Callable[[str], None]) -> None:
    """Have ``remove(sha256)`` delete what a package above this one keeps of a file, when the file goes or is blocked."""
    _copies_elsewhere.append(remove)


def remove_copies(sha256: str) -> None:
    for remove in _copies_elsewhere:
        remove(sha256)


def remove_file(sha256: str, extension: str, *, keep_previews: bool = False) -> bool:
    """``keep_previews``: a post still has this file under another extension (.jpg and .jpeg).

    False when something of it is still there. Raises StorageUnavailable when an object storage does not remove it.
    """
    done = True
    removals = [original(sha256, extension).remove, lambda: remove_copies(sha256)]
    if not keep_previews:
        removals += [thumbnail(sha256).remove, lambda: _gif_path(sha256).unlink(missing_ok=True)]
    for remove in removals:
        try:
            remove()
        except OSError as exc:  # e.g. still being served, on Windows
            logger.warning("Could not remove a file of %s: %s", sha256, exc)
            done = False
    return done


def _gif_path(sha256: str) -> Path:
    return settings.cache_dir / sha256[:2] / f"{sha256}.gif"
