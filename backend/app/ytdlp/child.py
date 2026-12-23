"""The process itself: one task from the server, answers as they come, and the end.

Both ways a line of JSON at a time, over the pipes the server made. The task has the cookies in it, which
are then nowhere another program could look. Answers: ``pid``, ``found`` (what the page has),
``progress``, and last ``done`` or ``failed``.
"""
from __future__ import annotations

import ctypes
import io
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import BinaryIO

from .. import public_addresses
from ..process_limits import limit_memory
from .public import public_youtube_dl
from .size_limit import SizeLimit, TooLarge

# What runs a site's own JavaScript, by yt-dlp's name for it. It starts both so that they keep it from files.
_JAVASCRIPT = ("deno", "node")
_PROGRAM_NAMES = {"deno": "Deno", "node": "Node.js"}
# Signed in, yt-dlp asks YouTube as a television, which for some accounts gets every video with copy
# protection only. The website's own players may still be given the ordinary files.
_OTHER_YOUTUBE_PLAYERS = {"youtube": {"player_client": ["web_embedded", "web_safari", "tv_samsung"]}}
_ONLY_PROTECTED = "DRM protected"
_NO_VIDEO = re.compile(rf"\[youtube.*({_ONLY_PROTECTED}|Requested format is not available|No video formats found)", re.DOTALL)
_PROGRESS_EVERY = 0.2
_LONGEST_TEXT, _MOST_FORMATS = 4000, 2000
_KEPT = (
    "id", "title", "ext", "duration", "thumbnail", "uploader", "uploader_id", "channel", "extractor", "extractor_key",
    "_type", "is_live", "live_status", "webpage_url", "width", "height", "filesize", "filesize_approx",
)
_KEPT_OF_A_FORMAT = ("format_id", "ext", "width", "height", "vcodec", "acodec", "filesize", "filesize_approx", "has_drm")


def main() -> None:
    tasks, answers = _take_the_pipes()
    lock = threading.Lock()

    def say(**answer) -> None:
        with lock:
            answers.write(json.dumps(answer).encode() + b"\n")
            answers.flush()

    say(pid=os.getpid())  # the server sends the task once it holds this process to its limits
    line = tasks.readline()
    if not line:
        return
    threading.Thread(target=_end_with_the_server, args=(tasks,), daemon=True).start()
    task = json.loads(line)
    public_addresses.follow_settings(_Rules(task))
    _limit_what_is_started(task["toolMemoryMb"])
    try:
        yt_dlp = _load(task)
    except ImportError as exc:
        say(failed="not_installed", message=str(exc))
        return
    try:
        say(done=_about(yt_dlp) if task["do"] == "about" else _fetch(task, say))
    except TooLarge:
        say(failed="too_large")
    except Exception as exc:  # noqa: BLE001 - yt-dlp and its extractors raise many kinds
        kind, text = "failed", "it needed more memory than it may use" if _ran_out_of_memory(exc) else str(exc)
        if _NO_VIDEO.search(text) and (why := _why_no_javascript(yt_dlp)):
            kind, text = "no_javascript", f"YouTube needs JavaScript for this video, and {why}."
        say(failed=kind, message=text[:_LONGEST_TEXT], version=yt_dlp.version.__version__)


class _Rules:
    def __init__(self, task: dict):
        self.allow_private_fetch, self.managed = task["allowPrivateFetch"], task["managed"]


def _take_the_pipes() -> tuple[BinaryIO, BinaryIO]:
    """The server's pipes, in place of which the standard streams lead nowhere: what is started here gets those."""
    tasks, answers = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    nowhere = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1):
        os.dup2(nowhere, stream)
    if sys.platform == "win32":
        import msvcrt

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.SetStdHandle.argtypes = [ctypes.c_ulong, ctypes.c_void_p]
        for stream, name in ((0, -10), (1, -11)):  # STD_INPUT_HANDLE, STD_OUTPUT_HANDLE
            kernel32.SetStdHandle(name & 0xFFFFFFFF, msvcrt.get_osfhandle(stream))
    return tasks, answers


def _end_with_the_server(tasks: BinaryIO) -> None:
    """Wait for the server to let go of its end, as it also does when it is killed, and stop everything."""
    tasks.read()
    if sys.platform != "win32":
        os.killpg(0, signal.SIGKILL)
    os._exit(1)


def _limit_what_is_started(megabytes: int) -> None:
    """Every program, wherever in yt-dlp it is started: FFmpeg, and what runs a site's JavaScript."""
    start = subprocess.Popen.__init__

    def start_limited(self, *args, **kwargs):
        start(self, *args, **kwargs)
        limit_memory(self, megabytes)

    subprocess.Popen.__init__ = start_limited


