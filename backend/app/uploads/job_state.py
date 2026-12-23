"""Upload jobs themselves: their rows, progress, listeners, running tasks, files and clean-up."""
from __future__ import annotations

import asyncio
import json
import mimetypes
import shutil
import threading
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..accounts import Refusal, may_still
from ..core import DiskFull, FairSlots, async_session, calculate_sha256, require_disk_room, settings, unexpected, watched
from ..library import destination_of
from ..models import UploadArtifact, UploadJob
from ..media import MediaRefused, remove_abandoned_uploads, stop_media_tools
from .job_stages import new_stages, stage_progress
from .pieces import remove_old_pieces
from .remote_files import tick_for
from .unfinished import TERMINAL_STATES, TooManyUploads, refuse_too_many
from .waiting import require_room_to_wait


JOB_TTL = timedelta(hours=24)
CLEAN_UP_EVERY_SECONDS = 60 * 60
ACTIVE_STATES = {"probing", "sampling", "rendering", "publishing", "uploading", "downloading"}
_tasks: dict[str, asyncio.Task] = {}
_cancel_events: dict[str, threading.Event] = {}
# Those of them that wait for a slot, where they would not see the event.
_waiting: set[str] = set()
_subscribers: dict[str, set[asyncio.Queue]] = {}
_task_lock = asyncio.Lock()
# Downloads, of jobs and of imports that answer at once. No account can take them all.
network_slots = FairSlots(4, each=2)


_HTTP_STATUS = {
    "must_share": 403,
    "server_library_closed": 403,
    "file_blocked": 403,
    "deleted_by_admin": 403,
    "storage_limit_reached": 403,
    "job_not_found": 404,
    "artifact_not_found": 404,
    "upload_not_found": 404,
    "job_busy": 409,
    "upload_used": 409,
    "stale_revision": 409,
    "preview_required": 409,
    "artifact_not_ready": 409,
    "too_many_jobs": 429,
    "disk_full": 507,
}


class JobError(Exception):
    """``about``: more for the client to go by, such as the id of a post."""

    def __init__(
        self, code: str, message: str, *, retryable: bool = False, remediation: str | None = None,
        about: dict | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.remediation = remediation
        self.about = about or {}

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "remediation": self.remediation,
            **self.about,
        }

    @property
    def http_status(self) -> int:
        return _HTTP_STATUS.get(self.code, 400)


class JobCancelled(Exception):
    pass


