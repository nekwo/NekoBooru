"""The room that files take before they are posts, which counts towards the storage limit of their account.

That is what has an upload token, what the upload jobs hold, and what arrives in pieces at the
size it was declared with. It is asked for when a file comes in and again when it is there, for
its size is not always known before. A post asks accounts.require_storage() for itself.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable, Sequence
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Refusal, require_storage, who_added
from ..core import async_session, settings
from ..media import accept_upload, checked_in_turn, discard_upload, uploads_of
from ..models import PieceUpload, Post, UploadArtifact, UploadJob, User


async def require_room_to_wait(db: AsyncSession, owner_id: int, needed: int = 0) -> None:
    """Raise StorageLimitReached unless so many bytes more fit beside the account's posts and all that waits."""
    limit = await db.scalar(select(User.storage_limit).where(User.id == owner_id))
    await require_storage(db, owner_id, needed + (0 if limit is None else await _bytes_waiting(db, owner_id)))


async def require_room_for(owner_id: int, needed: int = 0) -> None:
    """The same before a file is taken in or fetched; at least some room has to be left."""
    async with async_session() as db:
        await require_room_to_wait(db, owner_id, max(needed, 1))


async def accept(owner_id: int, token: str, path: Path, name: str | None = None) -> Path:
    """accept_upload() when it is this account's turn, for a file that there is still room for now that it is here."""
    stored = await checked_in_turn(owner_id, path, accept_upload, token, path, owner_id, name)
    try:
        async with async_session() as db:
            await require_room_to_wait(db, owner_id)
    except Refusal:
        await asyncio.to_thread(discard_upload, token)
        raise
    return stored


async def _bytes_waiting(db: AsyncSession, owner_id: int) -> int:
    job_ids = (await db.scalars(select(UploadJob.id).where(UploadJob.owner_id == owner_id))).all()
    of_jobs = await files_of_jobs(db, owner_id, job_ids)
    pieces = dict((await db.execute(
        select(PieceUpload.id, PieceUpload.size).where(PieceUpload.owner_id == owner_id)
    )).tuples().all())

    def count() -> int:
        uploads = uploads_of(owner_id)
        # One that has just become complete is still among the pieces too.
        arriving = sum(size for token, size in pieces.items() if token not in uploads)
        return arriving + room_of([*uploads.values(), *(path for paths in of_jobs.values() for path in paths)])

    return await asyncio.to_thread(count)


def room_of(paths: Iterable[Path]) -> int:
    """By what they are on the disk: a file under two names takes its room once."""
    sizes = {}
    for path in paths:
        try:
            info = path.stat()
        except OSError:  # gone meanwhile
            continue
        sizes[info.st_dev, info.st_ino] = info.st_size
    return sum(sizes.values())


async def files_of_jobs(db: AsyncSession, owner_id: int, job_ids: Sequence[str]) -> dict[str, list[Path]]:
    """What each of these jobs of the account holds, but for what counts as a post already."""
    posted = await _files_that_are_posts(db, owner_id)
    root = settings.cache_dir / "upload-jobs"
    return await asyncio.to_thread(
        lambda: {job_id: [path for path in (root / job_id).glob("*") if path not in posted] for job_id in job_ids}
    )


async def _files_that_are_posts(db: AsyncSession, owner_id: int) -> set[Path]:
    """What jobs still hold of files that count as a post already: one for each post, and none for a duplicate."""
    published = (await db.execute(
        select(UploadArtifact.relative_path, UploadArtifact.metadata_json)
        .join(UploadJob, UploadJob.id == UploadArtifact.job_id)
        .where(UploadJob.owner_id == owner_id, UploadArtifact.claimed_at.is_not(None))
        .order_by(UploadArtifact.claimed_at)
    )).tuples()
    first: dict[int, Path] = {}
    for relative_path, metadata in published:
        first.setdefault(json.loads(metadata or "{}").get("resultPostId"), settings.cache_dir / relative_path)
    own = set(await db.scalars(select(Post.id).where(who_added() == owner_id, Post.id.in_(first))))
    return {path for post_id, path in first.items() if post_id in own}
