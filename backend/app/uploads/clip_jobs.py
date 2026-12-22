"""Jobs that cut a clip from a video address: probe, preview, render."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import re
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from ..core import async_session
from ..models import UploadJob
from ..media import (
    check_ffmpeg_available,
    get_video_info,
    media_input,
    preview_command,
    preview_decodes,
    subprocess_options,
)
from .clip_encode import (
    ORIGINAL_MAX_BYTES,
    RENDER_PROFILES,
    is_untrimmed,
    passthrough_command,
    render_commands,
    run_ffmpeg,
    verify_video,
)
from .job_stages import completed_stages, new_stages
from .job_state import (
    JOB_TTL,
    JobCancelled,
    JobError,
    dumps,
    fail,
    get_job,
    job_dir,
    network_slots,
    register_artifact,
    remove_artifacts,
    set_progress,
    snapshot,
    start,
    transcode_slots,
    update_job,
)
from .video_download import cached_source, download_section, keep_source_cache
from .video_source import probe_source, provider_for_url

logger = logging.getLogger(__name__)


X_CLIP_LIMIT_MS = 140_000


def clip_limit_ms(profile: str | None) -> int | None:
    # Only the X preset caps the length; original quality may take the whole video.
    return None if profile == "original" else X_CLIP_LIMIT_MS


def validate_selection(start_ms: int, end_ms: int, duration_seconds: float, profile: str | None = "x-standard") -> tuple[int, int]:
    try:
        start_ms = int(start_ms)
        end_ms = int(end_ms)
    except (TypeError, ValueError) as exc:
        raise JobError("invalid_selection", "Start and end times must be valid timecodes.") from exc
    duration_ms = round(float(duration_seconds) * 1000)
    if start_ms < 0 or end_ms <= start_ms:
        raise JobError("invalid_selection", "End time must be after start time.")
    if end_ms > duration_ms + 250:
        raise JobError("selection_out_of_bounds", "The selected end time is beyond the source duration.")
    clip_ms = end_ms - start_ms
    if clip_ms < 500:
        raise JobError("clip_too_short", "Clips must be at least 0.5 seconds long.")
    limit = clip_limit_ms(profile)
    if limit is not None and clip_ms > limit:
        raise JobError("clip_too_long", "The X-compatible preset is limited to 140 seconds.")
    return start_ms, min(end_ms, duration_ms)


async def create_remote_job(source_url: str, selection: dict | None, profile: str, idempotency_key: str | None, whole_video: bool = False, *, owner_id: int) -> dict:
    provider = provider_for_url(source_url)
    if profile not in RENDER_PROFILES:
        raise JobError("unsupported_profile", "Choose the x-standard or original render profile.")
    if whole_video:
        # Nothing to trim, so nothing to preview: the probe goes straight to the render.
        selection = {"startMs": 0}
    async with async_session() as session:
        if idempotency_key:
            # Per account: the same key from someone else is a different job.
            idempotency_key = f"{owner_id}:{idempotency_key}"
            existing = await session.execute(select(UploadJob).where(UploadJob.idempotency_key == idempotency_key))
            job = existing.scalars().first()
            if job:
                await session.refresh(job, ["artifacts"])
                return job.to_dict()
        job = UploadJob(
            owner_id=owner_id,
            kind="remote_clip",
            status="created",
            message="Created remote clip job",
            source_url=source_url.strip(),
            profile=profile,
            selection_start_ms=(selection or {}).get("startMs"),
            selection_end_ms=(selection or {}).get("endMs"),
            source_metadata_json=dumps({"wholeVideo": True} if whole_video else {}),
            idempotency_key=idempotency_key,
            expires_at=datetime.utcnow() + JOB_TTL,
        )
        session.add(job)
        await session.commit()
        job_id = job.id
    await start(job_id, run_probe)
    result = await snapshot(job_id)
    assert result is not None
    return result


async def run_probe(job_id: str, cancel: threading.Event) -> None:
    try:
        job = await get_job(job_id)
        if not job:
            return
        await update_job(job_id, status="probing", operation="probe", ready_for=None, overall_progress=0, stages=new_stages("probe"), metrics={}, error=None, cancel_requested=False)
        await set_progress(job_id, "probe", "validate", 5, "Validating video URL")
        provider = provider_for_url(job.source_url or "")
        if cancel.is_set():
            raise JobCancelled()
        await set_progress(job_id, "probe", "tools", 15, "Checking yt-dlp, FFmpeg, and FFprobe")
        if importlib.util.find_spec("yt_dlp") is None:
            raise JobError("ytdlp_missing", "yt-dlp is required.", remediation="Install or update yt-dlp in Settings.")
        if not check_ffmpeg_available() or shutil.which("ffprobe") is None:
            raise JobError("media_tools_missing", "FFmpeg and FFprobe are required.", remediation="Install FFmpeg and restart NekoBooru.")
        await set_progress(job_id, "probe", "metadata", 25, "Reading source metadata")
        async with network_slots:
            metadata = await asyncio.to_thread(probe_source, job.source_url or "", provider)
        whole_video = bool(json.loads(job.source_metadata_json or "{}").get("wholeVideo"))
        if whole_video:
            metadata["wholeVideo"] = True
        if cancel.is_set():
            raise JobCancelled()
        next_status = "awaiting_selection"
        ready_for = "selection"
        updates = {
            "status": next_status,
            "ready_for": ready_for,
            "overall_progress": 100,
            "message": "Source ready — choose a clip range",
            "source_metadata": metadata,
            "stages": completed_stages("probe"),
        }
        await update_job(job_id, **updates)
        start_ms, end_ms = job.selection_start_ms, job.selection_end_ms
        if start_ms is not None and end_ms is None:
            # An open-ended selection runs to the end of the video (within the X limit for that preset).
            limit = clip_limit_ms(job.profile)
            end_ms = metadata["durationMs"] if limit is None else min(metadata["durationMs"], int(start_ms) + limit)
            await update_job(job_id, selection_end_ms=end_ms)
        if start_ms is not None and end_ms is not None:
            validate_selection(start_ms, end_ms, metadata["duration"], job.profile)
            await (run_render if whole_video else run_sample)(job_id, cancel)
    except Exception as exc:
        await fail(job_id, exc)


def _safe_title(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 _-]+", "", value or "video").strip()
    return re.sub(r"\s+", "_", cleaned)[:80] or "video"


def _render_stages(profile: str, *, completed: bool = False, untrimmed: bool = False) -> list[dict]:
    # Original quality is one CRF pass, or a stream copy when nothing is cut; X-ready is
    # two-pass to hit its bitrate target.
    stages = completed_stages("render") if completed else new_stages("render")
    if profile != "original":
        return stages
    labels = {"download": "Download video", "pass2": "Save as MP4"} if untrimmed else {"pass2": "Encode"}
    return [{**stage, "label": labels.get(stage["id"], stage["label"])} for stage in stages if stage["id"] != "pass1"]


def _ffmpeg_progress_bridge(loop, job_id, operation, stage, base, span, label=None):
    last = {"value": -1}

    def emit(percent: int, metrics: dict):
        # Step by the stage's own percent: one overall point can be minutes of encoding.
        if percent <= last["value"]:
            return
        last["value"] = percent
        overall = base + max(0, min(100, percent)) / 100 * span
        if stage in {"pass1", "pass2"} and label is None:
            metrics = {**metrics, "encodingPass": 1 if stage == "pass1" else 2}
        text = label or stage.replace("_", " ").title()
        asyncio.run_coroutine_threadsafe(set_progress(job_id, operation, stage, overall, f"{text} {percent}%", metrics=metrics), loop)

    return emit


async def request_sample(job_id: str, start_ms: int, end_ms: int, revision: int) -> dict:
    job = await get_job(job_id)
    if not job:
        raise JobError("job_not_found", "Upload job not found.")
    if revision != job.revision:
        raise JobError("stale_revision", "The editor changed; refresh before sampling again.")
    source = json.loads(job.source_metadata_json or "{}")
    start_ms, end_ms = validate_selection(start_ms, end_ms, source.get("duration") or 0, job.profile)
    await remove_artifacts(job_id, {"sample", "timeline", "waveform", "render"})
    source.pop("wholeVideo", None)
    await update_job(job_id, source_metadata=source, selection_start_ms=start_ms, selection_end_ms=end_ms, revision=job.revision + 1, status="awaiting_selection", ready_for=None)
    await start(job_id, run_sample)
    result = await snapshot(job_id)
    assert result is not None
    return result


async def _measure_preview_source(job_id: str, source: dict, downloaded: Path, context_start: int, context_end: int, end_ms: int) -> tuple[int, int, float]:
    # Providers round the reported duration (YouTube: whole seconds), and a download
    # that runs to the end of the video is not cut to it, so the file can be a fraction
    # of a second longer or shorter. The preview is checked against the real file, and a
    # download that reached the end corrects the job's duration and an end-of-video cut.
    measured_ms = round(float(get_video_info(downloaded).get("duration") or 0) * 1000)
    if measured_ms <= 0:
        return context_end, end_ms, (context_end - context_start) / 1000
    if context_end >= source["durationMs"]:
        real_end = context_start + measured_ms
        if end_ms >= source["durationMs"]:
            end_ms = real_end
            await update_job(job_id, selection_end_ms=end_ms)
        source.update({"duration": real_end / 1000, "durationMs": real_end})
        await update_job(job_id, source_metadata=source)
    return context_start + measured_ms, end_ms, measured_ms / 1000


async def _encode_preview(job_id: str, downloaded: Path, preview_part: Path, duration: float, cancel: threading.Event) -> None:
    loop = asyncio.get_running_loop()
    await set_progress(job_id, "sample", "proxy", 55, "Starting preview encode")
    decodes = await asyncio.to_thread(preview_decodes, downloaded)
    for index, decode in enumerate(decodes):
        try:
            await asyncio.to_thread(run_ffmpeg, preview_command(downloaded, preview_part, decode), duration, cancel, _ffmpeg_progress_bridge(loop, job_id, "sample", "proxy", 55, 20))
            return
        except JobCancelled:
            raise
        except JobError:
            if index == len(decodes) - 1:
                raise
            logger.warning("Hardware decode failed partway for job %s; using software", job_id, exc_info=True)


async def run_sample(job_id: str, cancel: threading.Event) -> None:
    try:
        job = await get_job(job_id)
        if not job:
            return
        source = json.loads(job.source_metadata_json or "{}")
        start_ms, end_ms = validate_selection(job.selection_start_ms, job.selection_end_ms, source.get("duration") or 0, job.profile)
        context_start = max(0, start_ms - 5000)
        context_end = min(source["durationMs"], end_ms + 5000)
        duration = (context_end - context_start) / 1000
        loop = asyncio.get_running_loop()
        directory = job_dir(job_id)
        await update_job(job_id, status="sampling", operation="sample", ready_for=None, overall_progress=0, stages=new_stages("sample"), metrics={}, error=None, cancel_requested=False)
        await set_progress(job_id, "sample", "resolve", 5, "Resolving preview formats")
        await set_progress(job_id, "sample", "download", 10, "Downloading preview range")
        async with network_slots:
            downloaded = await asyncio.to_thread(
                download_section,
                source.get("canonicalUrl") or job.source_url or "",
                directory,
                "sample-source",
                context_start / 1000,
                context_end / 1000,
                4320 if job.profile == "original" else 480,
                cancel,
                _ffmpeg_progress_bridge(loop, job_id, "sample", "download", 10, 45),
                ORIGINAL_MAX_BYTES if job.profile == "original" else 1024 * 1024 * 1024,
                source_duration=source.get("duration"),
            )
        context_end, end_ms, duration = await _measure_preview_source(job_id, source, downloaded, context_start, context_end, end_ms)
        preview_part = directory / "sample.part.mp4"
        preview_path = directory / "sample.mp4"
        preview_part.unlink(missing_ok=True)
        async with transcode_slots:
            await _encode_preview(job_id, downloaded, preview_part, duration, cancel)
            timeline = directory / "timeline.jpg"
            await set_progress(job_id, "sample", "thumbnails", 75, "Generating timeline thumbnails")
            fps = max(0.01, 12 / max(duration, 0.5))
            await asyncio.to_thread(subprocess.run, ["ffmpeg", "-y", "-v", "error", *media_input(preview_part), "-vf", f"fps={fps},scale=160:-2,tile=12x1", "-frames:v", "1", str(timeline)], **subprocess_options(check=True, timeout=max(120, int(duration))))
            waveform = directory / "waveform.jpg"
            await set_progress(job_id, "sample", "waveform", 90, "Generating audio waveform")
            wave = await asyncio.to_thread(subprocess.run, ["ffmpeg", "-y", "-v", "error", *media_input(preview_part), "-filter_complex", "aformat=channel_layouts=mono,showwavespic=s=1200x160:colors=#6aadde", "-frames:v", "1", str(waveform)], **subprocess_options(capture_output=True, timeout=max(120, int(duration))))
            await set_progress(job_id, "sample", "verify", 95, "Verifying preview")
            info = await asyncio.to_thread(verify_video, preview_part, duration)
            preview_part.replace(preview_path)
        info.update({"contextStartMs": context_start, "contextEndMs": context_end, "selectionStartMs": start_ms, "selectionEndMs": end_ms})
        await register_artifact(job_id, "sample", preview_path, "clip-preview.mp4", info)
        await register_artifact(job_id, "timeline", timeline, "timeline.jpg", {})
        if wave.returncode == 0 and waveform.exists():
            await register_artifact(job_id, "waveform", waveform, "waveform.jpg", {})
        if job.profile == "original":
            keep_source_cache(directory, downloaded, context_start, context_end)
        else:
            downloaded.unlink(missing_ok=True)
        await update_job(job_id, status="sample_ready", ready_for="render", overall_progress=100, message="Preview ready", stages=completed_stages("sample"), metrics={})
    except Exception as exc:
        await fail(job_id, exc)


async def request_render(job_id: str, revision: int, profile: str) -> dict:
    job = await get_job(job_id)
    if not job:
        raise JobError("job_not_found", "Upload job not found.")
    if revision != job.revision:
        raise JobError("stale_revision", "The sampled selection changed; render the latest revision.")
    if job.status != "sample_ready":
        raise JobError("preview_required", "Review a sampled preview before rendering.")
    if profile not in RENDER_PROFILES:
        raise JobError("unsupported_profile", "Choose the x-standard or original render profile.")
    source = json.loads(job.source_metadata_json or "{}")
    validate_selection(job.selection_start_ms, job.selection_end_ms, source.get("duration") or 0, profile)
    await remove_artifacts(job_id, {"render"})
    await update_job(job_id, profile=profile)
    await start(job_id, run_render)
    result = await snapshot(job_id)
    assert result is not None
    return result


async def run_render(job_id: str, cancel: threading.Event) -> None:
    try:
        job = await get_job(job_id)
        if not job:
            return
        source = json.loads(job.source_metadata_json or "{}")
        profile = job.profile if job.profile in RENDER_PROFILES else "x-standard"
        start_ms, end_ms = validate_selection(job.selection_start_ms, job.selection_end_ms, source.get("duration") or 0, profile)
        pad_start = max(0, start_ms - 3000)
        pad_end = min(source["durationMs"], end_ms + 3000)
        offset = (start_ms - pad_start) / 1000
        duration = (end_ms - start_ms) / 1000
        untrimmed = is_untrimmed(profile, start_ms, end_ms, source["durationMs"])
        loop = asyncio.get_running_loop()
        directory = job_dir(job_id)
        await update_job(job_id, status="rendering", operation="render", ready_for=None, overall_progress=0, stages=_render_stages(profile, untrimmed=untrimmed), metrics={}, error=None, cancel_requested=False)
        cached = cached_source(directory, pad_start, pad_end) if profile == "original" else None
        if cached:
            downloaded, cache_start = cached
            offset = (start_ms - cache_start) / 1000
            await set_progress(job_id, "render", "download", 44, "Reusing the full-resolution download from the preview")
        else:
            await set_progress(job_id, "render", "resolve", 3, "Resolving fresh source formats")
            await set_progress(job_id, "render", "download", 5, "Downloading video" if untrimmed else "Downloading render range")
        async with network_slots:
            downloaded = downloaded if cached else await asyncio.to_thread(
                download_section,
                source.get("canonicalUrl") or job.source_url or "",
                directory,
                "render-source",
                pad_start / 1000,
                pad_end / 1000,
                4320 if profile == "original" else 1080,
                cancel,
                _ffmpeg_progress_bridge(loop, job_id, "render", "download", 5, 40),
                ORIGINAL_MAX_BYTES if profile == "original" else 1024 * 1024 * 1024,
                source_duration=source.get("duration"),
            )
        if not cached and (untrimmed or source.get("wholeVideo")):
            # No preview has corrected the provider's rounded duration yet.
            _, end_ms, _ = await _measure_preview_source(job_id, source, downloaded, pad_start, pad_end, end_ms)
            limit = clip_limit_ms(profile)
            if limit is not None and end_ms - start_ms > limit:
                end_ms = start_ms + limit
                await update_job(job_id, selection_end_ms=end_ms)
            duration = (end_ms - start_ms) / 1000
        landscape = int(source.get("width") or 16) >= int(source.get("height") or 9)
        final_part = directory / "final.part.mp4"
        final_path = directory / "final.mp4"
        commands = render_commands(profile, landscape, offset, duration, downloaded, directory / "x-pass", final_part)
        passthrough = untrimmed
        async with transcode_slots:
            final_part.unlink(missing_ok=True)
            if passthrough:
                try:
                    await asyncio.to_thread(run_ffmpeg, passthrough_command(downloaded, final_part), duration, cancel, _ffmpeg_progress_bridge(loop, job_id, "render", "pass2", 45, 45, label="Copying streams"))
                    await set_progress(job_id, "render", "verify", 92, "Verifying final clip")
                    # The streams are the download itself, and decoding a long 4K video in
                    # software takes longer than downloading it: check the metadata only.
                    info = await asyncio.to_thread(verify_video, final_part, duration, decode_check=False)
                except JobCancelled:
                    raise
                except Exception:
                    # A stream the MP4 container can't hold as-is: fall back to the encode.
                    logger.warning("Stream copy failed for job %s; re-encoding", job_id, exc_info=True)
                    passthrough = False
                    final_part.unlink(missing_ok=True)
            if not passthrough:
                if len(commands) == 1:
                    await asyncio.to_thread(run_ffmpeg, commands[0], duration, cancel, _ffmpeg_progress_bridge(loop, job_id, "render", "pass2", 45, 45, label="Encode"))
                else:
                    await asyncio.to_thread(run_ffmpeg, commands[0], duration, cancel, _ffmpeg_progress_bridge(loop, job_id, "render", "pass1", 45, 20))
                    await asyncio.to_thread(run_ffmpeg, commands[1], duration, cancel, _ffmpeg_progress_bridge(loop, job_id, "render", "pass2", 65, 25))
                await set_progress(job_id, "render", "verify", 92, "Verifying final clip")
                info = await asyncio.to_thread(verify_video, final_part, duration, strict_x=profile == "x-standard")
            final_part.replace(final_path)
        await set_progress(job_id, "render", "register", 98, "Registering reviewed artifact")
        title = _safe_title(source.get("title") or "video")
        def filename_time(milliseconds: int) -> str:
            seconds = milliseconds // 1000
            hours, seconds = divmod(seconds, 3600)
            minutes, seconds = divmod(seconds, 60)
            prefix = f"{hours}h" if hours else ""
            return f"{prefix}{minutes}m{seconds:02d}s"

        filename = f"{title}_{filename_time(start_ms)}-{filename_time(end_ms)}.mp4"
        info.update({"profile": profile, "selectionStartMs": start_ms, "selectionEndMs": end_ms, "xCompatible": profile == "x-standard", "passthrough": passthrough})
        await register_artifact(job_id, "render", final_path, filename, info)
        if not cached:
            downloaded.unlink(missing_ok=True)
        for log in directory.glob("x-pass*"):
            log.unlink(missing_ok=True)
        await update_job(job_id, status="render_ready", ready_for="publish", overall_progress=100, message="Video ready" if untrimmed else "Final clip ready for review", stages=_render_stages(profile, completed=True, untrimmed=untrimmed), metrics={})
    except Exception as exc:
        await fail(job_id, exc)
