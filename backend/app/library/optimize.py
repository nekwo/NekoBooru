"""Smaller copies of stored posts: replacing the file, saving a new post, or a preview first."""
from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..core import async_session, settings
from ..media import optimize_media_to_temp
from ..models import Post
from .optimize_previews import claim_preview, store_preview
from .posts import DuplicatePost, FileInAnotherLibrary, NewPost, create_post, refuse_known_file
from .stored_files import inspect_file, store_file

_jobs_lock = threading.Lock()
_jobs: dict[str, dict] = {}


class OptimizeRequest(BaseModel):
    postIds: list[int]
    imageMaxDimension: Optional[int] = None
    imageQuality: int = 85
    videoMaxDimension: Optional[int] = None
    videoBitrateKbps: Optional[int] = None
    socialCompatible: bool = False
    preview: bool = False
    previewIds: dict[int, str] = Field(default_factory=dict)
    applyMode: Literal["replace", "create"] = "replace"


def start_job(request: OptimizeRequest, owner_id: int) -> dict:
    job_id = uuid.uuid4().hex
    job = {
        "id": job_id,
        "ownerId": owner_id,
        "status": "queued",
        "progress": 0,
        "message": "Queued media optimization",
        "preview": request.preview,
        "processed": 0,
        "optimized": 0,
        "skipped": 0,
        "failed": 0,
        "results": [],
    }
    with _jobs_lock:
        _jobs[job_id] = job
    thread = threading.Thread(target=_run_job_thread, args=(job_id, request, owner_id), daemon=True)
    thread.start()
    return job


def get_job(job_id: str, owner_id: int) -> dict | None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        return dict(job) if job and job.get("ownerId") == owner_id else None


def _set_job(job_id: str, **updates):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            return
        job.update(updates)


def _run_job_thread(job_id: str, request: OptimizeRequest, owner_id: int):
    async def runner():
        _set_job(job_id, status="running", progress=2, message="Starting media optimization")

        def progress(percent: int, message: str):
            _set_job(job_id, progress=max(0, min(99, int(percent))), message=message)

        try:
            async with async_session() as session:
                result = await optimize_posts(request, session, owner_id=owner_id, progress=progress)
                await session.commit()
            _set_job(
                job_id,
                **result,
                status="completed",
                progress=100,
                message=(
                    f"Preview ready: {result['optimized']} would change, {result['skipped']} skipped, {result['failed']} failed"
                    if request.preview else (
                        f"Created {result['optimized']} post copy/copies, skipped {result['skipped']}, failed {result['failed']}"
                        if request.applyMode == "create" else
                        f"Optimized {result['optimized']} post(s), skipped {result['skipped']}, failed {result['failed']}"
                    )
                ),
            )
        except Exception as exc:
            _set_job(job_id, status="failed", progress=100, message=str(exc), error=str(exc))

    asyncio.run(runner())


async def optimize_posts(
    request: OptimizeRequest,
    db: AsyncSession,
    owner_id: int,
    progress: Callable[[int, str], None] | None = None,
) -> dict:
    """Resize or re-encode the media of the selected posts, one post at a time."""
    post_ids = list((
        await db.execute(
            select(Post.id)
            .where(Post.id.in_(request.postIds), Post.deleted_at.is_(None), Post.owner_id == owner_id)
            .order_by(Post.id)
        )
    ).scalars())
    results = []
    for index, post_id in enumerate(post_ids):
        base = int((index / len(post_ids)) * 92) + 4
        span = max(1, int(92 / len(post_ids)))
        if progress:
            progress(base, f"Preparing post #{post_id} ({index + 1} / {len(post_ids)})")

        def report(percent, message, base=base, span=span, post_id=post_id):
            if progress:
                progress(base + int(max(0, min(100, percent)) / 100 * span), f"Post #{post_id}: {message}")

        try:
            # Loaded one by one: a post that fails rolls the session back, which expires the others.
            post = (
                await db.execute(select(Post).options(selectinload(Post.tags)).where(Post.id == post_id))
            ).scalars().first()
            results.append(await _optimize_post(request, db, post, report))
        except DuplicatePost as exc:
            results.append(_failed(post_id, f"optimized media duplicates post #{exc.post.id}" if exc.post else str(exc)))
        except FileInAnotherLibrary:
            results.append(_failed(post_id, "optimized media already exists in another user's library"))
        except Exception as exc:
            results.append(_failed(post_id, str(exc)))

    skipped = sum(result["status"] == "skipped" for result in results)
    failed = sum(result["status"] == "failed" for result in results)
    return {
        "processed": len(results),
        "optimized": len(results) - skipped - failed,
        "skipped": skipped,
        "failed": failed,
        "preview": request.preview,
        "socialCompatible": request.socialCompatible,
        "applyMode": request.applyMode,
        "results": results,
    }


def _failed(post_id: int, message: str) -> dict:
    return {"postId": post_id, "status": "failed", "message": message}


def _skipped(post: Post, message: str, **extra) -> dict:
    return {
        "postId": post.id,
        "status": "skipped",
        "message": message,
        "extension": post.extension,
        "oldSize": post.file_size,
        "newSize": post.file_size,
        "oldWidth": post.width,
        "oldHeight": post.height,
        "width": post.width,
        "height": post.height,
        "duration": post.duration,
        **extra,
    }