def _load(task: dict):
    """Import yt-dlp: the updated copy when there is one, or what the server itself would find."""
    sys.path.extend(folder for folder in task["path"] if folder not in sys.path)
    if task["copy"]:
        sys.path.insert(0, task["copy"])
    try:
        import yt_dlp
    except Exception:
        if not task["copy"]:
            raise
        # An updated app may no longer have what the copy needs. Its own yt-dlp is still there.
        sys.path.remove(task["copy"])
        for name in [name for name in sys.modules if name.partition(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
            del sys.modules[name]
        import yt_dlp
    return yt_dlp


def _fetch(task: dict, say: Callable) -> dict:
    try:
        return _fetch_with(task, say, {})
    except Exception as protected:  # noqa: BLE001 - as in main()
        if not (_NO_VIDEO.search(str(protected)) and _ONLY_PROTECTED in str(protected)):
            raise
        try:
            return _fetch_with(task, say, {"extractor_args": _OTHER_YOUTUBE_PLAYERS})
        except Exception as exc:  # noqa: BLE001
            if _NO_VIDEO.search(str(exc)):
                raise protected from exc
            raise


def _fetch_with(task: dict, say: Callable, more_options: dict) -> dict:
    # Windows takes the nowhere its messages go to for a terminal, and yt-dlp would colour them.
    options = {**task["options"], **more_options, "color": "no_color", "js_runtimes": {name: {} for name in _JAVASCRIPT}}
    if task["cookies"]:
        # yt-dlp writes what it has at the end back to where it read.
        options["cookiefile"] = io.StringIO(task["cookies"])
    limit = progress = None
    if task["do"] == "download":
        limit = SizeLimit(task["mostBytes"])
        progress = _Progress(limit, say)
        options.update(limit.options, progress_hooks=[progress])
        if task["section"]:
            start, end = task["section"]
            options["download_ranges"] = lambda *_: [{"start_time": start, "end_time": end}]
    with public_youtube_dl(options, task["singleFileOnly"]) as ydl:
        info = ydl.extract_info(task["url"], download=False)
        if info is None:
            raise ValueError("Could not extract video info")
        say(found=_facts(info))
        if limit:
            if not task["section"]:
                limit.check_announced(info)
            progress.expect(info)
            if info.get("entries"):
                ydl.download([task["url"]])
            else:
                ydl.process_ie_result(info, download=True)
    return {}


class _Progress:
    """yt-dlp's progress hook: stops what grows too large, and tells the server how far it is."""

    def __init__(self, limit: SizeLimit, say: Callable):
        self._limit, self._say = limit, say
        self._expected, self._told = 0, 0.0
        self._totals: dict[str, int] = {}

    def expect(self, info: dict) -> None:
        parts = info.get("requested_formats") or [info]
        self._expected = sum(int(part.get("filesize") or part.get("filesize_approx") or 0) for part in parts)

    def __call__(self, data: dict) -> None:
        arrived = self._limit.arrived(data)
        name = str(data.get("tmpfilename") or data.get("filename") or "")
        self._totals[name] = int(data.get("total_bytes") or data.get("total_bytes_estimate") or data.get("downloaded_bytes") or 0)
        now = time.monotonic()
        if data.get("status") != "downloading" or now - self._told < _PROGRESS_EVERY:
            return
        self._told = now
        total = max(self._expected, sum(self._totals.values()))
        self._say(progress={
            "downloadedBytes": arrived, "totalBytes": total or None,
            "speedBytesPerSec": data.get("speed"), "etaSeconds": data.get("eta"),
        })


def _facts(info: dict) -> dict:
    """What the server asks of a page, in a size it can always take."""
    formats = {
        name: [_only(_KEPT_OF_A_FORMAT, part) for part in list(info.get(name) or [])[:_MOST_FORMATS]]
        for name in ("formats", "requested_formats", "requested_downloads")
    }
    return {**_only(_KEPT, info), **formats, "entries": bool(info.get("entries"))}


def _only(names: tuple[str, ...], values: dict) -> dict:
    return {name: _plain(values.get(name)) for name in names}


def _plain(value):
    return value if value is None or isinstance(value, (bool, int, float)) else str(value)[:_LONGEST_TEXT]


def _ran_out_of_memory(exc: BaseException | None) -> bool:
    while exc is not None:
        if isinstance(exc, MemoryError):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def _why_no_javascript(yt_dlp) -> str | None:
    """Why nothing here can run what YouTube wants run. None when something can, or that is not known."""
    programs = _about(yt_dlp)["runtimes"]
    if programs is None or any(one["supported"] for one in programs):
        return None
    for one in programs:
        return f"{_PROGRAM_NAMES[one['name']]} {one['version']} is too old to run it"
    return "nothing that can run it was found"


def _about(yt_dlp) -> dict:
    """This yt-dlp, and whether it can run the JavaScript that YouTube wants run."""
    about = {"version": yt_dlp.version.__version__, "path": yt_dlp.__file__, "ejs": None, "runtimes": None}
    try:
        from yt_dlp.dependencies import yt_dlp_ejs
        from yt_dlp.globals import supported_js_runtimes
    except ImportError:  # one from before it needed any
        return about
    found = [supported_js_runtimes.value[name]().info for name in _JAVASCRIPT if name in supported_js_runtimes.value]
    return {
        **about,
        "ejs": yt_dlp_ejs.version if yt_dlp_ejs else None,
        "runtimes": [{"name": one.name, "version": one.version, "supported": one.supported} for one in found if one],
    }
