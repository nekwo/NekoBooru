"""Stored files in a bucket of an object storage that speaks S3 (NEKO_S3_*).

Files go through here piece by piece, never as a whole through memory. Whoever
needs a file on this machine gets a copy for as long as the work takes.
"""
from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import logging
import re
import time
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape, unescape

import httpx
from fastapi import HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from ..core import require_disk_room, settings
from .recent_thumbnails import RecentThumbnails
from .s3_signature import EMPTY_SHA256, query_string, signed_headers

logger = logging.getLogger(__name__)

# A larger file goes in parts of this size, so that a broken connection costs one of them.
PART_BYTES = 64 * 1024 * 1024
_CHUNK = 1024 * 1024
_SEND_CHUNK = 256 * 1024
_TIMEOUT = httpx.Timeout(60, connect=10)
# For what may be asked while the database is locked.
_QUICK = httpx.Timeout(10, connect=5)
_WAITS = (0.5, 2)
_TRY_AGAIN = {429, 500, 502, 503, 504}


class StorageUnavailable(HTTPException):
    """The storage does not answer, or refuses. Not an OSError: the file is not known to be missing."""

    def __init__(self, reason: str):
        super().__init__(503, "The server cannot reach its file storage. Try again in a moment.")
        self.reason = reason

    def __str__(self) -> str:
        return f"The file storage cannot be used: {self.reason}"


@dataclass(frozen=True)
class _Piece:
    """What is sent: read again when it has to be sent again."""

    length: int
    sha256: str
    read: Callable[[], Iterable[bytes]]


_NOTHING = _Piece(0, EMPTY_SHA256, lambda: ())


class ObjectStorage:
    """The same keys as in the local folder, after NEKO_S3_PREFIX."""

    def __init__(self) -> None:
        self._recent = RecentThumbnails()

    def size(self, key: str) -> int | None:
        with self._ask("HEAD", key, timeout=_QUICK, missing_is_fine=True) as answer:
            return None if answer.status_code == 404 else int(answer.headers["content-length"])

    def place_to_make(self, key: str, name: str) -> Path:
        # Named like any upload, so that one left by a crash is cleared away with those.
        return _place_here(str(uuid.uuid5(uuid.NAMESPACE_URL, name)), key)

    def put(self, key: str, source: Path) -> None:
        self.copy_from(key, source)
        source.unlink()

    def copy_from(self, key: str, source: Path) -> None:
        size = source.stat().st_size
        if size > PART_BYTES:
            self._send_in_parts(key, source, size)
        else:
            with self._ask("PUT", key, body=_part_of(source, 0, size)):
                pass
        self._recent.forget(key)

    def copy_to(self, key: str, target: Path) -> None:
        for wait in (*_WAITS, None):
            with self._ask("GET", key, missing_is_fine=True) as answer:
                if answer.status_code == 404:
                    raise FileNotFoundError(key)
                size = int(answer.headers["content-length"])
                require_disk_room(size)
                try:
                    with target.open("wb") as copy:
                        for chunk in answer.iter_raw(_CHUNK):
                            copy.write(chunk)
                    if target.stat().st_size == size:
                        return
                    reason = "the file arrived incomplete"
                except httpx.HTTPError as exc:
                    reason = _in_words(exc)
            if wait is None:
                raise StorageUnavailable(reason)
            time.sleep(wait)

    def remove(self, key: str) -> None:
        try:
            with self._ask("DELETE", key, timeout=_QUICK, missing_is_fine=True):
                pass
        finally:
            self._recent.forget(key)

    @contextlib.contextmanager
    def local(self, key: str) -> Iterator[Path]:
        copy = _place_here(str(uuid.uuid4()), key)
        try:
            self.copy_to(key, copy)
            yield copy
        finally:
            with contextlib.suppress(OSError):  # still open, on Windows; it goes with the uploads left behind
                copy.unlink(missing_ok=True)

    async def answer(self, key: str, request: Request, media_type: str, headers: dict[str, str]) -> Response | None:
        wanted = {}
        if_range = request.headers.get("if-range")
        if "range" in request.headers and if_range in (None, headers.get("etag")):
            wanted["range"] = request.headers["range"]
        asking = self._ask("GET", key, headers=wanted, missing_is_fine=True, allowed={416})
        found = await asyncio.to_thread(asking.__enter__)
        passed_on = {
            name: found.headers[name] for name in ("content-length", "content-range") if name in found.headers
        }
        if found.status_code in (404, 416):
            await asyncio.to_thread(asking.__exit__, None, None, None)
            if found.status_code == 404:
                return None
            passed_on.pop("content-length", None)
            return Response(status_code=416, headers={**headers, **passed_on, "cache-control": "no-store"})
        return _PassedOn(
            found.iter_raw(_SEND_CHUNK),
            lambda: asking.__exit__(None, None, None),
            status_code=found.status_code,
            media_type=media_type,
            headers={**headers, **passed_on, "accept-ranges": "bytes"},
        )

    def small_answer(
        self, key: str, media_type: str, cache_control: str, if_none_match: str | None
    ) -> Response | None:
        kept = self._recent.answer(key, media_type, cache_control, if_none_match)
        if kept is not None:
            return kept
        asked = {"if-none-match": if_none_match} if if_none_match else {}
        changes = self._recent.changes()
        with self._ask("GET", key, headers=asked, missing_is_fine=True, allowed={304}) as found:
            if found.status_code == 404:
                return None
            headers = {"etag": found.headers.get("etag", ""), "cache-control": cache_control}
            if found.status_code == 304:
                return Response(status_code=304, headers=headers)
            try:
                content = found.read()
            except httpx.HTTPError as exc:
                raise StorageUnavailable(_in_words(exc)) from exc
        self._recent.keep(key, content, changes)
        return self._recent.answer(key, media_type, cache_control, None) or Response(
            content, media_type=media_type, headers=headers
        )

    def _send_in_parts(self, key: str, source: Path, size: int) -> None:
        with self._ask("POST", key, query={"uploads": ""}) as answer:
            upload_id = _tag_in(answer.read().decode(), "UploadId")
        try:
            etags = []
            for start in range(0, size, PART_BYTES):
                query = {"partNumber": str(len(etags) + 1), "uploadId": upload_id}
                part = _part_of(source, start, min(PART_BYTES, size - start))
                with self._ask("PUT", key, query=query, body=part) as answer:
                    etags.append(answer.headers["etag"])
            parts = "".join(
                f"<Part><PartNumber>{number}</PartNumber><ETag>{escape(etag)}</ETag></Part>"
                for number, etag in enumerate(etags, 1)
            )
            whole = f"<CompleteMultipartUpload>{parts}</CompleteMultipartUpload>".encode()
            # A 404 here is a repeated question whose first answer got lost. Refusals also come as 200.
            with self._ask("POST", key, query={"uploadId": upload_id}, body=_bytes(whole), missing_is_fine=True) as answer:
                refusal = answer.read().decode()
            if self.size(key) != size:
                raise StorageUnavailable(f"a large file was not put together ({_reason_in(refusal)})")
        except BaseException:
            with contextlib.suppress(StorageUnavailable):
                with self._ask("DELETE", key, query={"uploadId": upload_id}, timeout=_QUICK, missing_is_fine=True):
                    pass
            raise

    @contextlib.contextmanager
    def _ask(
        self,
        method: str,
        key: str,
        *,
        query: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        body: _Piece = _NOTHING,
        timeout: httpx.Timeout = _TIMEOUT,
        missing_is_fine: bool = False,
        allowed: Iterable[int] = (),
    ) -> Iterator[httpx.Response]:
        """The open answer, asked for again a few times when that may help. Raises StorageUnavailable."""
        allowed = {*allowed, *((404,) if missing_is_fine else ())}
        path = quote("/".join(filter(None, (settings.s3_bucket, settings.s3_prefix.strip("/"), key))), safe="/~")
        url = f"{settings.s3_endpoint.rstrip('/')}/{path}"
        if query:
            url += f"?{query_string(query)}"
        url = str(httpx.URL(url))  # as it is sent: without a port that goes without saying
        base = {"accept-encoding": "identity", **(headers or {})}
        if method in ("PUT", "POST"):
            base["content-length"] = str(body.length)
        waits = _WAITS[:1] if timeout is _QUICK else _WAITS
        for wait in (*waits, None):
            request = _client().build_request(
                method, url, timeout=timeout, content=body.read() if body.length else None,
                headers=signed_headers(
                    method, url, base, body.sha256, key_id=settings.s3_key_id,
                    secret=settings.s3_secret.get_secret_value(), region=settings.s3_region, at=datetime.utcnow(),
                ),
            )
            try:
                answer = _client().send(request, stream=True)
            except httpx.HTTPError as exc:
                reason = _in_words(exc)
                temporary = True
            else:
                if answer.is_success or answer.status_code in allowed:
                    try:
                        yield answer
                    finally:
                        answer.close()
                    return
                temporary = answer.status_code in _TRY_AGAIN
                reason = f"HTTP {answer.status_code} {_refusal(answer)}".strip()
            if wait is None or not temporary:
                logger.warning("Object storage, %s %s: %s", method, key, reason)
                raise StorageUnavailable(reason)
            time.sleep(wait)