async def _optimize_post(
    request: OptimizeRequest, db: AsyncSession, post: Post, report: Callable[[float, str], None]
) -> dict:
    source = settings.posts_dir / post.content_path
    if not source.exists():
        return _failed(post.id, "stored file is missing")

    social = request.socialCompatible and post.extension.lower() in {".mp4", ".webm"}
    if request.socialCompatible and not social:
        return _skipped(post, "Social / X compatibility applies to videos only", compatibility="social")

    reviewed_id = request.previewIds.get(post.id) if not request.preview else None
    if request.previewIds and not request.preview and not reviewed_id:
        return _failed(post.id, "reviewed preview is required; refusing to re-encode during Set")
    if reviewed_id:
        reviewed = claim_preview(reviewed_id, post, required_compatibility="social" if social else None)
        output = {
            "changed": True,
            "path": reviewed["path"],
            "expectedSha256": reviewed["outputSha256"],
            "compatibility": reviewed.get("compatibility"),
        }
        report(50, "applying reviewed preview")
    else:
        output = await asyncio.to_thread(
            optimize_media_to_temp,
            source,
            post.extension,
            image_max_dimension=request.imageMaxDimension,
            image_quality=max(1, min(100, int(request.imageQuality or 85))),
            video_max_dimension=request.videoMaxDimension,
            video_bitrate_kbps=request.videoBitrateKbps,
            social_compatible=social,
            progress=report,
        )
    if not output.get("changed"):
        return _skipped(
            post, output.get("reason") or "no media changes needed", compatibility="social" if social else None
        )
    try:
        return await _use_output(request, db, post, output)
    finally:
        Path(output["path"]).unlink(missing_ok=True)


async def _use_output(request: OptimizeRequest, db: AsyncSession, post: Post, output: dict) -> dict:
    """Check the optimized file, then offer it as a preview, save it as a new post or replace the post's file."""
    path = Path(output["path"])
    compatibility = output.get("compatibility")
    new_size = path.stat().st_size
    if new_size <= 0:
        return _failed(post.id, "reviewed output is empty")
    if new_size >= post.file_size and compatibility != "social":
        return _skipped(post, "reviewed output is no longer smaller than the original")
    facts = await asyncio.to_thread(inspect_file, path)
    if not facts.width or not facts.height:
        return _failed(post.id, "reviewed output failed media inspection")
    if facts.extension in {".mp4", ".webm"} and not facts.duration:
        return _failed(post.id, "reviewed video has no valid duration")
    if output.get("expectedSha256") and facts.sha256 != output["expectedSha256"]:
        return _failed(post.id, "reviewed preview bytes changed after inspection")
    if facts.sha256 == post.sha256:
        return _skipped(post, "optimized bytes matched original", compatibility=compatibility)
    await refuse_known_file(db, facts.sha256, [post.owner_id])

    if request.preview:
        preview_id, preview_url = store_preview(
            path,
            facts.extension,
            owner_id=post.owner_id,
            post_id=post.id,
            source_sha256=post.sha256,
            source_extension=post.extension,
            output_sha256=facts.sha256,
            compatibility=compatibility,
        )
        return {
            "postId": post.id,
            "status": "preview",
            "previewId": preview_id,
            "previewUrl": preview_url,
            "extension": facts.extension,
            "oldSize": post.file_size,
            "newSize": facts.file_size,
            "oldWidth": post.width,
            "oldHeight": post.height,
            "width": facts.width,
            "height": facts.height,
            "duration": facts.duration,
            "newSha256": facts.sha256,
            "compatibility": compatibility,
            "sourceCodec": output.get("sourceCodec"),
            "sourceBitrateKbps": output.get("sourceBitrateKbps"),
            "qualityCrf": output.get("qualityCrf"),
        }

    result = {
        "postId": post.id,
        "status": "optimized",
        "oldSize": post.file_size,
        "newSize": facts.file_size,
        "width": facts.width,
        "height": facts.height,
        "extension": facts.extension,
        "compatibility": compatibility,
    }
    if request.applyMode == "create":
        variant = "social" if compatibility == "social" else "optimized"
        tags = [tag.name for tag in post.tags]
        created = await create_post(
            db,
            NewPost(
                owner_id=post.owner_id,
                source_file=path,
                filename=f"{Path(post.filename).stem}_{variant}{facts.extension}",
                safety=post.safety,
                source=post.source,
                tags=tags,
            ),
            [post.owner_id],
            facts,
        )
        return {
            **result,
            "status": "created",
            "sourcePostId": post.id,
            "newPostId": created.post.id,
            "copiedTags": len(tags),
        }

    old_file = settings.posts_dir / post.content_path
    old_thumb = settings.thumbs_dir / post.thumb_path
    old_gif = settings.cache_dir / post.sha256[:2] / f"{post.sha256}.gif"
    _, post.phash = await asyncio.to_thread(store_file, path, facts)
    post.sha256 = facts.sha256
    post.md5 = facts.md5
    post.file_size = facts.file_size
    post.width = facts.width
    post.height = facts.height
    post.duration = facts.duration
    if facts.extension != post.extension.lower():
        post.filename = f"{Path(post.filename).stem}{facts.extension}"
        post.extension = facts.extension
    post.updated_at = datetime.utcnow()
    for old in (old_file, old_thumb, old_gif):
        old.unlink(missing_ok=True)
    return result
