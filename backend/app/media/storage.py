"""Where the stored pictures, videos and thumbnails are: the only place that knows.

``original()`` and ``thumbnail()`` name a file; what can be done with it is on ``StoredFile``.
"""
from __future__ import annotations

import shutil
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import Response
from fastapi.responses import FileResponse

from ..core import settings
from .serving import small_file_response

_POSTS, _THUMBS = "posts", "thumbs"


@dataclass(frozen=True)
class StoredFile:
    folder: str
    name: str

    @property
    def extension(self) -> str:
        return self.name[self.name.index("."):]

    def exists(self) -> bool:
        return self._path.exists()

    def size(self) -> int | None:
        """In bytes; None when there is no such file."""
        try:
            return self._path.stat().st_size
        except FileNotFoundError:
            return None

    def place_to_make(self, name: str) -> Path:
        """Where to make the file so that put() is quick: beside its place, under another name."""
        return self._path.with_name(name)

    def put(self, source: Path) -> None:
        """Store ``source`` as this file, in place of what may be there. ``source`` is used up."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            source.replace(self._path)
        except OSError:  # on another disk
            shutil.move(str(source), str(self._path))

    def remove(self) -> None:
        self._path.unlink(missing_ok=True)

    def copy_to(self, target: Path) -> None:
        """Raises FileNotFoundError when there is no such file."""
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self._path, target)

    @contextmanager
    def local(self) -> Iterator[Path]:
        """A path to read the file at, for as long as the ``with`` lasts. Never write to it.

        Raises FileNotFoundError when there is no such file.
        """
        self._path.stat()
        yield self._path

    @asynccontextmanager
    async def local_async(self) -> AsyncIterator[Path]:
        """local() for async code."""
        with self.local() as path:
            yield path

    async def answer(self, media_type: str, headers: dict[str, str]) -> Response | None:
        """The file for a browser, in parts when it asks for parts; None when there is no such file."""
        if not self._path.exists():
            return None
        return FileResponse(self._path, media_type=media_type, headers=headers)

    def small_answer(self, media_type: str, cache_control: str, if_none_match: str | None) -> Response | None:
        """As answer(), all at once and with an ETag of its own. Blocks, so call it in a worker thread."""
        return small_file_response(self._path, media_type, cache_control, if_none_match)

    @property
    def _path(self) -> Path:
        root = settings.posts_dir if self.folder == _POSTS else settings.thumbs_dir
        return root / self.name[:2] / self.name


def original(sha256: str, extension: str) -> StoredFile:
    """A post's own file."""
    return StoredFile(_POSTS, f"{sha256}{extension}")


def thumbnail(sha256: str) -> StoredFile:
    return StoredFile(_THUMBS, f"{sha256}.jpg")


def storage_folders() -> dict[str, str]:
    """The folders the files are in, for the settings page and whoever opens them on this machine."""
    return {"posts": str(settings.posts_dir), "thumbs": str(settings.thumbs_dir)}
