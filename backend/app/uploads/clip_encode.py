"""The FFmpeg commands that make a clip, running them, and checking what came out."""
from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path

from ..core import settings
from ..media import get_video_info, media_input, subprocess_options
from .job_state import JobCancelled, JobError


RENDER_PROFILES = {"x-standard", "original"}
ORIGINAL_MAX_BYTES = 8 * 1024 * 1024 * 1024


def original_video_filter() -> str:
    # Keep the source size and frame rate; only make it square-pixel 4:2:0 with even sides.
    return "scale=w=trunc(iw*sar/2)*2:h=trunc(ih/2)*2,setsar=1,format=yuv420p"


def x_video_filter(landscape: bool) -> str:
    max_width, max_height = (1280, 720) if landscape else (720, 1280)
    return (
        f"scale=w='min(iw,{max_width})':h='min(ih,{max_height})':"
        "force_original_aspect_ratio=decrease:force_divisible_by=2,"
        "pad=w='max(iw,ceil(ih/3/2)*2)':h='max(ih,ceil(iw/3/2)*2)':"
        "x='(ow-iw)/2':y='(oh-ih)/2':color=black,fps=30,setsar=1,format=yuv420p"
    )


def render_commands(profile: str, landscape: bool, offset: float, duration: float, downloaded: Path, passlog: Path, final_part: Path) -> list[list[str]]:
    head = ["ffmpeg", "-y", "-hide_banner", "-nostats", "-ss", f"{offset:.3f}", "-t", f"{duration:.3f}", *media_input(downloaded), "-map", "0:v:0"]
    if profile == "original":
        return [[
            *head, "-map", "0:a:0?", "-vf", original_video_filter(), "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k", "-ac", "2",
            "-movflags", "+faststart", "-progress", "pipe:1", str(final_part),
        ]]
    common = [*head, "-vf", x_video_filter(landscape), "-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-pix_fmt", "yuv420p", "-b:v", "5000k", "-maxrate", "8000k", "-bufsize", "10000k", "-g", "90", "-keyint_min", "45", "-x264-params", "open-gop=0:scenecut=40", "-flags", "+cgop", "-passlogfile", str(passlog)]
    return [
        [*common, "-an", "-pass", "1", "-f", "mp4", "-progress", "pipe:1", os.devnull],
        [*common, "-map", "0:a:0?", "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "128k", "-ac", "2", "-pass", "2", "-movflags", "+faststart", "-progress", "pipe:1", str(final_part)],
    ]


def passthrough_command(downloaded: Path, final_part: Path) -> list[str]:
    # An untrimmed original-quality clip is the download itself: copy the streams into
    # a faststart MP4 instead of re-encoding (seconds, not minutes, and no quality loss).
    return [
        "ffmpeg", "-y", "-hide_banner", "-nostats", *media_input(downloaded), "-map", "0:v:0", "-map", "0:a:0?",
        "-c", "copy", "-movflags", "+faststart", "-progress", "pipe:1", str(final_part),
    ]


def is_untrimmed(profile: str, start_ms: int, end_ms: int, duration_ms: int) -> bool:
    return profile == "original" and start_ms == 0 and end_ms >= duration_ms


def run_ffmpeg(cmd: list[str], duration: float, cancel: threading.Event, progress) -> None:
    proc = subprocess.Popen(
        cmd, **subprocess_options(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    )
    output: list[str] = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            output.append(line)
            if len(output) > 200:
                output.pop(0)
            if cancel.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise JobCancelled()
            key, _, value = line.strip().partition("=")
            if key in {"out_time_ms", "out_time_us"} and duration > 0:
                try:
                    seconds = int(value) / 1_000_000
                    progress(min(99, int(seconds / duration * 100)), {"processedMs": round(seconds * 1000), "totalMs": round(duration * 1000)})
                except ValueError:
                    pass
        code = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
    if code != 0:
        raise JobError("ffmpeg_failed", "FFmpeg could not process the selected clip.", retryable=True, remediation="Review the backend log and media-tool diagnostics.")


def verify_video(path: Path, expected_duration: float, *, strict_x: bool = False, decode_check: bool = True) -> dict:
    info = get_video_info(path)
    duration = float(info.get("duration") or 0)
    if not info.get("width") or not info.get("height") or duration <= 0:
        raise JobError("verification_failed", "Rendered clip has invalid video metadata.")
    if abs(duration - expected_duration) > max(0.05, 1 / max(float(info.get("frameRate") or 30), 1)):
        raise JobError("duration_mismatch", "Rendered duration does not match the reviewed selection.")
    if strict_x:
        width = int(info.get("width") or 0)
        height = int(info.get("height") or 0)
        frame_rate = float(info.get("frameRate") or 0)
        profile = str(info.get("profile") or "").lower()
        if info.get("codec") != "h264" or "high" not in profile:
            raise JobError("x_codec_mismatch", "Final video is not H.264 High Profile.")
        if info.get("pixelFormat") != "yuv420p" or info.get("fieldOrder") not in {"progressive", "unknown", None}:
            raise JobError("x_scan_mismatch", "Final video is not progressive YUV 4:2:0.")
        if width <= 0 or height <= 0 or width % 2 or height % 2 or abs(frame_rate - 30) > 0.01:
            raise JobError("x_dimensions_mismatch", "Final dimensions or frame rate are incompatible with X.")
        if (width >= height and (width > 1280 or height > 720)) or (height > width and (width > 720 or height > 1280)):
            raise JobError("x_dimensions_mismatch", "Final dimensions exceed the X standard preset.")
        ratio = width / height
        if ratio < 1 / 3 or ratio > 3:
            raise JobError("x_aspect_mismatch", "Final aspect ratio is outside X limits.")
        if info.get("audioCodec") not in {None, "aac"} or int(info.get("audioChannels") or 0) > 2:
            raise JobError("x_audio_mismatch", "Final audio is not AAC-LC mono/stereo.")
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=format_name:stream=codec_type,sample_aspect_ratio", "-of", "json", *media_input(path)],
            **subprocess_options(capture_output=True, text=True, timeout=30),
        )
        try:
            details = json.loads(probe.stdout) if probe.returncode == 0 else {}
        except json.JSONDecodeError:
            details = {}
        format_names = str(details.get("format", {}).get("format_name") or "").split(",")
        video_stream = next((stream for stream in details.get("streams", []) if stream.get("codec_type") == "video"), {})
        if "mp4" not in format_names or video_stream.get("sample_aspect_ratio") not in {"1:1", None}:
            raise JobError("x_container_mismatch", "Final media is not square-pixel MP4.")
    if decode_check:
        decode = subprocess.run(["ffmpeg", "-v", "error", *media_input(path), "-f", "null", os.devnull], **subprocess_options(capture_output=True, timeout=max(60, int(duration * 3))))
        if decode.returncode != 0:
            raise JobError("decode_failed", "Rendered clip failed the complete decode check.")
    output_limit = min(settings.max_upload_size, 512 * 1024 * 1024) if strict_x else ORIGINAL_MAX_BYTES
    if path.stat().st_size > output_limit:
        raise JobError("output_too_large", "Rendered clip exceeds the configured upload limit.")
    return info