def dumps(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def job_dir(job_id: str) -> Path:
    path = settings.cache_dir / "upload-jobs" / job_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def artifact_path(artifact: UploadArtifact) -> Path:
    root = settings.cache_dir.resolve()
    candidate = (root / artifact.relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise JobError("invalid_artifact", "Artifact path is invalid.") from exc
    return candidate


async def get_job(job_id: str) -> UploadJob | None:
    async with async_session() as session:
        result = await session.execute(
            select(UploadJob).options(selectinload(UploadJob.artifacts)).where(UploadJob.id == job_id)
        )
        return result.scalars().first()


async def require_job(job_id: str) -> UploadJob:
    job = await get_job(job_id)
    if not job:
        raise JobError("job_not_found", "Upload job not found.")
    return job


def require_room(needed: int = 0) -> None:
    """Fail the job when the disk has no room for so many more bytes."""
    try:
        require_disk_room(needed)
    except DiskFull as exc:
        raise JobError("disk_full", str(exc), retryable=True) from exc


async def require_tick(job: UploadJob) -> None:
    """Fail a job that had to wait when its account may no longer have the server fetch its link."""
    if not await may_still(job.owner_id, tick_for(job.source_url)):
        raise JobError("not_allowed", "An admin no longer allows this account to have the server fetch this link.")


async def require_library(owner_id: int, library: str | None) -> None:
    """Fail the job when its account may not add posts to this library: "mine", "server", or None for not said."""
    async with async_session() as session:
        try:
            await destination_of(session, owner_id, library)
        except Refusal as exc:
            raise JobError(exc.detail["code"], str(exc)) from exc


async def create_job(
    owner_id: int, idempotency_key: str | None, *, library: str | None = None, **fields
) -> tuple[str, bool]:
    """The new job's id and True, or the id of the one this key already made and False."""
    await require_library(owner_id, library)
    # Per account: the same key from someone else is a different job.
    key = f"{owner_id}:{idempotency_key}" if idempotency_key else None
    async with async_session() as session:
        if key:
            existing = await session.scalar(select(UploadJob.id).where(UploadJob.idempotency_key == key))
            if existing:
                return existing, False
        require_room()
        job = UploadJob(
            owner_id=owner_id,
            idempotency_key=key,
            library=library,
            status="created",
            expires_at=datetime.utcnow() + JOB_TTL,
            **fields,
        )
        session.add(job)
        await session.flush()  # from here on this is the only writer, so the count is right
        await _refuse_too_many(session, owner_id)
        await session.commit()
        return job.id, True


async def _refuse_too_many(session: AsyncSession, owner_id: int, about_to_add: int = 0) -> None:
    """Fail the job when its account has more unfinished uploads than it may."""
    try:
        await refuse_too_many(session, owner_id, about_to_add)
    except TooManyUploads as exc:
        raise JobError("too_many_jobs", str(exc)) from exc


async def refuse_another_job(owner_id: int) -> None:
    """Raise when this account may have no more unfinished jobs, or the disk is full, before an ended one starts again."""
    require_room()
    async with async_session() as session:
        await _refuse_too_many(session, owner_id, about_to_add=1)


async def snapshot(job_id: str) -> dict | None:
    job = await get_job(job_id)
    return job.to_dict() if job else None


async def _broadcast(job_id: str) -> None:
    payload = await snapshot(job_id)
    if payload is None:
        return
    for queue in list(_subscribers.get(job_id, set())):
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
                queue.put_nowait(payload)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass


async def subscribe(job_id: str):
    queue: asyncio.Queue = asyncio.Queue(maxsize=2)
    _subscribers.setdefault(job_id, set()).add(queue)
    try:
        current = await snapshot(job_id)
        if current is not None:
            yield current
            if current.get("status") in TERMINAL_STATES:
                return
        while True:
            try:
                payload = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield None
                continue
            yield payload
            if (payload or {}).get("status") in TERMINAL_STATES:
                return
    finally:
        listeners = _subscribers.get(job_id)
        if listeners is not None:
            listeners.discard(queue)
            if not listeners:
                _subscribers.pop(job_id, None)


async def update_job(job_id: str, **updates) -> None:
    async with async_session() as session:
        job = await session.get(UploadJob, job_id)
        if not job:
            return
        for key, value in updates.items():
            if key in {"source_metadata", "stages", "metrics", "error"}:
                setattr(job, f"{key}_json", dumps(value) if value is not None else None)
            else:
                setattr(job, key, value)
        job.updated_at = datetime.utcnow()
        await session.commit()
    await _broadcast(job_id)


async def set_progress(
    job_id: str,
    operation: str,
    stage_id: str,
    overall: float,
    detail: str,
    *,
    metrics: dict | None = None,
) -> None:
    job = await get_job(job_id)
    if not job:
        return
    stages = json.loads(job.stages_json or "[]")
    if job.operation != operation or not stages:
        stages = new_stages(operation)
    current_index = next((i for i, stage in enumerate(stages) if stage["id"] == stage_id), 0)
    timestamp = datetime.utcnow().isoformat()
    for index, stage in enumerate(stages):
        if index < current_index:
            stage.update(state="completed", progress=100)
            stage["startedAt"] = stage.get("startedAt") or timestamp
            stage["completedAt"] = stage.get("completedAt") or timestamp
        elif index == current_index:
            stage.update(state="running", progress=max(stage.get("progress", 0), stage_progress(operation, stage_id, overall)))
            stage["detail"] = detail
            stage["startedAt"] = stage.get("startedAt") or timestamp
    await update_job(
        job_id,
        operation=operation,
        stages=stages,
        overall_progress=max(job.overall_progress if job.operation == operation else 0, min(99, int(overall))),
        message=detail,
        metrics=metrics or json.loads(job.metrics_json or "{}"),
    )


def track_cancellable(job_id: str) -> threading.Event:
    """The event cancel() sets for this job, until end_cancellable()."""
    event = _cancel_events[job_id] = threading.Event()
    return event


def end_cancellable(job_id: str) -> None:
    _cancel_events.pop(job_id, None)


async def start(job_id: str, runner, **updates) -> None:
    """Run ``runner(job_id, cancel_event)`` in the background; one at a time per job. First save ``updates``."""
    async with _task_lock:
        current = _tasks.get(job_id)
        if current and not current.done():
            raise JobError("job_busy", "This upload job is already running.")
        if updates:
            await update_job(job_id, **updates)
        task = asyncio.create_task(runner(job_id, track_cancellable(job_id)))
        _tasks[job_id] = task
        task.add_done_callback(lambda _task, jid=job_id: _task_finished(jid))


@asynccontextmanager
async def slot(slots: FairSlots, job: UploadJob, cancelled: threading.Event) -> AsyncIterator[None]:
    """Hold one of these slots for a job, which says so while it has to wait and can be cancelled then."""
    told: asyncio.Task | None = None

    def tell() -> None:
        nonlocal told
        _waiting.add(job.id)
        told = asyncio.create_task(_say(job.id, "Waiting for its turn: the server is busy with other uploads"))

    async with AsyncExitStack() as held:
        said_before = None
        try:
            await held.enter_async_context(slots.turn(job.owner_id, on_wait=tell))
        except asyncio.CancelledError:
            if cancelled.is_set():
                raise JobCancelled() from None
            raise
        finally:
            _waiting.discard(job.id)
            if told is not None:
                said_before = await told
        if said_before is not None:
            await _say(job.id, said_before)
        yield


async def _say(job_id: str, text: str) -> str | None:
    """Have the job tell what it is doing; returns what it said before."""
    job = await get_job(job_id)
    if job is None:
        return None
    stages = json.loads(job.stages_json or "[]")
    for stage in stages:
        if stage["state"] == "running":
            stage["detail"] = text
    await update_job(job_id, message=text, stages=stages)
    return job.message


def _task_finished(job_id: str) -> None:
    _tasks.pop(job_id, None)
    end_cancellable(job_id)


def _remove_partial_files(job_id: str) -> None:
    directory = settings.cache_dir / "upload-jobs" / job_id
    for pattern in ("*.part*", "*.ytdl", "sample-source*", "render-source*", "x-pass*"):
        for partial in directory.glob(pattern):
            if partial.is_file():
                try:
                    partial.unlink(missing_ok=True)
                except OSError:
                    # Still held by a downloader; the job's folder is removed
                    # when it expires or is deleted.
                    pass


async def fail(job_id: str, exc: Exception) -> JobError | None:
    """End the job; returns what its owner is told, None when it was cancelled."""
    _remove_partial_files(job_id)
    job = await get_job(job_id)
    stages = json.loads(job.stages_json or "[]") if job else []
    for stage in stages:
        if stage["state"] == "running":
            stage["state"] = "stopped"  # how far it came stays as it was
    if isinstance(exc, JobCancelled):
        await update_job(job_id, status="cancelled", ready_for=None, message="Cancelled", stages=stages, error=None)
        return None
    if isinstance(exc, Refusal):
        exc = JobError(exc.detail["code"], str(exc), retryable=True)
    error = exc if isinstance(exc, JobError) else JobError("processing_failed", _what_to_tell(exc), retryable=True)
    await update_job(job_id, status="failed", ready_for=None, message=error.message, stages=stages, error=error.to_dict())
    return error


def _what_to_tell(exc: Exception) -> str:
    return str(exc) if isinstance(exc, MediaRefused) else unexpected("Working on this upload", exc)


async def cancel(job_id: str) -> dict:
    job = await require_job(job_id)
    event = _cancel_events.get(job_id)
    if event:
        event.set()
        await update_job(job_id, cancel_requested=True, message="Cancelling…")
        await _end_wait(job_id)
    elif job.status in ACTIVE_STATES:
        await fail(job_id, JobCancelled())
    else:
        raise JobError("cancel_not_allowed", "This upload job is not active.")
    return await snapshot(job_id)


async def _end_wait(job_id: str) -> None:
    """Have a cancelled job that waits for a slot end now."""
    task = _tasks.get(job_id)
    if task is not None and job_id in _waiting:
        task.cancel()
        await asyncio.wait({task})


async def delete_job(job_id: str) -> None:
    job = await get_job(job_id)
    if not job:
        return
    if job.status in ACTIVE_STATES:
        raise JobError("job_busy", "Cancel the active job before removing it.")
    directory = settings.cache_dir / "upload-jobs" / job_id
    if directory.exists():
        shutil.rmtree(directory, ignore_errors=True)
    async with async_session() as session:
        await session.execute(delete(UploadJob).where(UploadJob.id == job_id))
        await session.commit()
    await _broadcast(job_id)


async def end_jobs_of(owner_id: int) -> None:
    """Stop an account's jobs and remove their files; the rows go with the account."""
    async with async_session() as session:
        job_ids = list((await session.execute(select(UploadJob.id).where(UploadJob.owner_id == owner_id))).scalars())
    running = [_tasks[job_id] for job_id in job_ids if job_id in _tasks]
    for job_id in job_ids:
        if job_id in _cancel_events:
            _cancel_events[job_id].set()
            await _end_wait(job_id)
    if running:
        # Most see the event soon; one that waits for a slow site is not waited for.
        _, slow = await asyncio.wait(running, timeout=10)
        for task in slow:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
    for job_id in job_ids:
        await asyncio.to_thread(shutil.rmtree, settings.cache_dir / "upload-jobs" / job_id, ignore_errors=True)


async def stop_active_jobs() -> None:
    """End the running jobs because the server is stopping.

    Their rows keep the active status, so the next start marks them interrupted
    and removes the partial files, which needs FFmpeg to have let go of them.
    """
    tasks, cancel_events = list(_tasks.values()), list(_cancel_events.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    # Cancelling a task does not stop its worker thread: these and the kill do.
    for event in cancel_events:
        event.set()
    stop_media_tools()


async def remove_artifacts(job_id: str, roles: set[str]) -> None:
    async with async_session() as session:
        result = await session.execute(select(UploadArtifact).where(UploadArtifact.job_id == job_id, UploadArtifact.role.in_(roles)))
        for artifact in result.scalars().all():
            artifact_path(artifact).unlink(missing_ok=True)
            await session.delete(artifact)
        await session.commit()


async def register_artifact(job_id: str, role: str, path: Path, filename: str, metadata: dict) -> UploadArtifact:
    """Have a file in the job's folder be one of its own. Raises JobError when its account has no room for it."""
    root = settings.cache_dir.resolve()
    relative = str(path.resolve().relative_to(root)).replace("\\", "/")
    expires = datetime.utcnow() + JOB_TTL
    digest = await asyncio.to_thread(calculate_sha256, path)

    async with async_session() as session:
        try:
            await require_room_to_wait(session, await session.scalar(select(UploadJob.owner_id).where(UploadJob.id == job_id)))
        except Refusal as exc:
            path.unlink(missing_ok=True)
            raise JobError(exc.detail["code"], str(exc), retryable=True) from exc
        artifact = UploadArtifact(
            job_id=job_id,
            role=role,
            relative_path=relative,
            filename=filename,
            mime_type=metadata.get("mimeType") or ("image/jpeg" if path.suffix.lower() in {".jpg", ".jpeg"} else mimetypes.guess_type(path.name)[0] or "application/octet-stream"),
            file_size=path.stat().st_size,
            sha256=digest,
            width=metadata.get("width"),
            height=metadata.get("height"),
            duration=metadata.get("duration"),
            metadata_json=dumps(metadata),
            expires_at=expires,
        )
        session.add(artifact)
        await session.commit()
        await session.refresh(artifact)
        return artifact


async def recover_interrupted() -> None:
    """Mark the jobs the last stop cut off. Before anyone can start or list a job: later they would look alike."""
    async with async_session() as session:
        interrupted = (await session.scalars(select(UploadJob).where(UploadJob.status.in_(ACTIVE_STATES)))).all()
        for job in interrupted:
            job.status = "interrupted"
            job.message = "Interrupted by application restart"
            job.error_json = dumps(JobError("interrupted", "Processing was interrupted by an application restart.", retryable=True).to_dict())
        await session.commit()
    for job in interrupted:
        _remove_partial_files(job.id)


async def clean_up() -> None:
    """Remove the uploads and jobs whose time is over."""
    await asyncio.to_thread(remove_abandoned_uploads)
    await remove_old_pieces()
    async with async_session() as session:
        over = select(UploadJob.id).where(UploadJob.expires_at.is_not(None), UploadJob.expires_at < datetime.utcnow())
        expired_ids = (await session.scalars(over)).all()
    for job_id in expired_ids:
        directory = settings.cache_dir / "upload-jobs" / job_id
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)
        async with async_session() as session:
            await session.execute(delete(UploadJob).where(UploadJob.id == job_id))
            await session.commit()


async def cleanup_loop() -> None:
    """Run bounded cache cleanup for the lifetime of the backend."""
    while True:
        # A failed one, say for a full disk, must not be the last until the next start.
        await watched("Clearing out old uploads", clean_up())
        await asyncio.sleep(CLEAN_UP_EVERY_SECONDS)
