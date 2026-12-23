"""The files visitors get: as they are stored, or a copy that no longer says where, when and by whom it was made.

A copy is made when it is first asked for and kept in the cache folder. For a file that
has nothing to take out only a mark is kept, and the file itself is sent.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
import uuid
from collections.abc import Sequence
from pathlib import Path

from fastapi import Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import Row, select
from sqlalchemy.orm import Session as DbSession

from ..core import DiskFull, FairSlots, async_session, calculate_sha256, record_failure, require_disk_room, settings
from ..media import (
    VIDEO_EXTENSIONS,
    MediaRefused,
    StoredFile,
    check_media,
    content_type,
    has_copy,
    original,
    transcode_slots,
    write_without_metadata,
)
from ..models import Post, PublishedBooru
from .boorus import read_open_boorus
from .invites import read_shared_libraries
from .visibility import visible_posts

logger = logging.getLogger(__name__)

# Counts up when more is taken out than before: older copies are not sent any more, nor kept.
_MADE_AS = 2

# Together the copies never take much more room than this. The ones asked for least recently go first.
_MOST_BYTES = 10 * 1024**3
_TIDY_AFTER_BYTES = 1024**3
_TIDY_EVERY = 3600
_IN_USE_SECONDS = 600
# Before a file whose copy could not be made is tried again.
_TRY_AGAIN_SECONDS = 600

# Visitors take turns as if they were one account, which no account is. A video needs FFmpeg,
# and so one of the slots that the accounts' conversions share.
_VISITORS = 0
_picture_slots = FairSlots(2)
_making: dict[Path, asyncio.Task[None]] = {}
_failed: dict[Path, float] = {}
_made_bytes = 0


class CannotBeSent(Exception):
    """The file is stored, but could not be made ready for strangers."""

    retry_after = _TRY_AGAIN_SECONDS


async def file_answer(post: Post | Row, keep_metadata: bool, request: Request, cache_control: str) -> Response | None:
    """The file for a visitor, or the part of it they ask for; None when it is not there.

    Raises CannotBeSent, and ServerBusy when too many copies are being made.
    """
    stored, copy = original(post.sha256, post.extension), _copy_path(post)
    if not keep_metadata and not await asyncio.to_thread(_is_ready, copy):
        try:
            await _have_made(stored, copy, post.sha256)
        except FileNotFoundError:
            return None
    as_stored = keep_metadata or _mark(copy).exists()
    headers = {"etag": f'"{post.sha256}{"" if as_stored else f"-bare-{_MADE_AS}"}"', "cache-control": cache_control}
    if has_copy(request.headers.get("if-none-match"), headers["etag"]):
        return Response(status_code=304, headers=headers)
    if as_stored:
        return await stored.answer(request, content_type(post.extension), headers)
    return FileResponse(copy, media_type=content_type(post.extension), headers=headers)


def sent_as_stored(posts: Sequence[Post], keep_metadata: bool) -> set[str]:
    """The hashes of those whose file goes out unchanged, as far as is known before anybody asked for it. Blocks."""
    return {post.sha256 for post in posts if keep_metadata or _mark(_copy_path(post)).exists()}


def remove_copies_of(sha256: str) -> None:
    """One that is being made or sent just now stays until tidy_copies() finds it."""
    for path in (_folder() / sha256[:2]).glob(f"{sha256}.*"):
        _remove(path)


async def tidy_loop() -> None:
    """Remove copies nobody may see any more, for as long as the app runs."""
    while True:
        try:
            await tidy_copies()
        except Exception as exc:  # noqa: BLE001 - tried again the next time
            record_failure("Clearing out copies of published files", exc)
        await asyncio.sleep(_TIDY_EVERY)


async def tidy_copies() -> None:
    await asyncio.to_thread(_remove_older)
    copies = await asyncio.to_thread(_kept_copies)
    if copies:
        async with async_session() as db:
            public = await db.run_sync(_published, {_sha256_of(path) for path in copies})
        await asyncio.to_thread(_remove_surplus, copies, public)


def _folder() -> Path:
    return settings.cache_dir / f"published-{_MADE_AS}"


def _remove_older() -> None:
    for folder in settings.cache_dir.glob("published*"):
        if folder != _folder():
            shutil.rmtree(folder, ignore_errors=True)  # what is being sent, on Windows, goes the next time


def _copy_path(post: Post | Row) -> Path:
    return _folder() / post.sha256[:2] / f"{post.sha256}{post.extension}"


def _mark(copy: Path) -> Path:
    return copy.with_name(f"{copy.name}.same")


def _sha256_of(path: Path) -> str:
    return path.name.partition(".")[0]


def _is_ready(copy: Path) -> bool:
    if _mark(copy).exists():
        return True
    try:
        os.utime(copy)  # asked for just now
    except FileNotFoundError:
        return False
    except OSError:  # being sent, on Windows
        pass
    return True


async def _have_made(stored: StoredFile, copy: Path, sha256: str) -> None:
    """Make the copy, or wait for whoever is making it."""
    if _failed.get(copy, 0) > time.monotonic():
        raise CannotBeSent
    task = _making.get(copy)
    if task is None:
        task = _making[copy] = asyncio.create_task(_make(stored, copy, sha256))
        task.add_done_callback(lambda done: _made(copy, done))
    # A visitor who leaves does not end it for the others.
    await asyncio.shield(task)


def _made(copy: Path, task: asyncio.Task[None]) -> None:
    del _making[copy]
    if not task.cancelled():
        task.exception()  # looked at, also when nobody waits any more


async def _make(stored: StoredFile, copy: Path, sha256: str) -> None:
    global _made_bytes
    slots = transcode_slots if copy.suffix.lower() in VIDEO_EXTENSIONS else _picture_slots
    async with slots.turn_for_request(_VISITORS):
        try:
            _made_bytes += await asyncio.to_thread(_write_copy, stored, copy, sha256)
        except FileNotFoundError:
            raise
        except (MediaRefused, DiskFull, OSError) as exc:
            now = time.monotonic()
            for path in [path for path, until in _failed.items() if until <= now]:
                del _failed[path]
            _failed[copy] = now + _TRY_AGAIN_SECONDS
            logger.warning("Could not make %s ready for visitors: %s", stored.name, exc)
            raise CannotBeSent from exc
    if _made_bytes >= _TIDY_AFTER_BYTES:
        _made_bytes = 0
        await tidy_copies()


def _write_copy(stored: StoredFile, copy: Path, sha256: str) -> int:
    """Returns how many bytes it takes. Raises FileNotFoundError when the file is not there."""
    size = stored.size()
    if size is None:
        raise FileNotFoundError(stored.name)
    require_disk_room(size)
    copy.parent.mkdir(parents=True, exist_ok=True)
    with stored.local() as source:
        # What it really is: a post from before files were checked may be called something else.
        extension = check_media(source).extension
        partial = copy.with_name(f"{uuid.uuid4().hex}{extension}")
        try:
            write_without_metadata(source, partial, extension)
            if calculate_sha256(partial) == sha256:
                _mark(copy).touch()
                return 0
            size = partial.stat().st_size
            partial.replace(copy)
            return size
        finally:
            partial.unlink(missing_ok=True)


def _kept_copies() -> dict[Path, os.stat_result]:
    copies = {}
    for path in _folder().glob("*/*"):
        try:
            copies[path] = path.stat()
        except FileNotFoundError:
            pass
    return copies


def _published(db: DbSession, hashes: set[str]) -> set[str]:
    """Those of these files that some open booru or invite lets out without their metadata."""
    public: set[str] = set()
    for booru in [*read_open_boorus(db, PublishedBooru.keep_metadata.is_(False)), *read_shared_libraries(db)]:
        wanted = sorted(hashes - public)
        for at in range(0, len(wanted), 500):
            some = Post.sha256.in_(wanted[at:at + 500])
            public.update(db.scalars(select(Post.sha256).where(some, visible_posts(booru))))
    return public


def _remove_surplus(copies: dict[Path, os.stat_result], public: set[str]) -> None:
    now, room = time.time(), _MOST_BYTES
    for path, info in sorted(copies.items(), key=lambda copy: copy[1].st_mtime, reverse=True):
        recent = now - info.st_mtime < _IN_USE_SECONDS
        room -= info.st_size
        # One being written has a name of its own, and is recent.
        named = len(_sha256_of(path)) == 64
        if (_sha256_of(path) in public and (room >= 0 or recent)) if named else recent:
            continue
        _remove(path)


def _remove(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:  # being sent, on Windows
        logger.info("Could not remove %s yet: %s", path, exc)
