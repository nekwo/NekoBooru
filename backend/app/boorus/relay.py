"""Passing on the files of other NekoBoorus, straight from their server to whoever asked, never by way of the disk.

What a file is gets decided by how it begins, not by what the other server calls it:
nothing but the pictures and videos a library may hold is sent on.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from collections.abc import AsyncIterator

import httpx
from fastapi import Response
from fastapi.responses import StreamingResponse

from ..core import FairSlots, settings
from ..media import VIDEO_EXTENSIONS, content_type, real_extension
from .other_servers import BooruGone, BooruUnreachable, Place, open_file

_FILES = {
    "posts": re.compile(r"[0-9a-f]{64}\.(?:jpe?g|png|gif|webp|webm|mp4)"),
    "thumbs": re.compile(r"[0-9a-f]{64}\.jpg"),
}
_RANGE = re.compile(r"bytes=(?:\d{1,18}-\d{0,18}|-\d{1,18})")
_CONTENT_RANGE = re.compile(r"bytes (\d{1,18})-\d{1,18}/(?:\d{1,18}|\*)")
_HEAD = 4096
_CHUNK = 64 * 1024
_MOST_THUMB_BYTES = 5 * 1024**2

# A page of thumbnails is up to a hundred at once.
_slots = FairSlots(48, each=24)
# What files turned out to be, for the parts of a video that do not show it.
_known: OrderedDict[tuple, str] = OrderedDict()
_MOST_KNOWN = 1000


async def relay_file(user_id: int, place: Place, kind: str, file: str, byte_range: str | None) -> Response:
    """The file, or the part of it asked for. Raises the refusals of other_servers.py, and ServerBusy."""
    if kind not in _FILES or not _FILES[kind].fullmatch(file):
        raise BooruGone("There is no such file.")
    asked = _RANGE.fullmatch(byte_range or "")
    slot = _slots.turn_for_request(user_id)
    await slot.__aenter__()
    upstream = None

    async def close() -> None:
        await slot.__aexit__(None, None, None)
        if upstream is not None:
            await upstream.aclose()

    try:
        path, key = f"/media/{kind}/{file}", (place, kind, file)
        extension = _known.get(key) if asked else None
        if asked and extension is None and asked[0] != "bytes=0-":
            extension = await _look_at(place, path, kind)
        upstream = await open_file(place, path, asked[0] if asked else None)
        body = upstream.aiter_raw(_CHUNK)
        first, starts_at = b"", _start_of(upstream)
        if extension is None:
            if starts_at:
                raise _not_sent()
            first = await _first_bytes(body)
            extension = _kind_of(first, kind)
        _remember(key, extension)
        size = _size_of(upstream, _MOST_THUMB_BYTES if kind == "thumbs" else settings.max_direct_upload_size)
    except BaseException as exc:
        await close()
        if isinstance(exc, httpx.HTTPError):
            raise _not_sent() from exc
        raise
    headers = {
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes" if upstream.status_code == 206 or "accept-ranges" in upstream.headers else "none",
    }
    if upstream.status_code == 206:
        headers["Content-Range"] = upstream.headers["content-range"]
    if size is not None:
        headers["Content-Length"] = str(size)
    most = size if size is not None else settings.max_direct_upload_size
    return _Relayed(
        _passed_on(first, body, most), close, status_code=upstream.status_code,
        media_type=content_type(extension), headers=headers,
    )


class _Relayed(StreamingResponse):
    """Gives back its connection and its slot also when the visitor left before the first byte."""

    def __init__(self, body: AsyncIterator[bytes], close, **answer):
        super().__init__(body, **answer)
        self._close = close

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._close()


async def _passed_on(first: bytes, body: AsyncIterator[bytes], most: int) -> AsyncIterator[bytes]:
    sent = len(first)
    if first:
        yield first
    async for chunk in body:
        sent += len(chunk)
        if sent > most:
            raise httpx.DecodingError("The file is larger than its server said.")
        yield chunk


async def _look_at(place: Place, path: str, kind: str) -> str:
    upstream = await open_file(place, path, f"bytes=0-{_HEAD - 1}")
    try:
        if _start_of(upstream) != 0:
            raise _not_sent()
        return _kind_of(await _first_bytes(upstream.aiter_raw(_HEAD)), kind)
    finally:
        await upstream.aclose()


async def _first_bytes(body: AsyncIterator[bytes]) -> bytes:
    first = b""
    async for chunk in body:
        first += chunk
        if len(first) >= _HEAD:
            break
    return first


def _kind_of(first: bytes, kind: str) -> str:
    extension = real_extension(first[:_HEAD])
    if extension is None or (kind == "thumbs" and extension in VIDEO_EXTENSIONS):
        raise _not_sent()
    return extension


def _start_of(upstream: httpx.Response) -> int:
    if upstream.status_code != 206:
        return 0
    part = _CONTENT_RANGE.fullmatch(upstream.headers.get("content-range", ""))
    if part is None:
        raise _not_sent()
    return int(part[1])


def _size_of(upstream: httpx.Response, most: int) -> int | None:
    said = upstream.headers.get("content-length", "")
    if not said.isdecimal():
        return None
    if int(said) > most:
        raise _not_sent()
    return int(said)


def _not_sent() -> BooruUnreachable:
    return BooruUnreachable("The server of this booru does not send this file.")


def _remember(key: tuple, extension: str) -> None:
    _known[key] = extension
    _known.move_to_end(key)
    if len(_known) > _MOST_KNOWN:
        _known.popitem(last=False)
