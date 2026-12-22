"""Whether the disk has room for new files. A database on a full disk can no longer be written to."""
from __future__ import annotations

import shutil

from .config import settings

# The admin is warned once this many times the least amount of room is left.
_LOW_FACTOR = 5


class DiskFull(Exception):
    def __init__(self):
        super().__init__("The server is almost out of disk space, so nothing new can be added until its admin makes room.")


def require_disk_room(needed: int = 0) -> None:
    """Raise DiskFull unless settings.min_free_disk_mb stay free after ``needed`` more bytes. Quick enough for every chunk."""
    free, _ = _tightest_disk()
    if free - needed < _least():
        raise DiskFull()


def disk_status() -> dict:
    """For the diagnostics page: how much room there is, and a warning while that is not much."""
    free, total = _tightest_disk()
    warning = None
    if free < _least():
        warning = "The disk is full: new uploads and downloads are refused until there is more room."
    elif free < _least() * _LOW_FACTOR:
        warning = "The disk is nearly full. New uploads and downloads will soon be refused."
    return {"freeBytes": free, "totalBytes": total, "minFreeBytes": _least(), "warning": warning}


def _least() -> int:
    return settings.min_free_disk_mb * 1024 * 1024


def _tightest_disk() -> tuple[int, int]:
    """Free and total bytes. The library and the cache, where jobs work, may be on two disks."""
    usages = [shutil.disk_usage(folder) for folder in (settings.data_dir, settings.cache_dir)]
    least = min(usages, key=lambda usage: usage.free)
    return least.free, least.total
