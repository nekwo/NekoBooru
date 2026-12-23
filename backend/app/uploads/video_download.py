"""Downloading the part of a video a clip needs, and keeping it for the render."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from ..accounts import without_server_paths
from ..media import MediaRefused, check_video
from .job_state import JobCancelled, JobError, require_room
from .ytdlp import YtdlpFailed, run_ytdlp


def download_section(
    url: str,
    dest_dir: Path,
    prefix: str,
    start_seconds: float,
    end_seconds: float,
    max_height: int,
    cancel: threading.Event,
    progress,
    max_bytes: int = 1024 * 1024 * 1024,
    source_duration: float | None = None,
    cookies: str | None = None,
) -> Path:
    for old in dest_dir.glob(f"{prefix}*"):
        if old.is_file():
            old.unlink(missing_ok=True)

    # A range covering the whole video goes through yt-dlp's native downloader: it is
    # chunked (fast where YouTube throttles FFmpeg's single connection) and reports
    # progress. A partial range must go through FFmpeg, which reports nothing until it
    # exits, so the growing file is what tells how far it is.
    whole = bool(source_duration) and start_seconds <= 0.5 and end_seconds >= float(source_duration) - 0.5
    opts = {
        "format": f"bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]/best",
        "outtmpl": str(dest_dir / f"{prefix}.%(ext)s"),
        "quiet": True,
        "noprogress": True,
        "no_warnings": True,
        "noplaylist": True,
        "merge_output_format": "mp4",
        "socket_timeout": 30,
        "retries": 2,
        "concurrent_fragment_downloads": 4,
    }
    if not whole:
        opts["force_keyframes_at_cuts"] = True
    files = _GrowingFiles(dest_dir, prefix, progress)

    def check() -> None:
        if cancel.is_set():
            raise JobCancelled()
        require_room()
        if not whole:
            files.look()

    def on_found(info: dict) -> None:
        files.estimate = _estimated_range_bytes(info, end_seconds - start_seconds)
        require_room(files.estimate)

    def on_progress(metrics: dict) -> None:
        if whole:
            total = metrics["totalBytes"]
            progress(int(metrics["downloadedBytes"] / total * 100) if total else 1, metrics)

    too_large = JobError("range_too_large", f"The selected range exceeded the {max_bytes // (1024 ** 3)} GB processing limit.")
    try:
        run_ytdlp(
            "download", url=url, options=opts, cookies=cookies, most_bytes=max_bytes,
            section=None if whole else (start_seconds, end_seconds),
            check=check, on_found=on_found, on_progress=on_progress,
        )
    except YtdlpFailed as exc:
        if exc.kind == "not_installed":
            raise JobError("ytdlp_missing", "yt-dlp is not installed.") from exc
        if exc.kind == "too_large":
            raise too_large from exc
        raise JobError("range_download_failed", f"Could not download the selected range: {without_server_paths(str(exc))}", retryable=True, remediation="Update yt-dlp or configure cookies in Settings.") from exc
    candidates = [path for path in dest_dir.glob(f"{prefix}.*") if path.is_file() and path.suffix not in {".part", ".ytdl"}]
    if not candidates:
        raise JobError("range_download_missing", "The range download finished without a media file.", retryable=True)
    result = max(candidates, key=lambda item: item.stat().st_size)
    try:
        downloaded_info = check_video(result)
    except MediaRefused as exc:
        result.unlink(missing_ok=True)
        raise JobError("unsupported_file_type", str(exc)) from exc
    downloaded_duration = float(downloaded_info.get("duration") or 0)
    requested_duration = end_seconds - start_seconds
    if downloaded_duration <= 0 or downloaded_duration > requested_duration + 2:
        result.unlink(missing_ok=True)
        raise JobError(
            "range_sampling_unsupported",
            "This source does not support bounded range sampling.",
            remediation="Download a short source manually and upload it as a local file.",
        )
    if result.stat().st_size > max_bytes:
        result.unlink(missing_ok=True)
        raise too_large
    return result


def _estimated_range_bytes(info: dict, range_seconds: float) -> int:
    formats = info.get("requested_formats") or [info]
    total = sum(int(fmt.get("filesize") or fmt.get("filesize_approx") or 0) for fmt in formats)
    duration = float(info.get("duration") or 0)
    if total <= 0 or duration <= 0:
        return 0
    return int(total * min(1.0, max(0.0, range_seconds) / duration))


class _GrowingFiles:
    """Progress by what is on the disk, looked at twice a second."""

    def __init__(self, folder: Path, prefix: str, progress):
        self.estimate: int | None = None  # nothing is downloaded before it is known
        self._folder, self._prefix, self._progress = folder, prefix, progress
        self._bytes, self._at = 0, time.monotonic()

    def look(self) -> None:
        now = time.monotonic()
        if self.estimate is None or now - self._at < 0.5:
            return
        try:
            downloaded = sum(path.stat().st_size for path in self._folder.glob(f"{self._prefix}*"))
        except OSError:  # one was just renamed
            return
        speed = (downloaded - self._bytes) / (now - self._at)
        self._bytes, self._at = downloaded, now
        percent = min(99, int(downloaded / self.estimate * 100)) if self.estimate else 1
        eta = int((self.estimate - downloaded) / speed) if speed > 0 and self.estimate > downloaded else None
        self._progress(percent, {"downloadedBytes": downloaded, "totalBytes": self.estimate or None, "speedBytesPerSec": speed, "etaSeconds": eta})


SOURCE_CACHE = "source-cache"


def keep_source_cache(directory: Path, downloaded: Path, start_ms: int, end_ms: int) -> None:
    # The original-quality preview is cut from a full-resolution download; keep it for the render.
    cached = directory / f"{SOURCE_CACHE}{downloaded.suffix}"
    for old in directory.glob(f"{SOURCE_CACHE}*"):
        old.unlink(missing_ok=True)
    downloaded.replace(cached)
    (directory / f"{SOURCE_CACHE}.json").write_text(json.dumps({"file": cached.name, "startMs": start_ms, "endMs": end_ms}), encoding="utf-8")


def cached_source(directory: Path, start_ms: int, end_ms: int) -> tuple[Path, int] | None:
    try:
        meta = json.loads((directory / f"{SOURCE_CACHE}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    cached = directory / str(meta.get("file") or "")
    if cached.parent != directory or not cached.is_file():
        return None
    if int(meta.get("startMs", 0)) > start_ms or int(meta.get("endMs", 0)) < end_ms:
        return None
    return cached, int(meta["startMs"])
