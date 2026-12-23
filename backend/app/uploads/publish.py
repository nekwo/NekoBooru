"""Turning a finished upload job's file into a post."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import threading
import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..accounts import Refusal
from ..core import async_session, settings, unexpected
from ..media import MediaRefused
from ..models import UploadArtifact, UploadJob
from ..library import CreatedPost, DuplicatePost, NewPost, create_post, inspect_in_turn
from .job_stages import completed_stages, new_stages
from .job_state import (
    JobCancelled,
    JobError,
    artifact_path,
    fail,
    get_job,
    require_job,
    require_library,
    require_room,
    set_progress,
    snapshot,
    start,
    update_job,
)


class PublishRequest(BaseModel):
    artifactId: str
    revision: int
    library: Literal["mine", "server"] | None = None  # None: as the job was made with
    tags: list[str] = Field(default_factory=list)
    safety: str = "safe"
    source: str | None = None
    autoTag: bool = False
    autoTagProfile: str | None = None
    tagAfterwards: bool = False
    # As on POST /api/posts: the category/spelling the client already knows, keyed by tag name.
    tagCategories: dict[str, str] = Field(default_factory=dict)
    tagDisplayNames: dict[str, str] = Field(default_factory=dict)


async def start_publishing(job_id: str, request: PublishRequest, owner_id: int) -> dict:
    """Publish in the background; the job's own progress says how it went."""
    job = await require_job(job_id)
    if job.status == "publishing" or (job.status == "completed" and job.result_post_id):
        return job.to_dict()
    if job.status != ("render_ready" if job.kind == "remote_clip" else "content_ready"):
        raise JobError("artifact_not_ready", "Review a completed upload artifact before publishing.")
    library = request.library or job.library
    await require_library(owner_id, library)
    await update_job(
        job_id,
        library=library,
        status="publishing",
        operation="publish",
        ready_for=None,
        overall_progress=0,
        message="Queued for publication",
        stages=new_stages("publish"),
        metrics={},
        error=None,
        cancel_requested=False,
    )
    await start(job_id, lambda _job_id, cancel_event: _publish(job_id, request, cancel_event, owner_id))
    return await snapshot(job_id)


async def save_file(
    job_id: str, source: Path, new: NewPost, cancel_event: threading.Event, *, sha256: str | None = None
) -> CreatedPost:
    """Have a job make a post of this file, which stays where it is; ``sha256``: what it has to be.

    Raises DuplicatePost, and JobError or JobCancelled for everything else.
    """
    await set_progress(job_id, "publish", "validate", 5, "Validating reviewed clip")
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    copied_path = settings.uploads_dir / f"{uuid.uuid4()}{source.suffix.lower()}"
    try:
        await asyncio.to_thread(_link_or_copy, source, copied_path)
        facts = await inspect_in_turn(new.added_by_id, copied_path)
        if sha256 not in (None, facts.sha256):
            raise JobError("artifact_changed", "The reviewed clip changed on disk and will not be published.")
        await set_progress(job_id, "publish", "hash", 15, "Checking for duplicates")
        if cancel_event.is_set():
            raise JobCancelled()
        await set_progress(job_id, "publish", "store", 30, "Storing reviewed media")
        await set_progress(job_id, "publish", "inspect", 40, "Inspecting media")
        await set_progress(job_id, "publish", "thumbnail", 50, "Generating thumbnail")
        await set_progress(job_id, "publish", "phash", 60, "Generating similarity hash")
        if new.auto_tag and new.tag_afterwards:
            await set_progress(job_id, "publish", "ai", 90, "AI tags are added once the post is saved")
        elif new.auto_tag:
            await set_progress(job_id, "publish", "ai", 70, "Analyzing clip with AI")
        else:
            await set_progress(job_id, "publish", "ai", 90, "AI tagging disabled")
        async with async_session() as session:
            if cancel_event.is_set():
                raise JobCancelled()
            try:
                return await create_post(session, replace(new, source_file=copied_path), facts)
            except DuplicatePost:
                raise
            except Refusal as exc:
                raise JobError(exc.detail["code"], str(exc), retryable=True) from exc
            except MediaRefused as exc:
                raise JobError("publish_failed", str(exc), retryable=True) from exc
            except Exception as exc:
                raise JobError("publish_failed", unexpected("Saving the post", exc), retryable=True) from exc
    finally:
        copied_path.unlink(missing_ok=True)


