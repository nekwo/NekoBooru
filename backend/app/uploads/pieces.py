"""Files that arrive in pieces, each a request of its own, so that a break costs one piece at most.

The pieces go straight to one file among the uploads, in order: how long it is says how
far the upload has come, also after a restart. What was declared counts towards the account's
storage limit from the start, but keeps no room on the disk: a promise is not to stop the others.
"""
from __future__ import annotations

import asyncio
import shutil
import threading
import time
from collections.abc import AsyncIterator
from pathlib import Path
from weakref import WeakValueDictionary

from fastapi import Request
from sqlalchemy import delete, select
from starlette.requests import ClientDisconnect

from ..accounts import Refusal
from ..core import DiskFull, async_session, require_disk_room, settings
from ..media import (
    MediaRefused,
    name_as_sent,
    normalize_upload_extension,
    own_upload_path,
)
from ..models import PieceUpload
from .unfinished import TooManyUploads, refuse_too_many
from .waiting import accept, require_room_to_wait

PIECE_BYTES = 16 * 1024 * 1024
_KEEP_SECONDS = 24 * 60 * 60
_WRITE_BYTES = 1024 * 1024

# While somebody holds one: for each upload, who writes to its file, and who is taking it over.
_writing: WeakValueDictionary[str, threading.Lock] = WeakValueDictionary()
_taking: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


class WrongOffset(Refusal):
    def __init__(self, received: int):
        super().__init__(409, "wrong_offset", "The next piece of this file begins somewhere else.")
        self.detail["received"] = received


async def begin(owner_id: int, name: str, size: int) -> dict:
    """Make room for a file of so many bytes. Raises Refusal."""
    extension = normalize_upload_extension(Path(name).suffix)
    if extension not in settings.allowed_extensions:
        raise Refusal(400, "unsupported_file_type", f"File type {extension} not allowed.")
    if size > settings.max_direct_upload_size:
        limit = settings.max_direct_upload_size // 1024**2
        raise Refusal(413, "upload_too_large", f"The file is larger than the limit of {limit} MB")
    async with async_session() as db:
        upload = PieceUpload(owner_id=owner_id, name=name_as_sent(name) or "unknown", extension=extension, size=size)
        db.add(upload)
        await db.flush()  # from here on this is the only writer, so what is counted now is right
        try:
            await refuse_too_many(db, owner_id)
        except TooManyUploads as exc:
            raise Refusal(429, "too_many_uploads", str(exc)) from exc
        await require_room_to_wait(db, owner_id)  # which this one is part of already
        others = await db.scalars(select(PieceUpload).where(PieceUpload.id != upload.id))
        _require_disk_room(size + sum(min(PIECE_BYTES, each.size - _received(each)) for each in others))
        _path(upload).touch()
        await db.commit()
    return _as_dict(upload)


async def look_at(upload_id: str, owner_id: int) -> dict:
    return _as_dict(await _own(upload_id, owner_id))


async def add_piece(upload_id: str, owner_id: int, offset: int, request: Request) -> int:
    """Write what the request brings behind what is there; returns how much there is then.

    What arrived before it broke off stays. When two write to one upload, whoever is
    first at a place writes there, and the other one is told to go on elsewhere.
    """
    upload = await _own(upload_id, owner_id)
    received = await asyncio.to_thread(_received, upload)
    if offset != received:
        raise WrongOffset(received)
    declared = request.headers.get("content-length", "")
    _refuse_too_much(upload, offset, offset + (int(declared) if declared.isdigit() else 0))
    at = offset
    try:
        async for data in _in_larger_parts(request.stream()):
            _refuse_too_much(upload, offset, at + len(data))
            _require_disk_room()
            at = await asyncio.to_thread(_append, upload, at, data)
    except ClientDisconnect:
        pass  # nobody hears the answer
    return at


async def finish(upload_id: str, owner_id: int) -> str:
    """Check the whole file as every upload is; returns its token, also when asked again.

    Takes no longer than ffprobe may for a video, which is half a minute.
    """
    async with _taking.setdefault(upload_id, asyncio.Lock()):
        if own_upload_path(upload_id, owner_id):
            return upload_id  # the first answer got lost
        upload = await _whole(upload_id, owner_id)
        try:
            await accept(owner_id, upload.id, _path(upload), upload.name)
        except MediaRefused as exc:
            raise Refusal(400, "unsupported_file_type", str(exc)) from exc
        finally:  # it has become a normal upload, or is gone
            await _forget(upload)
        return upload.id


async def take_whole_file(upload_id: str, owner_id: int, target: Path) -> int:
    """Move a complete file to ``target``, unchecked, and forget the upload; returns its size."""
    async with _taking.setdefault(upload_id, asyncio.Lock()):
        upload = await _whole(upload_id, owner_id)
        await asyncio.to_thread(shutil.move, _path(upload), target)  # it may be on another disk
        await _forget(upload)
        return upload.size


