"""Runtime yt-dlp version and update management."""
from __future__ import annotations

import asyncio
import platform
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from ..core import settings, SettingsManager
from ..media import subprocess_options
from ..runtime_paths import is_frozen
from .ytdlp_installed import installed_info, javascript_info
from .ytdlp_wheels import install_beside_app


VALID_POLICIES = {"manual", "startup_latest", "startup_pinned"}
# "Update on startup" checks PyPI at most this often. A pip run on every boot
# made each restart wait on it, and dev reloads queued one behind another.
STARTUP_CHECK_INTERVAL_SECONDS = 24 * 3600
# Let the server finish starting before pip competes with it for disk and CPU.
STARTUP_UPDATE_DELAY_SECONDS = 30


@dataclass
class YtdlpUpdateJob:
    status: str = "idle"
    target: str = "latest"
    started_at: str | None = None
    finished_at: str | None = None
    before_version: str | None = None
    after_version: str | None = None
    error: str | None = None
    output: str = ""


_job = YtdlpUpdateJob()
_lock = asyncio.Lock()


def load_settings() -> dict:
    raw = SettingsManager(settings.config_file).get_ytdlp_settings()
    policy = raw.get("updatePolicy") or raw.get("update_policy") or "manual"
    if policy not in VALID_POLICIES:
        policy = "manual"
    return {
        "updatePolicy": policy,
        "pinnedVersion": str(raw.get("pinnedVersion") or raw.get("pinned_version") or "").strip(),
    }


def save_settings(raw: dict) -> dict:
    policy = raw.get("updatePolicy") or "manual"
    if policy not in VALID_POLICIES:
        policy = "manual"
    cleaned = {
        "updatePolicy": policy,
        "pinnedVersion": str(raw.get("pinnedVersion") or "").strip(),
    }
    SettingsManager(settings.config_file).set_ytdlp_settings(cleaned)
    return cleaned


def status() -> dict:
    # While pip exchanges the files there is no telling, and the page asks every second.
    job = asdict(_job)  # first: once it says it is done, what follows is what it installed
    changing = job["status"] == "running"
    before = {"installed": True, "version": job["before_version"]} if changing and job["before_version"] else {}
    return {
        **installed_info(),
        **before,
        "javascript": None if changing or settings.managed else javascript_info(),
        **load_settings(),
        "job": job,
    }


def failed_update() -> dict | None:
    """The last update, if it failed; one that came with a start fails without anyone watching."""
    if _job.status != "failed":
        return None
    return {"what": "yt-dlp update", "message": _job.error or "", "at": _job.finished_at, "count": 1}


def _startup_marker() -> Path:
    return settings.cache_dir / "ytdlp-startup-update"


def _startup_update_due(target: str) -> bool:
    """Whether a startup update should run: once a day, or when the pin changes."""
    try:
        last_target, last_time = _startup_marker().read_text(encoding="utf-8").split("\n", 1)
        return last_target != target or time.time() - float(last_time) >= STARTUP_CHECK_INTERVAL_SECONDS
    except (OSError, ValueError):
        return True


def _record_startup_update(target: str) -> None:
    try:
        _startup_marker().parent.mkdir(parents=True, exist_ok=True)
        _startup_marker().write_text(f"{target}\n{time.time()}", encoding="utf-8")
    except OSError:
        pass


async def update_ytdlp_if_due() -> None:
    """The update a start may bring, as the saved policy says."""
    if settings.managed:
        return
    cfg = load_settings()
    if cfg["updatePolicy"] == "manual":
        return
    if cfg["updatePolicy"] == "startup_pinned" and not cfg["pinnedVersion"]:
        return
    target = cfg["pinnedVersion"] if cfg["updatePolicy"] == "startup_pinned" else "latest"
    if not _startup_update_due(target):
        return
    _record_startup_update(target)
    await start_update(target, delay=STARTUP_UPDATE_DELAY_SECONDS)


def update_under_way() -> bool:
    return _job.status in {"queued", "running"}


async def start_update(target: str = "latest", *, delay: float = 0) -> dict:
    if target != "latest":
        target = str(target or "").strip()
        if not target:
            raise ValueError("Pinned yt-dlp version is required")
    async with _lock:
        if update_under_way():
            return asdict(_job)
        _job.status = "queued"
        _job.target = target
        _job.started_at = None
        _job.finished_at = None
        # In a packaged app asking takes a second or two: an update that waits asks after its wait,
        # so that the server's start does not.
        _job.before_version = None if delay else await _installed_version()
        _job.after_version = None
        _job.error = None
        _job.output = ""
        asyncio.create_task(_run_update(target, delay=delay))
        return asdict(_job)


async def _installed_version() -> str | None:
    return (await asyncio.to_thread(installed_info)).get("version")


def _pip_log() -> Path:
    return settings.cache_dir / "ytdlp-update.log"


def _read_pip_log() -> str:
    try:
        return _pip_log().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


async def _run_update(target: str, *, delay: float = 0) -> None:
    if delay:
        await asyncio.sleep(delay)
        _job.before_version = await _installed_version()
    _job.status = "running"
    _job.started_at = datetime.utcnow().isoformat()
    try:
        if is_frozen():
            _job.output = await asyncio.to_thread(install_beside_app, target)
        elif (code := await _pip_install(target)) != 0:
            _job.status = "failed"
            _job.error = f"pip exited with code {code}"
            return

        _job.after_version = await _installed_version()
        _job.status = "completed"
    except Exception as exc:
        _job.status = "failed"
        _job.error = str(exc)
    finally:
        _job.finished_at = datetime.utcnow().isoformat()


def _deno_is_made_for_here() -> bool:
    """Elsewhere pip would fail, and yt-dlp not be updated either."""
    if sys.platform.startswith("linux") and platform.libc_ver()[0] != "glibc":
        return False
    return platform.machine() in ("AMD64", "x86_64", "aarch64", "arm64")


async def _pip_install(target: str) -> int:
    # "default" brings the part for YouTube (yt-dlp-ejs), in the version this yt-dlp names, and "deno" what runs it.
    package = "yt-dlp[default,deno]" if _deno_is_made_for_here() else "yt-dlp[default]"
    if target != "latest":
        package += f"=={target}"
    # A child process watched from the event loop rather than a thread
    # blocking in subprocess.run: Python joins executor threads at exit, so
    # a running pip used to hold the server open on shutdown and restart.
    # On shutdown pip simply finishes on its own.
    # Output goes to a file: an unread pipe could fill and stall pip.
    _pip_log().parent.mkdir(parents=True, exist_ok=True)
    with _pip_log().open("w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "pip", "install", "--upgrade", package],
            **subprocess_options(stdout=log, stderr=subprocess.STDOUT),
        )
    while proc.poll() is None:
        await asyncio.sleep(1)
    _job.output = (await asyncio.to_thread(_read_pip_log))[-12000:]
    return proc.returncode
