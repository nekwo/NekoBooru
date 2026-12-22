"""Jobs that bring in whole files: from the browser, a direct address or a Fediverse post."""
from __future__ import annotations

import json
import mimetypes
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import aiofiles
from sqlalchemy import select

from ..core import async_session, settings
from ..models import UploadJob
from ..media import MIME_TO_EXT, get_upload_path, normalize_upload_extension, remove_upload_token
from .fediverse_import import import_fediverse_post
from .job_stages import completed_stages, new_stages
from .job_state import (
    JOB_TTL,
    JobCancelled,
    JobError,
    dumps,
    end_cancellable,
    fail,
    get_job,
    job_dir,
    network_slots,
    register_artifact,
    set_progress,
    snapshot,
    start,
    track_cancellable,
    update_job,
)
from .public_fetch import public_client


async def create_ingest_job(
    kind: str,
    source_url: str | None,
    filename: str | None,
    size: int | None,
    mime_type: str | None,
    idempotency_key: str | None,
    *,
    owner_id: int,
) -> dict:
    if kind not in {"local", "direct_url", "fediverse"}:
        raise JobError("unsupported_job_kind", "Unsupported upload job kind.")
    if kind in {"direct_url", "fediverse"}:
        parsed = urlparse((source_url or "").strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise JobError("invalid_url", "Enter a valid HTTP or HTTPS URL.")
    if kind == "local":
        clean_name = Path(filename or "upload.bin").name
        if normalize_upload_extension(Path(clean_name).suffix) not in settings.allowed_extensions:
            raise JobError("unsupported_file_type", "This local file type is not supported.")
        if size is not None and (size < 0 or size > settings.max_upload_size):
            raise JobError("upload_too_large", "The local file exceeds the configured upload limit.")
    else:
        clean_name = None

    async with async_session() as session:
        if idempotency_key:
            # Per account: the same key from someone else is a different job.
            idempotency_key = f"{owner_id}:{idempotency_key}"
            existing = await session.execute(select(UploadJob).where(UploadJob.idempotency_key == idempotency_key))
            job = existing.scalars().first()
            if job:
                await session.refresh(job, ["artifacts"])
                return job.to_dict()
        operation = "upload" if kind == "local" else "direct" if kind == "direct_url" else "fediverse"
        metadata = {"filename": clean_name, "size": size, "mimeType": mime_type} if kind == "local" else {}
        job = UploadJob(
            owner_id=owner_id,
            kind=kind,
            status="created",
            operation=operation,
            ready_for="content" if kind == "local" else None,
            message="Ready for file content" if kind == "local" else "Queued for import",
            source_url=(source_url or "").strip() or None,
            source_metadata_json=dumps(metadata),
            stages_json=dumps(new_stages(operation)),
            idempotency_key=idempotency_key,
            expires_at=datetime.utcnow() + JOB_TTL,
        )
        session.add(job)
        await session.commit()
        job_id = job.id
    if kind == "direct_url":
        await start(job_id, run_direct)
    elif kind == "fediverse":
        await start(job_id, run_fediverse)
    result = await snapshot(job_id)
    assert result is not None
    return result


def _media_extension(filename: str | None, content_type: str | None) -> str:
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    extension = MIME_TO_EXT.get(mime) or normalize_upload_extension(Path(filename or "").suffix)
    if extension == ".jpeg":
        extension = ".jpg"
    if extension not in settings.allowed_extensions:
        raise JobError("unsupported_file_type", "The imported media type is not supported.")
    return extension


async def store_local_content(job_id: str, stream, content_length: int | None) -> dict:
    job = await get_job(job_id)
    if not job:
        raise JobError("job_not_found", "Upload job not found.")
    if job.kind != "local" or job.status != "created":
        raise JobError("content_not_allowed", "This job is not waiting for local file content.")
    metadata = json.loads(job.source_metadata_json or "{}")
    expected_size = int(metadata.get("size") or 0)
    if content_length is not None and content_length > settings.max_upload_size:
        raise JobError("upload_too_large", "The local file exceeds the configured upload limit.")
    extension = _media_extension(metadata.get("filename"), metadata.get("mimeType"))
    directory = job_dir(job_id)
    part = directory / f"source.part{extension}"
    final = directory / f"source{extension}"
    transferred = 0
    last_emit = 0.0
    cancel_event = track_cancellable(job_id)
    await update_job(job_id, status="uploading", operation="upload", ready_for=None, stages=new_stages("upload"), overall_progress=0, message="Validating local file", error=None)
    await set_progress(job_id, "upload", "validate", 5, "Validating local file")
    try:
        async with aiofiles.open(part, "wb") as handle:
            async for chunk in stream:
                if cancel_event.is_set():
                    raise JobCancelled()
                if not chunk:
                    continue
                transferred += len(chunk)
                if transferred > settings.max_upload_size:
                    raise JobError("upload_too_large", "The local file exceeds the configured upload limit.")
                await handle.write(chunk)
                now = time.monotonic()
                if now - last_emit >= 0.25:
                    last_emit = now
                    total = content_length or expected_size or 0
                    percent = min(99, int(transferred / total * 100)) if total else 1
                    await set_progress(
                        job_id,
                        "upload",
                        "transfer",
                        10 + int(percent * 0.8),
                        "Uploading local file",
                        metrics={"downloadedBytes": transferred, "totalBytes": total or None},
                    )
        if transferred == 0:
            raise JobError("empty_upload", "The uploaded file is empty.")
        if expected_size and transferred != expected_size:
            raise JobError("upload_size_mismatch", "The uploaded byte count does not match the declared file size.", retryable=True)
        await set_progress(job_id, "upload", "register", 95, "Registering local upload")
        part.replace(final)
        await register_artifact(
            job_id,
            "source",
            final,
            Path(metadata.get("filename") or f"upload{extension}").name,
            {"mimeType": metadata.get("mimeType") or mimetypes.guess_type(final.name)[0]},
        )
        await update_job(job_id, status="content_ready", ready_for="publish", overall_progress=100, message="Local file ready", stages=completed_stages("upload"), metrics={"downloadedBytes": transferred, "totalBytes": transferred})
    except Exception as exc:
        part.unlink(missing_ok=True)
        await fail(job_id, exc)
        if isinstance(exc, JobError):
            raise
        if isinstance(exc, JobCancelled):
            raise JobError("cancelled", "Upload was cancelled.") from exc
        raise JobError("upload_failed", str(exc), retryable=True) from exc
    finally:
        end_cancellable(job_id)
    result = await snapshot(job_id)
    assert result is not None
    return result


async def run_direct(job_id: str, cancel: threading.Event) -> None:
    part: Path | None = None
    try:
        job = await get_job(job_id)
        if not job:
            return
        await update_job(job_id, status="downloading", operation="direct", ready_for=None, stages=new_stages("direct"), overall_progress=0, message="Resolving direct media URL", error=None, cancel_requested=False)
        await set_progress(job_id, "direct", "resolve", 5, "Resolving direct media URL")
        directory = job_dir(job_id)
        async with network_slots:
            async with public_client(60) as client:
                async with client.stream("GET", job.source_url or "", headers={"User-Agent": "NekoBooru/4 remote-ingest", "Accept": "image/*,video/*,*/*"}) as response:
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").split(";", 1)[0]
                    extension = _media_extension(urlparse(str(response.url)).path, content_type)
                    total = int(response.headers.get("content-length") or 0)
                    if total > settings.max_upload_size:
                        raise JobError("upload_too_large", "The remote file exceeds the configured upload limit.")
                    part = directory / f"source.part{extension}"
                    final = directory / f"source{extension}"
                    transferred = 0
                    await set_progress(job_id, "direct", "download", 10, "Downloading remote media")
                    async with aiofiles.open(part, "wb") as handle:
                        async for chunk in response.aiter_bytes(256 * 1024):
                            if cancel.is_set():
                                raise JobCancelled()
                            transferred += len(chunk)
                            if transferred > settings.max_upload_size:
                                raise JobError("upload_too_large", "The remote file exceeds the configured upload limit.")
                            await handle.write(chunk)
                            percent = min(99, int(transferred / total * 100)) if total else 1
                            await set_progress(job_id, "direct", "download", 10 + int(percent * 0.8), "Downloading remote media", metrics={"downloadedBytes": transferred, "totalBytes": total or None})
        if transferred == 0:
            raise JobError("empty_download", "The remote server returned an empty file.")
        await set_progress(job_id, "direct", "register", 95, "Registering remote upload")
        part.replace(final)
        filename = Path(urlparse(job.source_url or "").path).name or f"download{extension}"
        await register_artifact(job_id, "source", final, filename, {"mimeType": content_type, "sourceUrl": str(response.url)})
        await update_job(job_id, status="content_ready", ready_for="publish", overall_progress=100, message="Remote media ready", source_metadata={"canonicalUrl": str(response.url), "filename": filename, "mimeType": content_type}, stages=completed_stages("direct"), metrics={"downloadedBytes": transferred, "totalBytes": total or transferred})
    except Exception as exc:
        if part:
            part.unlink(missing_ok=True)
        await fail(job_id, exc)


async def run_fediverse(job_id: str, cancel: threading.Event) -> None:
    pending_tokens: set[str] = set()
    try:
        job = await get_job(job_id)
        if not job:
            return
        await update_job(job_id, status="downloading", operation="fediverse", ready_for=None, stages=new_stages("fediverse"), overall_progress=0, message="Resolving Fediverse post", error=None, cancel_requested=False)
        await set_progress(job_id, "fediverse", "resolve", 5, "Resolving Fediverse post")
        async with network_slots:
            result = await import_fediverse_post(job.source_url or "", job.owner_id)
        if cancel.is_set():
            raise JobCancelled()
        imported = result.get("uploads") or []
        pending_tokens = {item.get("token") for item in imported if item.get("token")}
        await set_progress(job_id, "fediverse", "attachments", 30, f"Found {len(imported)} attachment(s)")
        directory = job_dir(job_id)
        for index, item in enumerate(imported, start=1):
            token = item.get("token")
            source_path = get_upload_path(token)
            if not source_path or not source_path.exists():
                raise JobError("attachment_missing", "A resolved Fediverse attachment was unavailable.", retryable=True)
            extension = _media_extension(item.get("filename"), mimetypes.guess_type(source_path.name)[0])
            final = directory / f"source-{index}{extension}"
            source_path.replace(final)
            remove_upload_token(token)
            pending_tokens.discard(token)
            await set_progress(job_id, "fediverse", "download", 30 + int(index / len(imported) * 55), f"Downloaded attachment {index} of {len(imported)}")
            await register_artifact(job_id, "source", final, Path(item.get("filename") or final.name).name, {"mimeType": mimetypes.guess_type(final.name)[0], "attachmentIndex": index})
        await set_progress(job_id, "fediverse", "register", 95, "Registering Fediverse media")
        await update_job(job_id, status="content_ready", ready_for="publish", overall_progress=100, message=f"{len(imported)} attachment(s) ready", source_metadata={"canonicalUrl": result.get("source") or job.source_url, "tags": result.get("tags") or [], "title": result.get("title"), "platform": result.get("platform")}, stages=completed_stages("fediverse"), metrics={"attachmentCount": len(imported)})
    except Exception as exc:
        await fail(job_id, exc)
    finally:
        if pending_tokens:
            for token in pending_tokens:
                source_path = get_upload_path(token)
                if source_path:
                    source_path.unlink(missing_ok=True)
                remove_upload_token(token)
