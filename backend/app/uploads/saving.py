"""Saving a large upload as a post in the background, for whoever asked for it with POST /api/posts.

Checking, storing and sending a few gigabytes on takes longer than a CDN waits for an answer. The upload
itself stays until there is a post, so whatever goes wrong, the same token can be used again.
"""
from __future__ import annotations

import asyncio
import threading
from contextlib import ExitStack, suppress
from functools import partial

from ..accounts import Refusal
from ..library import DuplicatePost, NewPost
from ..media import discard_upload
from .job_stages import completed_stages, new_stages
from .job_state import JobError, create_job, dumps, fail, snapshot, start, update_job
from .publish import save_file

# Sending so much on to an object storage takes a home connection half a minute.
_LARGE_BYTES = 64 * 1024 * 1024


async def save_large_upload(token: str, new: NewPost, held: ExitStack) -> dict | None:
    """Start the job that saves it and return that; None for a file that is saved quickly enough. Raises Refusal.

    ``held`` keeps the upload from everybody else, until the job lets go of it.
    """
    if new.source_file.stat().st_size < _LARGE_BYTES:
        return None
    try:
        job_id, _ = await create_job(
            new.added_by_id,
            None,
            library=new.library,
            kind="save",
            operation="publish",
            message="Queued for publication",
            stages_json=dumps(new_stages("publish")),
        )
        await update_job(job_id, status="publishing")
        await start(job_id, partial(_save, token, new, held.pop_all()))
    except JobError as exc:
        raise Refusal(exc.http_status, exc.code, exc.message) from exc
    return await snapshot(job_id)


async def _discard(token: str) -> None:
    with suppress(OSError):  # being looked at, on Windows; it goes after a week
        await asyncio.to_thread(discard_upload, token)


async def _save(token: str, new: NewPost, held: ExitStack, job_id: str, cancel: threading.Event) -> None:
    try:
        with held:
            try:
                created = await save_file(job_id, new.source_file, new, cancel)
            except DuplicatePost:
                await _discard(token)
                raise
            await _discard(token)
        await update_job(
            job_id,
            status="completed",
            result_post_id=created.post.id,
            overall_progress=100,
            message=f"Post #{created.post.id} created",
            stages=completed_stages("publish"),
            metrics={key: value for key, value in (
                ("tagging", created.tagging), ("autoTagWarning", created.auto_tag_warning),
            ) if value},
        )
    except DuplicatePost as exc:
        post = exc.post
        await fail(job_id, JobError("duplicate_post", str(exc), about={
            "postId": post.id if post else None, "deleted": post is not None and post.deleted_at is not None,
        }))
    except Exception as exc:
        await fail(job_id, exc)
