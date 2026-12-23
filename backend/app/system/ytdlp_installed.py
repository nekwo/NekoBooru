"""Which yt-dlp there is, and whether it can run the JavaScript that YouTube wants run."""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import sys
import sysconfig
import threading
from pathlib import Path

from ..core import settings
from ..uploads import YtdlpFailed, run_ytdlp, updated_ytdlp, ytdlp_is_installed

_NAMES = {"deno": "Deno", "node": "Node.js"}
# The last answer of yt-dlp about itself, and what it was asked of.
_known: tuple[tuple, dict] | None = None
_lock = threading.Lock()


def installed_info() -> dict:
    """Its version and place. Quick, for screens ask often."""
    info = {
        "installed": False, "version": None, "path": "", "pathDisplay": "",
        "python": sys.executable, "pythonDisplay": _display_path(sys.executable),
    }
    if not ytdlp_is_installed():
        return info
    folder = _folder()
    try:
        version = re.search(r"^__version__ = '([^']+)'", (folder / "version.py").read_text(encoding="utf-8"), re.MULTILINE)
        found = {"version": version[1] if version else "unknown", "path": str(folder / "__init__.py")}
    except OSError:  # the one inside a packaged app
        try:
            found = {name: _about()[name] for name in ("version", "path")}
        except YtdlpFailed as exc:
            return {**info, "error": str(exc)}
    return {**info, **found, "installed": True, "pathDisplay": _display_path(found["path"])}


def javascript_info() -> dict | None:
    """What yt-dlp needs for YouTube: a program that runs JavaScript, and a part of its own.

    ``runtime`` is the program it would use, ``tooOld`` one it found but cannot use. None when nothing
    is known, as for a yt-dlp from before it needed any. May take a few seconds.
    """
    try:
        about = _about() if ytdlp_is_installed() else {"runtimes": None}
    except YtdlpFailed:
        return None
    if about["runtimes"] is None:
        return None
    usable, too_old = (
        next(({"name": _NAMES[one["name"]], "version": one["version"]} for one in about["runtimes"] if one["supported"] is wanted), None)
        for wanted in (True, False)
    )
    return {"runtime": usable, "tooOld": None if usable else too_old, "part": bool(about["ejs"])}


def _folder() -> Path:
    if copy := updated_ytdlp():
        return copy / "yt_dlp"
    return Path(importlib.util.find_spec("yt_dlp").origin).parent


def _about() -> dict:
    """What yt-dlp says about itself, asked again only when it or the programs beside it have changed."""
    global _known
    folder = _folder()
    places = os.pathsep.join([sysconfig.get_path("scripts"), os.environ.get("PATH", "")])
    version_file = folder / "version.py"
    asked_of = (folder, version_file.stat().st_mtime_ns if version_file.exists() else None, *(shutil.which(name, path=places) for name in _NAMES))
    with _lock:
        if _known is None or _known[0] != asked_of:
            _known = asked_of, run_ytdlp("about")
        return _known[1]


def _display_path(raw_path: str) -> str:
    try:
        return str(Path(raw_path).resolve().relative_to(settings.base_dir.resolve()))
    except ValueError:
        return raw_path
