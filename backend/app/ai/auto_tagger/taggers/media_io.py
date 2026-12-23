"""Video frames, audio, and the pictures Qwen is shown."""
from __future__ import annotations

import base64
import math
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from ....core import settings
from ....media import (
    MAIN_PICTURE,
    check_ffmpeg_available,
    get_video_info,
    media_input,
    photo_is_turned,
    run_media_tool,
    upright,
)
from ..core import AutoTagOptions, AutoTagResult
from ..registry import QWEN_ANALYSIS_MAX_SIDE, WHISPER_MAX_AUDIO_SECONDS


def _image_data_url(path: Path) -> str:
    suffix = path.suffix.lower()
    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(suffix, "image/png")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def analyze_qwen_image(tagger, path: Path, context: dict | None = None, opts: AutoTagOptions | None = None) -> AutoTagResult:
    analysis_path = _qwen_analysis_image(path)
    try:
        result = tagger.analyze_image(analysis_path, context=context, opts=opts)
        if analysis_path != path and isinstance(result.evidence, dict):
            result.evidence["sourceImage"] = str(path)
        return result
    finally:
        if analysis_path != path:
            shutil.rmtree(analysis_path.parent, ignore_errors=True)


def analyze_qwen_video_frames(
    tagger,
    frames: list[tuple[float, Path]],
    context: dict | None = None,
    opts: AutoTagOptions | None = None,
    mode: str = "single",
) -> AutoTagResult:
    if not frames:
        return AutoTagResult(enabled=True, model=getattr(tagger, "name", "qwen"), error="no_video_frames")
    if len(frames) == 1:
        result = analyze_qwen_image(tagger, frames[0][1], context=context, opts=opts)
        if isinstance(result.evidence, dict):
            result.evidence["videoFrames"] = {
                "mode": "single",
                "count": 1,
                "timestamps": [round(frames[0][0], 3)],
            }
        return result
    sheet = _qwen_frame_contact_sheet(frames)
    qwen_context = dict(context or {})
    qwen_context["qwenInputMode"] = "contact_sheet"
    try:
        result = analyze_qwen_image(tagger, sheet, context=qwen_context, opts=opts)
        if isinstance(result.evidence, dict):
            result.evidence["videoFrames"] = {
                "mode": mode,
                "count": len(frames),
                "timestamps": [round(ts, 3) for ts, _ in frames],
            }
        return result
    finally:
        shutil.rmtree(sheet.parent, ignore_errors=True)


def _qwen_analysis_image(path: Path, max_side: int = QWEN_ANALYSIS_MAX_SIDE) -> Path:
    try:
        with Image.open(path) as img:
            width, height = img.size
            if max(width, height) <= max_side and not photo_is_turned(path):
                return path
            scale = min(1, max_side / max(width, height))
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            cache_root = settings.cache_dir / "auto-tags"
            cache_root.mkdir(parents=True, exist_ok=True)
            tmpdir = Path(tempfile.mkdtemp(prefix="qwen-analysis-", dir=cache_root))
            dest = tmpdir / "image.jpg"
            resized = upright(img.convert("RGB").resize(size, Image.Resampling.LANCZOS))
            resized.save(dest, "JPEG", quality=92, optimize=True)
            return dest
    except Exception:
        return path