def _bytes(content: bytes) -> _Piece:
    return _Piece(len(content), hashlib.sha256(content).hexdigest(), lambda: (content,))


def _part_of(source: Path, start: int, length: int) -> _Piece:
    def read() -> Iterator[bytes]:
        with source.open("rb") as file:
            file.seek(start)
            left = length
            while left and (chunk := file.read(min(_CHUNK, left))):
                left -= len(chunk)
                yield chunk

    digest = hashlib.sha256()
    for chunk in read():
        digest.update(chunk)
    return _Piece(length, digest.hexdigest(), read)


class _PassedOn(StreamingResponse):
    """Lets go of the storage's answer when the visitor's is over, also when they went away."""

    def __init__(self, content: Iterator[bytes], close: Callable[[], None], **options):
        super().__init__(content, **options)
        self._close = close

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await asyncio.to_thread(self._close)


@functools.cache
def _client() -> httpx.Client:
    """One for the life of the app. As many connections as there are visitors loading something."""
    logging.getLogger("httpx").addFilter(_not_about_the_storage)
    return httpx.Client(limits=httpx.Limits(max_connections=None, max_keepalive_connections=32))


def _not_about_the_storage(record: logging.LogRecord) -> bool:
    """httpx logs every request; here that would be every picture anybody looks at."""
    return not (
        settings.s3_endpoint
        and isinstance(record.args, tuple)
        and any(str(value).startswith(settings.s3_endpoint) for value in record.args)
    )


def _place_here(name: str, key: str) -> Path:
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    return settings.uploads_dir / f"{name}{Path(key).suffix}"


def _in_words(exc: httpx.HTTPError) -> str:
    return f"{type(exc).__name__} {exc}".strip()


def _refusal(answer: httpx.Response) -> str:
    try:
        return _reason_in(answer.read().decode(errors="replace"))
    except httpx.HTTPError:
        return ""
    finally:
        answer.close()


def _reason_in(answer: str) -> str:
    """The code S3 gives for a refusal, such as SignatureDoesNotMatch."""
    return _tag_in(answer, "Code")


def _tag_in(answer: str, name: str) -> str:
    found = re.search(rf"<{name}>([^<]*)</{name}>", answer)
    return unescape(found[1]) if found else ""
