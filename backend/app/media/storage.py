"""Where the stored pictures, videos and thumbnails are: the only place that knows.

``original()`` and ``thumbnail()`` name a file; what can be done with it is on ``StoredFile``.
The local folder is the default, NEKO_S3_* choose object storage. Everything but the
``async`` methods blocks, so with object storage it belongs in a worker thread.
"""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import AbstractContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import Request, Response

from ..core import settings
from .local_folder import LocalFolder
from .object_storage import ObjectStorage

_HERE, _ELSEWHERE = LocalFolder(), ObjectStorage()


def files_are_here() -> bool:
    """Whether the files are on this machine, where reading one costs nothing worth mentioning."""
    return not settings.s3_endpoint


def _storage() -> LocalFolder | ObjectStorage:
    return _HERE if files_are_here() else _ELSEWHERE


@dataclass(frozen=True)
class StoredFile:
    folder: str
    name: str

    @property
    def extension(self) -> str:
        return self.name[self.name.index("."):]

    @property
    def _key(self) -> str:
        return f"{self.folder}/{self.name[:2]}/{self.name}"

    def exists(self) -> bool:
        return self.size() is not None

    def size(self) -> int | None:
        """In bytes; None when there is no such file."""
        return _storage().size(self._key)

    def place_to_make(self, name: str) -> Path:
        """Where to make the file for put(); always the same for the same name.

        Among the uploads and named like one, so that one left by a crash is cleared away with those.
        """
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        return settings.uploads_dir / f"{uuid.uuid5(uuid.NAMESPACE_URL, name)}{Path(self.name).suffix}"

    def put(self, source: Path) -> None:
        """Store ``source`` as this file, in place of what may be there. ``source`` is used up."""
        _storage().put(self._key, source)

    def copy_from(self, source: Path) -> None:
        """As put(), but ``source`` stays."""
        _storage().copy_from(self._key, source)

    def copy_to(self, target: Path) -> None:
        """Raises FileNotFoundError when there is no such file."""
        target.parent.mkdir(parents=True, exist_ok=True)
        _storage().copy_to(self._key, target)

    def remove(self) -> None:
        _storage().remove(self._key)

    def local(self) -> AbstractContextManager[Path]:
        """A path to read the file at, for as long as the ``with`` lasts. Never write to it.

        Raises FileNotFoundError when there is no such file. With object storage it is a copy.
        """
        return _storage().local(self._key)

    @asynccontextmanager
    async def local_async(self) -> AsyncIterator[Path]:
        """local() for async code."""
        lent = self.local()
        path = lent.__enter__() if files_are_here() else await asyncio.to_thread(lent.__enter__)
        try:
            yield path
        finally:
            lent.__exit__(None, None, None)

    async def answer(self, request: Request, media_type: str, headers: dict[str, str]) -> Response | None:
        """The file for a browser, or the part of it that it asks for; None when there is no such file."""
        return await _storage().answer(self._key, request, media_type, headers)

    def small_answer(self, media_type: str, cache_control: str, if_none_match: str | None) -> Response | None:
        """As answer(), all at once and with an ETag of the storage's."""
        return _storage().small_answer(self._key, media_type, cache_control, if_none_match)


def original(sha256: str, extension: str) -> StoredFile:
    """A post's own file."""
    return StoredFile("posts", f"{sha256}{extension}")


def thumbnail(sha256: str) -> StoredFile:
    return StoredFile("thumbs", f"{sha256}.jpg")


def storage_folders() -> dict[str, str]:
    """The folders the files are in, for whoever opens them on this machine; empty with object storage."""
    here = files_are_here()
    return {"posts": str(settings.posts_dir) if here else "", "thumbs": str(settings.thumbs_dir) if here else ""}
