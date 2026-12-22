"""AI tag suggestions for a file that is not a post yet."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from pathlib import Path

from ..core import async_session
from ..library import compute_dhash, image_size

logger = logging.getLogger(__name__)


async def model_tags(temp_path: Path) -> dict:
    """What the models say about a file, with the saved settings and nothing merged in."""
    from ..ai import tag_media_async

    # Off the event loop: inference takes seconds, and several extension popups
    # previewing at once would otherwise freeze the whole server, not just this
    # request.
    result = await tag_media_async(temp_path, None)
    return {
        "enabled": result.enabled,
        "model": result.model,
        "tags": result.tags,
        "characterTags": result.character_tags,
        "rating": result.rating,
        "safety": result.safety,
        "error": result.error,
    }


async def preview_tags(temp_path: Path, tags: list[str], safety: str, settings: dict, owner_id: int) -> dict:
    from ..ai import (
        merge_similar_post_tags,
        merge_with_existing,
        options_for_request,
        promote_safety,
        tag_media_async,
    )

    opts = options_for_request(settings)
    result = await tag_media_async(temp_path, opts)

    if opts.enabled and opts.inheritSimilarTags:
        phash = await asyncio.to_thread(compute_dhash, temp_path)
        if phash:
            async with async_session() as db:
                size = await asyncio.to_thread(image_size, temp_path)
                await merge_similar_post_tags(db, result, phash, None, opts, owner_id=owner_id, size=size)

    merged_tags, categories = merge_with_existing(tags, result, opts)

    return {
        "postId": None,
        "existingTags": tags,
        "suggestedTags": merged_tags,
        "suggestedSafety": promote_safety(safety or "safe", result.safety, opts),
        "categories": categories,
        "displayNames": result.display_names,
        "evidence": result.evidence,
        "model": result.model,
        "error": result.error,
        "durationMs": result.duration_ms,
    }


# Async AI-preview jobs. Inference runs in a background task so each HTTP
# request returns immediately; the client polls for the result. This avoids
# gateway 504s on long-running model runs (video/Whisper/Qwen) when the
# instance is reached through a reverse proxy or tunnel.
# job_id -> {ownerId, status, result, error, created, task}
_preview_jobs: dict[str, dict] = {}
PREVIEW_JOB_TTL_SECONDS = 900


def _prune_preview_jobs() -> None:
    now = time.time()
    stale = [
        jid for jid, job in _preview_jobs.items()
        if now - job.get("created", now) > PREVIEW_JOB_TTL_SECONDS
    ]
    for jid in stale:
        _preview_jobs.pop(jid, None)


async def _run_preview_job(job_id: str, temp_path: Path, tags: list[str], safety: str, settings: dict, owner_id: int) -> None:
    try:
        result = await preview_tags(temp_path, tags, safety, settings, owner_id)
        job = _preview_jobs.get(job_id)
        if job is not None:
            job.update(status="completed", result=result)
    except Exception as exc:  # noqa: BLE001 - surfaced to the client via the job
        logger.warning("auto-tag preview job %s failed: %s", job_id, exc)
        job = _preview_jobs.get(job_id)
        if job is not None:
            job.update(status="failed", error=str(exc))


def start_preview(temp_path: Path, tags: list[str], safety: str, settings: dict, owner_id: int) -> str:
    """Run preview_tags in the background and return the job's id."""
    _prune_preview_jobs()
    job_id = str(uuid.uuid4())
    job = {"ownerId": owner_id, "status": "running", "result": None, "error": None, "created": time.time()}
    _preview_jobs[job_id] = job
    # Hold a reference so the task is not garbage-collected mid-run.
    job["task"] = asyncio.create_task(_run_preview_job(job_id, temp_path, tags, safety, settings, owner_id))
    return job_id


def preview_job(job_id: str, owner_id: int) -> dict | None:
    """The job as the client sees it; None as well when it is someone else's."""
    job = _preview_jobs.get(job_id)
    if not job or job["ownerId"] != owner_id:
        return None
    return {"jobId": job_id, "status": job["status"], "result": job["result"], "error": job["error"]}
