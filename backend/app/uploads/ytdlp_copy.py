"""Which yt-dlp the downloads use.

It is a Python package like any other, but a packaged app has no pip and cannot change what is inside it.
There an update is a folder in runtimes/yt-dlp, and the file ``current`` beside it has its name.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import shutil
import tempfile
from pathlib import Path

from ..core import settings


def _folder() -> Path:
    return settings.runtimes_dir / "yt-dlp"


def updated_copy() -> Path | None:
    """The folder an update was put in, to be looked in before anywhere else."""
    try:
        name = (_folder() / "current").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    copy = _folder() / name
    return copy if name and copy.parent == _folder() and (copy / "yt_dlp").is_dir() else None


def new_copy() -> Path:
    """An empty folder for an update. Nothing uses it before use_copy()."""
    _folder().mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=_folder()))


def use_copy(copy: Path) -> None:
    """Have every download from now on use this one."""
    before = updated_copy()
    chosen = _folder() / "current.new"
    chosen.write_text(copy.name, encoding="utf-8")
    os.replace(chosen, _folder() / "current")
    for other in _folder().iterdir():
        if other.is_dir() and other not in (copy, before):  # a download may still be running with the one before
            shutil.rmtree(other, ignore_errors=True)


def is_installed() -> bool:
    importlib.invalidate_caches()  # an update may have just brought it
    return updated_copy() is not None or importlib.util.find_spec("yt_dlp") is not None