async def give_up(upload_id: str, owner_id: int) -> None:
    async with _taking.setdefault(upload_id, asyncio.Lock()):
        await _remove(await _own(upload_id, owner_id))


async def idle_pieces_of(owner_id: int, since: float) -> dict[str, int]:
    """The declared size of each upload of the account to which nothing has been added since then."""
    async with async_session() as db:
        uploads = (await db.scalars(select(PieceUpload).where(PieceUpload.owner_id == owner_id))).all()
    last = await asyncio.to_thread(lambda: [_last_piece_at(upload) for upload in uploads])
    return {upload.id: upload.size for upload, at in zip(uploads, last) if at < since}


async def remove_pieces_of(owner_id: int) -> None:
    """For an account that is leaving."""
    async with async_session() as db:
        uploads = (await db.scalars(select(PieceUpload).where(PieceUpload.owner_id == owner_id))).all()
    for upload in uploads:
        await _remove(upload)


async def remove_old_pieces() -> None:
    """Forget the uploads nobody has gone on with for a day."""
    async with async_session() as db:
        uploads = (await db.scalars(select(PieceUpload))).all()
    for upload in uploads:
        if time.time() - await asyncio.to_thread(_last_piece_at, upload) > _KEEP_SECONDS:
            await _remove(upload)


async def _own(upload_id: str, owner_id: int) -> PieceUpload:
    async with async_session() as db:
        upload = await db.get(PieceUpload, upload_id)
    if upload is None or upload.owner_id != owner_id:
        raise Refusal(404, "upload_not_found", "This upload is not known, or was forgotten after a day. Start it again.")
    return upload


async def _whole(upload_id: str, owner_id: int) -> PieceUpload:
    upload = await _own(upload_id, owner_id)
    received = await asyncio.to_thread(_received, upload)
    if received != upload.size:
        raise WrongOffset(received)
    return upload


async def _remove(upload: PieceUpload) -> None:
    await asyncio.to_thread(_remove_file, upload)
    await _forget(upload)


async def _forget(upload: PieceUpload) -> None:
    async with async_session() as db:
        await db.execute(delete(PieceUpload).where(PieceUpload.id == upload.id))
        await db.commit()


def _path(upload: PieceUpload) -> Path:
    # Without the record of its owner that accept_upload() makes, no route takes it for a finished upload.
    return settings.uploads_dir / f"{upload.id}{upload.extension}"


def _received(upload: PieceUpload) -> int:
    try:
        return _path(upload).stat().st_size
    except FileNotFoundError:
        return 0


def _last_piece_at(upload: PieceUpload) -> float:
    try:
        return _path(upload).stat().st_mtime
    except FileNotFoundError:
        return 0


def _append(upload: PieceUpload, at: int, data: bytes) -> int:
    with _writing.setdefault(upload.id, threading.Lock()):
        try:
            with _path(upload).open("r+b") as file:  # never made here: the upload may be over
                end = file.seek(0, 2)
                if end != at:
                    raise WrongOffset(end)
                file.write(data)
                return at + len(data)
        except FileNotFoundError as exc:
            raise Refusal(404, "upload_not_found", "This upload is over.") from exc


def _remove_file(upload: PieceUpload) -> None:
    with _writing.setdefault(upload.id, threading.Lock()):
        _path(upload).unlink(missing_ok=True)


async def _in_larger_parts(stream: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """The same bytes with fewer trips to the disk; when the stream breaks, what came before it does too."""
    waiting = bytearray()
    try:
        async for chunk in stream:
            waiting += chunk
            if len(waiting) >= _WRITE_BYTES:
                yield bytes(waiting)
                waiting.clear()
    except ClientDisconnect:
        if waiting:
            yield bytes(waiting)
        raise
    if waiting:
        yield bytes(waiting)


def _refuse_too_much(upload: PieceUpload, start: int, end: int) -> None:
    if end > upload.size:
        raise Refusal(413, "upload_too_large", "This is more than the size the upload was started with.")
    if end - start > PIECE_BYTES:
        raise Refusal(413, "piece_too_large", f"A piece has {PIECE_BYTES // 1024**2} MB at the most.")


def _require_disk_room(needed: int = 0) -> None:
    try:
        require_disk_room(needed)
    except DiskFull as exc:
        raise Refusal(507, "disk_full", str(exc)) from exc


def _as_dict(upload: PieceUpload) -> dict:
    return {
        "id": upload.id,
        "name": upload.name,
        "size": upload.size,
        "pieceSize": PIECE_BYTES,
        "received": _received(upload),
    }
