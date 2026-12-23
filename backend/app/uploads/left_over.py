"""What an account uploaded and made no post of: how much that is, and deleting it when it asks.

It goes by itself too, a job's files after a day and the others after a week. What is under way is not
part of it: a job that runs, an upload that is being saved, a file of which pieces still arrive.
"""
from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from ..accounts import Refusal
from ..core import async_session
from ..library import upload_for_post
from ..media import discard_upload, upload_is_taken, uploads_of
from ..models import UploadJob
from .job_state import ACTIVE_STATES, JobError, delete_job
from .pieces import give_up, idle_pieces_of
from .waiting import files_of_jobs, room_of

# Longer than a client waits before it goes on with an upload that broke off.
_IDLE_SECONDS = 10 * 60


@dataclass
class _LeftOver:
    uploads: dict[str, Path]  # by token
    pieces: dict[str, int]  # the size each was declared with
    jobs: dict[str, list[Path]]

    async def bytes(self) -> int:
        paths = [*self.uploads.values(), *(path for paths in self.jobs.values() for path in paths)]
        return await asyncio.to_thread(room_of, paths) + sum(self.pieces.values())


async def _find(owner_id: int) -> _LeftOver:
    uploads = {
        token: path for token, path in (await asyncio.to_thread(uploads_of, owner_id)).items()
        if not upload_is_taken(token)
    }
    async with async_session() as db:
        ended = await db.scalars(
            select(UploadJob.id).where(UploadJob.owner_id == owner_id, UploadJob.status.not_in(ACTIVE_STATES))
        )
        jobs = await files_of_jobs(db, owner_id, ended.all())
    pieces = await idle_pieces_of(owner_id, since=time.time() - _IDLE_SECONDS)
    return _LeftOver(
        uploads,
        {upload_id: size for upload_id, size in pieces.items() if upload_id not in uploads},
        {job_id: paths for job_id, paths in jobs.items() if paths},
    )


async def left_over(owner_id: int) -> dict:
    found = await _find(owner_id)
    return {"count": len(found.uploads) + len(found.pieces) + len(found.jobs), "bytes": await found.bytes()}


async def delete_left_over(owner_id: int) -> dict:
    """Returns how much is left of it, which is what was taken up meanwhile or is being looked at."""
    found = await _find(owner_id)
    for token in found.uploads:
        with suppress(Refusal, OSError), upload_for_post(token, owner_id) as path:
            if path is not None:
                await asyncio.to_thread(discard_upload, token)
    for upload_id in found.pieces:
        with suppress(Refusal, OSError):
            await give_up(upload_id, owner_id)
    for job_id in found.jobs:
        with suppress(JobError):
            await delete_job(job_id)
    return await left_over(owner_id)
