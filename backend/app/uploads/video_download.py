"""Downloading the part of a video a clip needs, and keeping it for the render."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from ..accounts import without_server_paths
from ..media import MediaRefused, check_video
from .job_state import JobCancelled, JobError, require_room
from .ytdlp import cookie_file, public_youtube_dl
from .ytdlp_size import SizeLimit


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
) -> Path:
    try:
        import yt_dlp  # noqa: F401
    except ImportError as exc:
        raise JobError("ytdlp_missing", "yt-dlp is not installed.") from exc
    for old in dest_dir.glob(f"{prefix}*"):
        if old.is_file():
            old.unlink(missing_ok=True)

    limit = SizeLimit(max_bytes, JobError("range_too_large", f"The selected range exceeded the {max_bytes // (1024 ** 3)} GB processing limit."))
    last_emit = 0.0
    # Video and audio arrive as separate files, each counting from zero; sum them.
    per_file: dict[str, tuple[int, int]] = {}
    expected_total = 0

    def hook(data):
        nonlocal last_emit
        if cancel.is_set():
            raise JobCancelled()
        require_room()
        limit.on_progress(data)
        name = str(data.get("tmpfilename") or data.get("filename") or "")
        if data.get("status") in {"downloading", "finished"}:
            got = int(data.get("downloaded_bytes") or 0)
            per_file[name] = (got, int(data.get("total_bytes") or data.get("total_bytes_estimate") or got))
        now = time.monotonic()
        if data.get("status") == "downloading" and now - last_emit >= 0.2:
            last_emit = now
            downloaded = sum(got for got, _ in per_file.values())
            total = max(expected_total, sum(size for _, size in per_file.values()))
            percent = int(downloaded / total * 100) if total else 1
            progress(percent, {
                "downloadedBytes": downloaded,
                "totalBytes": total or None,
                "speedBytesPerSec": data.get("speed"),
                "etaSeconds": data.get("eta"),
            })

    # A range covering the whole video goes through yt-dlp's native downloader: it is
    # chunked (fast where YouTube throttles FFmpeg's single connection) and reports
    # progress. A partial range must go through FFmpeg, which reports nothing until it
    # exits, so a watcher thread reports the growing file instead.
    whole = bool(source_duration) and start_seconds <= 0.5 and end_seconds >= float(source_duration) - 0.5
    opts = {
        "format": f"bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]/best",
        "outtmpl": str(dest_dir / f"{prefix}.%(ext)s"),
        "quiet": True,
        "noprogress": True,
        "no_warnings": True,
        "noplaylist": True,
        "merge_output_format": "mp4",
        "progress_hooks": [hook],
        "socket_timeout": 30,
        "retries": 2,
        "concurrent_fragment_downloads": 4,
        **limit.options,
    }
    if not whole:
        opts["force_keyframes_at_cuts"] = True
        opts["download_ranges"] = lambda _info, _ydl: [{"start_time": start_seconds, "end_time": end_seconds}]
    cookiefile = cookie_file()
    if cookiefile:
        opts["cookiefile"] = cookiefile
    done = threading.Event()
    try:
        with public_youtube_dl(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            expected_total = _estimated_range_bytes(info, float(info.get("duration") or 0))
            require_room(_estimated_range_bytes(info, end_seconds - start_seconds))
            if not whole:
                estimate = _estimated_range_bytes(info, end_seconds - start_seconds)
                threading.Thread(target=_watch_partial_files, args=(dest_dir, prefix, estimate, done, progress), daemon=True).start()
            ydl.process_ie_result(info, download=True)
    except (JobCancelled, JobError):
        raise
    except Exception as exc:
        raise JobError("range_download_failed", f"Could not download the selected range: {without_server_paths(str(exc))}", retryable=True, remediation="Update yt-dlp or configure cookies in Settings.") from exc
    finally:
        done.set()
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
    try:
        limit.check(result.stat().st_size)
    except JobError:
        result.unlink(missing_ok=True)
        raise
    return result


def _estimated_range_bytes(info: dict, range_seconds: float) -> int:
    formats = info.get("requested_formats") or [info]
    total = sum(int(fmt.get("filesize") or fmt.get("filesize_approx") or 0) for fmt in formats)
    duration = float(info.get("duration") or 0)
    if total <= 0 or duration <= 0:
        return 0
    return int(total * min(1.0, max(0.0, range_seconds) / duration))


def _watch_partial_files(dest_dir: Path, prefix: str, estimate: int, done: threading.Event, progress) -> None:
    last_bytes, last_time = 0, time.monotonic()
    while not done.wait(0.5):
        downloaded = sum(path.stat().st_size for path in dest_dir.glob(f"{prefix}*") if path.is_file())
        now = time.monotonic()
        speed = (downloaded - last_bytes) / (now - last_time) if now > last_time else None
        last_bytes, last_time = downloaded, now
        percent = min(99, int(downloaded / estimate * 100)) if estimate else 1
        eta = int((estimate - downloaded) / speed) if estimate and speed and speed > 0 and estimate > downloaded else None
        progress(percent, {"downloadedBytes": downloaded, "totalBytes": estimate or None, "speedBytesPerSec": speed, "etaSeconds": eta})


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
