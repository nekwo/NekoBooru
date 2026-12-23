"""Smaller copies of stored posts: replacing the file, saving a new post, or a preview first."""
from __future__ import annotations

import asyncio
import threading
import uuid
from pathlib import Path
from typing import Callable, Literal, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..accounts import Refusal, rights_now, rights_of
from ..core import ServerBusy, async_session, unexpected
from ..media import VIDEO_EXTENSIONS, MediaRefused, StoredFile, optimize_media_to_temp, original, transcode_slots
from ..models import Post, User
from .lookup import among
from .optimize_previews import claim_preview, store_preview
from .posts import DuplicatePost, NewPost, create_post, destination_in, refuse_known_file, replace_post_file
from .stored_files import inspect_in_turn

_jobs_lock = threading.Lock()
_jobs: dict[str, dict] = {}
_KEEP_ENDED_SECONDS = 60 * 60
# Those that have not ended.
_tasks: dict[str, asyncio.Task] = {}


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


def start_job(request: OptimizeRequest, user: User) -> dict:
    job_id = uuid.uuid4().hex
    job = {
        "id": job_id,
        "ownerId": user.id,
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
    task = _tasks[job_id] = asyncio.create_task(_run_job(job_id, request, user))
    task.add_done_callback(lambda _task: _ended(job_id))
    return job


def _ended(job_id: str) -> None:
    task = _tasks.pop(job_id)
    task.get_loop().call_later(_KEEP_ENDED_SECONDS, _jobs.pop, job_id, None)


async def stop_optimizing(owner_id: int | None = None) -> None:
    """End the jobs of an account that is leaving, or all of them because the server is stopping."""
    going = {job_id: task for job_id, task in _tasks.items() if owner_id in (None, _jobs[job_id]["ownerId"])}
    for job_id, task in going.items():
        _set_job(job_id, status="failed", message="Stopped", error="Stopped")
        task.cancel()
    await asyncio.gather(*going.values(), return_exceptions=True)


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


async def _run_job(job_id: str, request: OptimizeRequest, user: User) -> None:
    _set_job(job_id, status="running", progress=2, message="Starting media optimization")

    def progress(percent: int, message: str):
        if _jobs[job_id]["status"] == "failed":  # by stop_optimizing
            raise _Stopped  # ends the FFmpeg that reports
        _set_job(job_id, progress=max(0, min(99, int(percent))), message=message)

    try:
        async with async_session() as session:
            result = await optimize_posts(request, session, user, progress=progress)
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
    except _Stopped:
        pass  # stop_optimizing said so already
    except Exception as exc:
        message = unexpected("Optimizing the media", exc)
        _set_job(job_id, status="failed", progress=100, message=message, error=message)


class _Stopped(Exception):
    """The job was ended while it worked on a post."""


async def optimize_posts(
    request: OptimizeRequest,
    db: AsyncSession,
    user: User,
    progress: Callable[[int, str], None] | None = None,
) -> dict:
    """Resize or re-encode the media of the selected posts this user may change, one post at a time.

    Each post takes a turn of its own, so that a long list does not keep others waiting.
    Without ``progress`` somebody waits for the answer: when no slot comes free in time,
    the posts that are left fail.
    """
    rights = await rights_of(db, user)
    post_ids = list((
        await db.execute(
            select(Post.id)
            .where(Post.id.in_(among(request.postIds)), Post.deleted_at.is_(None), rights.posts)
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

        if progress:
            turn = transcode_slots.turn(user.id, on_wait=lambda: report(0, "waiting for its turn"))
        else:
            turn = transcode_slots.turn_for_request(user.id)
        try:
            await db.commit()  # frees the connection while this waits
            async with turn:
                # Loaded one by one: a post that fails rolls the session back, which expires the others.
                may_change = (await rights_now(db, user.id)).posts
                post = (
                    await db.execute(select(Post).options(selectinload(Post.tags)).where(Post.id == post_id, may_change))
                ).scalars().first()
                if post is None:
                    raise LookupError("the post was removed, or this account may not change it any more")
                results.append(await _optimize_post(request, db, user.id, post, report))
        except ServerBusy as exc:
            results.extend(_failed(left, str(exc)) for left in post_ids[index:])
            break
        except DuplicatePost as exc:
            results.append(_failed(post_id, f"optimized media duplicates post #{exc.post.id}" if exc.post else str(exc)))
        except _Stopped:
            raise
        except (LookupError, ValueError, Refusal, MediaRefused) as exc:  # what this and its callees say themselves
            results.append(_failed(post_id, str(exc)))
        except Exception as exc:
            results.append(_failed(post_id, unexpected(f"Optimizing post #{post_id}", exc)))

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
    request: OptimizeRequest, db: AsyncSession, user_id: int, post: Post, report: Callable[[float, str], None]
) -> dict:
    stored = original(post.sha256, post.extension)
    if not await asyncio.to_thread(stored.exists):
        return _failed(post.id, "stored file is missing")

    social = request.socialCompatible and post.extension.lower() in VIDEO_EXTENSIONS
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
            _smaller_copy,
            stored,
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
        return await _use_output(request, db, user_id, post, output)
    finally:
        Path(output["path"]).unlink(missing_ok=True)


def _smaller_copy(stored: StoredFile, extension: str, **options) -> dict:
    with stored.local() as source:
        return optimize_media_to_temp(source, extension, **options)


async def _use_output(
    request: OptimizeRequest, db: AsyncSession, user_id: int, post: Post, output: dict
) -> dict:
    """Check the optimized file, then offer it as a preview, save it as a new post or replace the post's file."""
    path = Path(output["path"])
    compatibility = output.get("compatibility")
    new_size = path.stat().st_size
    if new_size <= 0:
        return _failed(post.id, "reviewed output is empty")
    if new_size >= post.file_size and compatibility != "social":
        return _skipped(post, "reviewed output is no longer smaller than the original")
    facts = await inspect_in_turn(user_id, path)
    if not facts.width or not facts.height:
        return _failed(post.id, "reviewed output failed media inspection")
    if facts.extension in VIDEO_EXTENSIONS and not facts.duration:
        return _failed(post.id, "reviewed video has no valid duration")
    if output.get("expectedSha256") and facts.sha256 != output["expectedSha256"]:
        return _failed(post.id, "reviewed preview bytes changed after inspection")
    if facts.sha256 == post.sha256:
        return _skipped(post, "optimized bytes matched original", compatibility=compatibility)
    rights = await rights_now(db, user_id)  # making the copy took its time
    if not rights.may_change(post):
        return _failed(post.id, "this account may not change the post any more")
    await refuse_known_file(db, facts, await destination_in(db, post.owner_id, rights))

    if request.preview:
        preview_id, preview_url = store_preview(
            path,
            facts.extension,
            user_id=rights.user_id,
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
                added_by_id=rights.user_id,
                owner_id=post.owner_id,
                source_file=path,
                is_a_copy=True,
                filename=f"{Path(post.filename).stem}_{variant}{facts.extension}",
                original_name=post.original_name,
                safety=post.safety,
                source=post.source,
                tags=tags,
            ),
            facts,
        )
        return {
            **result,
            "status": "created",
            "sourcePostId": post.id,
            "newPostId": created.post.id,
            "copiedTags": len(tags),
        }

    await replace_post_file(db, post, path, facts, rights)
    return result