def _qwen_frame_contact_sheet(frames: list[tuple[float, Path]]) -> Path:
    cache_root = settings.cache_dir / "auto-tags"
    cache_root.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix="qwen-frames-", dir=cache_root))
    columns = 2 if len(frames) <= 4 else 3
    rows = max(1, math.ceil(len(frames) / columns))
    cell_w = 420
    cell_h = 420
    gap = 8
    sheet = Image.new("RGB", (columns * cell_w + (columns - 1) * gap, rows * cell_h + (rows - 1) * gap), (18, 20, 24))
    draw = ImageDraw.Draw(sheet)
    for idx, (_timestamp, frame_path) in enumerate(frames):
        x = (idx % columns) * (cell_w + gap)
        y = (idx // columns) * (cell_h + gap)
        try:
            with Image.open(frame_path) as frame:
                frame = frame.convert("RGB")
                frame.thumbnail((cell_w, cell_h), Image.Resampling.LANCZOS)
                px = x + (cell_w - frame.width) // 2
                py = y + (cell_h - frame.height) // 2
                sheet.paste(frame, (px, py))
        except Exception:
            draw.rectangle((x, y, x + cell_w - 1, y + cell_h - 1), outline=(80, 88, 96))
    dest = tmpdir / "contact-sheet.jpg"
    sheet.save(dest, "JPEG", quality=92, optimize=True)
    return dest


def _analysis_image_evidence(path: Path) -> dict:
    try:
        with Image.open(path) as img:
            return {
                "analysisImage": {
                    "width": img.width,
                    "height": img.height,
                    "maxSide": max(img.width, img.height),
                },
            }
    except Exception:
        return {}


def _chat_completion_text(output: Any) -> str:
    if isinstance(output, dict):
        choices = output.get("choices") or []
        if choices:
            choice = choices[0] or {}
            message = choice.get("message") or {}
            content = message.get("content")
            if isinstance(content, str):
                return content
            text = choice.get("text")
            if isinstance(text, str):
                return text
    return str(output or "")


def _extract_audio(source: Path, dest: Path, max_seconds: int) -> bool:
    try:
        proc = run_media_tool(
            [
                "ffmpeg", "-y", *media_input(source), "-t", str(max_seconds),
                "-vn", "-ac", "1", "-ar", "16000", str(dest),
            ],
            timeout=60,
        )
        return proc.returncode == 0 and dest.exists()
    except Exception:
        return False


def _whisper_audio_seconds(opts: AutoTagOptions) -> int:
    return max(1, min(WHISPER_MAX_AUDIO_SECONDS, int(opts.videoMaxDurationSeconds or WHISPER_MAX_AUDIO_SECONDS)))


def sample_video_frames(path: Path, opts: AutoTagOptions, *, frame_count: int, prefix: str) -> list[tuple[float, Path]]:
    if not check_ffmpeg_available():
        return []
    duration = get_video_info(path)["duration"]
    if duration and duration > opts.videoMaxDurationSeconds:
        duration = float(opts.videoMaxDurationSeconds)
    sample_opts = replace(opts, videoMaxFrames=max(1, min(8, int(frame_count or 1))))
    timestamps = frame_timestamps(duration, sample_opts)
    return extract_video_frames_at_timestamps(path, timestamps, prefix=prefix)


def sample_qwen_video_frames(path: Path, opts: AutoTagOptions) -> tuple[list[tuple[float, Path]], str]:
    if not opts.qwenVideoUseFps:
        return sample_video_frames(path, opts, frame_count=1, prefix="qwen-video-single-"), "single"
    if not check_ffmpeg_available():
        return [], "contact_sheet_2fps"
    duration = get_video_info(path)["duration"]
    if duration and duration > opts.videoMaxDurationSeconds:
        duration = float(opts.videoMaxDurationSeconds)
    timestamps = _fps_timestamps(duration, fps=2.0, max_frames=opts.qwenVideoMaxFrames)
    return extract_video_frames_at_timestamps(path, timestamps, prefix="qwen-video-2fps-"), "contact_sheet_2fps"


def sample_native_video_frames(path: Path, *, fps: float, max_frames: int) -> tuple[list[tuple[float, Path]], float]:
    """Frames spread over the whole video, and how many of them there are to a second."""
    duration = get_video_info(path)["duration"] if check_ffmpeg_available() else None
    if not duration or duration <= 0:
        return [], fps
    count = max(2, min(max_frames, round(duration * fps)))
    timestamps = [duration * (idx + 0.5) / count for idx in range(count)]
    frames = extract_video_frames_at_timestamps(path, timestamps, prefix="qwen-video-native-")
    return frames, len(frames) / duration


def _fps_timestamps(duration: float | None, *, fps: float, max_frames: int) -> list[float]:
    if not duration or duration <= 0 or fps <= 0:
        return []
    limit = max(1, min(64, int(max_frames or 1)))
    step = 1.0 / fps
    start = min(max(duration / 2.0, 0.0), step / 2.0)
    timestamps: list[float] = []
    current = start
    while current < duration and len(timestamps) < limit:
        timestamps.append(max(0.0, min(duration - 0.05, current)))
        current += step
    return sorted({round(ts, 3) for ts in timestamps})


def extract_video_frames_at_timestamps(path: Path, timestamps: list[float], *, prefix: str) -> list[tuple[float, Path]]:
    if not timestamps:
        return []
    cache_root = settings.cache_dir / "auto-tags"
    cache_root.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix=prefix, dir=cache_root))
    frames: list[tuple[float, Path]] = []
    try:
        for idx, ts in enumerate(timestamps):
            frame = tmpdir / f"frame-{idx}.jpg"
            if _extract_frame(path, frame, ts) and not _is_near_black(frame):
                frames.append((ts, frame))
        if frames:
            return frames
    except Exception:
        pass
    shutil.rmtree(tmpdir, ignore_errors=True)
    return []


def frame_timestamps(duration: float | None, opts: AutoTagOptions) -> list[float]:
    if not duration or duration <= 0:
        return []
    # A frame the user picked replaces the sampling entirely - they looked at
    # the video, the heuristic did not.
    if opts.videoFrameTime is not None:
        return [max(0.0, min(duration - 0.05, float(opts.videoFrameTime)))]
    frame_count = max(1, min(8, int(opts.videoMaxFrames or 1)))
    if opts.videoFrameStrategy == "middle" or frame_count == 1:
        points = [0.5]
    elif frame_count == 2:
        points = [1 / 3, 2 / 3]
    elif frame_count == 3:
        points = [0.25, 0.5, 0.75]
    elif frame_count == 4:
        points = [0.20, 0.40, 0.60, 0.80]
    else:
        step = 1.0 / (frame_count + 1)
        points = [step * (idx + 1) for idx in range(frame_count)]
    return [max(0.0, min(duration - 0.05, duration * p)) for p in points[:frame_count]]


def _extract_frame(source: Path, dest: Path, timestamp: float) -> bool:
    try:
        proc = run_media_tool(
            [
                "ffmpeg", "-y", "-ss", f"{timestamp:.3f}", *media_input(source),
                *MAIN_PICTURE, "-frames:v", "1", "-q:v", "2", str(dest),
            ],
            timeout=20,
        )
        return proc.returncode == 0 and dest.exists()
    except Exception:
        return False


def _is_near_black(path: Path) -> bool:
    try:
        with Image.open(path) as img:
            gray = img.convert("L").resize((32, 32))
            pixels = list(gray.getdata())
            return (sum(pixels) / max(1, len(pixels))) < 8
    except Exception:
        return False