async def _publish(job_id: str, request: PublishRequest, cancel_event: threading.Event, owner_id: int) -> None:
    try:
        job = await get_job(job_id)
        if not job:
            raise JobError("job_not_found", "Upload job not found.")
        if request.revision != job.revision:
            raise JobError("stale_revision", "The reviewed clip changed; review the latest render before publishing.")
        allowed_role = "render" if job.kind == "remote_clip" else "source"
        artifact = next((item for item in job.artifacts if item.id == request.artifactId and item.role == allowed_role), None)
        if not artifact:
            raise JobError("artifact_not_found", "The reviewed render artifact was not found.")
        source_path = artifact_path(artifact)
        if not source_path.exists():
            raise JobError("artifact_missing", "The reviewed render file has expired.", retryable=True)
        if cancel_event.is_set():
            raise JobCancelled()
        await update_job(job_id, status="publishing", operation="publish", ready_for=None, overall_progress=0, stages=new_stages("publish"), metrics={}, error=None)
        created = await save_file(
            job_id,
            source_path,
            NewPost(
                added_by_id=owner_id,
                library=job.library,
                source_file=source_path,
                original_name=_name_as_sent(job),
                safety=request.safety,
                source=request.source or job.source_url,
                tags=request.tags,
                tag_categories=request.tagCategories,
                tag_display_names=request.tagDisplayNames,
                auto_tag=request.autoTag,
                auto_tag_profile=request.autoTagProfile,
                tag_afterwards=request.tagAfterwards,
            ),
            cancel_event,
            sha256=artifact.sha256,
        )
        post_id = created.post.id
        if job.kind == "remote_clip":
            await _save_source_description(post_id, json.loads(job.source_metadata_json or "{}"))
        await set_progress(job_id, "publish", "commit", 98, "Committing post")
        remaining = await _mark_published_artifact(job_id, artifact.id, post_id)
        terminal = job.kind == "remote_clip" or remaining == 0
        await update_job(
            job_id,
            status="completed" if terminal else "content_ready",
            ready_for=None if terminal else "publish",
            result_post_id=post_id,
            overall_progress=100,
            message=f"Post #{post_id} created" if terminal else f"Post #{post_id} created — {remaining} attachment(s) remain",
            stages=completed_stages("publish"),
            metrics={"tagging": created.tagging} if created.tagging else {},
        )
    except DuplicatePost as exc:
        if exc.post is None:
            await fail(job_id, JobError("publish_failed", str(exc), retryable=True))
            return
        post_id = exc.post.id
        remaining = await _mark_published_artifact(job_id, request.artifactId, post_id)
        current = await get_job(job_id)
        terminal = current is None or current.kind == "remote_clip" or remaining == 0
        await update_job(job_id, status="completed" if terminal else "content_ready", ready_for=None if terminal else "publish", result_post_id=post_id, overall_progress=100, message=f"Media already exists as post #{post_id}", error=None)
    except Exception as exc:
        await fail(job_id, exc)


def _link_or_copy(source: Path, target: Path) -> None:
    """The library uses the file up, and the job keeps its own. Under a second name it takes no more room, and no time."""
    try:
        os.link(source, target)
    except OSError:  # on another disk, or one that cannot do this
        require_room(source.stat().st_size)
        shutil.copy2(source, target)


def _name_as_sent(job: UploadJob) -> str | None:
    """Only a file from the user's own machine has a name they gave it."""
    return json.loads(job.source_metadata_json or "{}").get("filename") if job.kind == "local" else None


PROVIDER_LABELS = {"youtube": "YouTube", "rumble": "Rumble", "odysee": "Odysee", "reddit": "Reddit"}


def source_description(source: dict) -> str:
    # The clip's semantic description: the video title, then its id on the next line.
    return "\n".join(part for part in (str(source.get("title") or "").strip(), str(source.get("videoId") or "").strip()) if part)


async def _save_source_description(post_id: int, source: dict) -> None:
    description = source_description(source)
    if not description:
        return
    from ..ai import set_manual_description

    async with async_session() as session:
        await set_manual_description(session, post_id, description, profile="source", model_name=PROVIDER_LABELS.get(str(source.get("provider")), "Source"))
        await session.commit()


async def _mark_published_artifact(job_id: str, artifact_id: str, post_id: int) -> int:
    async with async_session() as session:
        stored = await session.get(UploadArtifact, artifact_id)
        if stored:
            metadata = json.loads(stored.metadata_json or "{}")
            metadata["resultPostId"] = post_id
            stored.metadata_json = json.dumps(metadata, separators=(",", ":"))
            stored.claimed_at = datetime.utcnow()
        await session.commit()
        remaining = await session.scalar(
            select(func.count()).select_from(UploadArtifact).where(
                UploadArtifact.job_id == job_id,
                UploadArtifact.role == "source",
                UploadArtifact.claimed_at.is_(None),
            )
        )
        return int(remaining or 0)
