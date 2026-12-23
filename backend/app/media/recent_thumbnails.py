"""Thumbnails of the object storage that were asked for lately, kept on this machine within a limit."""
from __future__ import annotations

import contextlib
import threading
import uuid
from collections import OrderedDict
from pathlib import Path

from fastapi import Response

from ..core import DiskFull, require_disk_room, settings
from .serving import small_file_response


class RecentThumbnails:
    """Whoever changes a file in the storage has to forget() it here."""

    def __init__(self) -> None:
        self._lock = threading.Lock()  # held while one is read too: Windows removes no file that is open
        self._folder: Path | None = None
        # The ones asked for least recently first.
        self._sizes: OrderedDict[str, int] = OrderedDict()
        self._total = 0
        self._changes = 0

    def answer(self, key: str, media_type: str, cache_control: str, if_none_match: str | None) -> Response | None:
        with self._lock:
            self._look_around()
            if key not in self._sizes:
                return None
            self._sizes.move_to_end(key)
            return small_file_response(self._folder / key, media_type, cache_control, if_none_match)

    def changes(self) -> int:
        """To be asked before a thumbnail is fetched, for keep()."""
        return self._changes

    def keep(self, key: str, content: bytes, changes: int) -> None:
        """Keep what was fetched, unless something in the storage changed meanwhile: it may be this one."""
        with self._lock, contextlib.suppress(DiskFull, OSError):  # then it is fetched again
            self._look_around()
            limit = settings.thumb_cache_mb * 1024 * 1024
            if changes != self._changes or len(content) > limit:
                return
            require_disk_room(len(content))
            path = self._folder / key
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_name(f"{uuid.uuid4().hex}.part")
            partial.write_bytes(content)
            self._drop(key)
            partial.replace(path)
            self._sizes[key] = len(content)
            self._total += len(content)
            while self._total > limit:
                self._drop(next(iter(self._sizes)))

    def forget(self, key: str) -> None:
        with self._lock:
            self._changes += 1
            self._look_around()
            self._drop(key)

    def _drop(self, key: str) -> None:
        if key in self._sizes:
            (self._folder / key).unlink(missing_ok=True)
            self._total -= self._sizes.pop(key)

    def _look_around(self) -> None:
        """Take over what was kept before the app started."""
        folder = settings.cache_dir / "from-storage"
        if folder == self._folder:
            return
        self._folder, self._total = folder, 0
        self._sizes.clear()
        found = []
        for path in folder.rglob("*.*"):
            if path.suffix == ".part":
                path.unlink(missing_ok=True)
            else:
                info = path.stat()
                found.append((info.st_mtime, path.relative_to(folder).as_posix(), info.st_size))
        for _, key, size in sorted(found):
            self._sizes[key] = size
            self._total += size
