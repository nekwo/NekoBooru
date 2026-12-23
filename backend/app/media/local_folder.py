"""Stored files in the data folder of this machine, which is the default."""
from __future__ import annotations

import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import Request, Response
from fastapi.responses import FileResponse

from ..core import settings
from .serving import small_file_response


class LocalFolder:
    """A key is ``<posts|thumbs>/<first two of the name>/<name>``."""

    def size(self, key: str) -> int | None:
        try:
            return self._path(key).stat().st_size
        except FileNotFoundError:
            return None

    def put(self, key: str, source: Path) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            source.replace(path)
        except OSError:  # on another disk: a copy next to its place first, so that nobody reads half a file
            partial = self._partial(path)
            try:
                shutil.copyfile(source, partial)
                partial.replace(path)
            except BaseException:
                partial.unlink(missing_ok=True)
                raise
            source.unlink()

    def copy_from(self, key: str, source: Path) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)

    def copy_to(self, key: str, target: Path) -> None:
        shutil.copyfile(self._path(key), target)

    def remove(self, key: str) -> None:
        path = self._path(key)
        path.unlink(missing_ok=True)
        self._partial(path).unlink(missing_ok=True)  # of a put() that was killed

    @contextmanager
    def local(self, key: str) -> Iterator[Path]:
        path = self._path(key)
        path.stat()
        yield path

    async def answer(self, key: str, request: Request, media_type: str, headers: dict[str, str]) -> Response | None:
        path = self._path(key)
        # FileResponse reads from the request itself which part is wanted.
        return FileResponse(path, media_type=media_type, headers=headers) if path.exists() else None

    def small_answer(
        self, key: str, media_type: str, cache_control: str, if_none_match: str | None
    ) -> Response | None:
        return small_file_response(self._path(key), media_type, cache_control, if_none_match)

    @staticmethod
    def _partial(path: Path) -> Path:
        return path.with_name(f"{path.name}.part")

    def _path(self, key: str) -> Path:
        folder, name = key.split("/", 1)
        return {"posts": settings.posts_dir, "thumbs": settings.thumbs_dir}[folder] / name
