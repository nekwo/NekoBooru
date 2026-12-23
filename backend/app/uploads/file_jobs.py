"""Jobs that bring in whole files: from the browser, a direct address or a Fediverse post."""
from __future__ import annotations

import asyncio
import json
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import aiofiles

from ..core import public_client, settings
from ..media import (
    MediaRefused,
    check_media,
    content_type,
    get_upload_path,
    normalize_upload_extension,
    own_upload_path,
    remove_upload_token,
    upload_name,
)
from ..models import UploadJob
from .fediverse_import import import_fediverse_post
from .job_stages import completed_stages, new_stages
from .job_state import (
    JobCancelled,
    JobError,
    create_job,
    dumps,
    end_cancellable,
    fail,
    get_job,
    job_dir,
    network_slots,
    register_artifact,
    require_job,
    require_room,
    require_tick,
    set_progress,
    slot,
    snapshot,
    start,
    track_cancellable,
    update_job,
)
from .pieces import take_whole_file
from .remote_files import ImportFailed, file_name, media_extension, parse_web_url


async def create_ingest_job(
    kind: str,
    source_url: str | None,
    filename: str | None,
    size: int | None,
    mime_type: str | None,
    idempotency_key: str | None,
    *,
    owner_id: int,
    library: str | None = None,
) -> dict:
    if kind not in {"local", "direct_url", "fediverse"}:
        raise JobError("unsupported_job_kind", "Unsupported upload job kind.")
    if kind in {"direct_url", "fediverse"}:
        try:
            parse_web_url((source_url or "").strip())
        except ImportFailed as exc:
            raise JobError("invalid_url", "Enter a valid HTTP or HTTPS URL.") from exc
    if kind == "local":
        clean_name = Path(filename or "upload.bin").name
        if normalize_upload_extension(Path(clean_name).suffix) not in settings.allowed_extensions:
            raise JobError("unsupported_file_type", "This local file type is not supported.")
        if size is not None and (size < 0 or size > settings.max_direct_upload_size):
            raise JobError("upload_too_large", "The local file exceeds the configured upload limit.")
    else:
        clean_name = None

    operation = "upload" if kind == "local" else "direct" if kind == "direct_url" else "fediverse"
    metadata = {"filename": clean_name, "size": size, "mimeType": mime_type} if kind == "local" else {}
    job_id, new = await create_job(
        owner_id,
        idempotency_key,
        library=library,
        kind=kind,
        operation=operation,
        ready_for="content" if kind == "local" else None,
        message="Ready for file content" if kind == "local" else "Queued for import",
        source_url=(source_url or "").strip() or None,
        source_metadata_json=dumps(metadata),
        stages_json=dumps(new_stages(operation)),
    )
    if new and kind == "direct_url":
        await start(job_id, run_direct)
    elif new and kind == "fediverse":
        await start(job_id, run_fediverse)
    return await snapshot(job_id)


def _extension(filename: str | None, content_type: str | None) -> str:
    extension = media_extension(content_type, filename)
    if extension is None:
        raise JobError("unsupported_file_type", "The imported media type is not supported.")
    return extension


async def _register_source(job_id: str, part: Path, name: str, fallback: str, metadata: dict) -> tuple[str, str]:
    """Check a file that has arrived and register it as what it really is; returns its name and content type."""
    try:
        extension = (await asyncio.to_thread(check_media, part)).extension
    except MediaRefused as exc:
        raise JobError("unsupported_file_type", str(exc)) from exc
    final = part.replace(part.with_name(f"source{extension}"))
    filename = file_name(name, fallback, extension)
    await register_artifact(job_id, "source", final, filename, {"mimeType": content_type(extension), **metadata})
    return filename, content_type(extension)


async def _waiting_for_content(job_id: str) -> UploadJob:
    job = await require_job(job_id)
    if job.kind != "local" or job.status != "created":
        raise JobError("content_not_allowed", "This job is not waiting for local file content.")
    return job


async def store_local_content(job_id: str, stream, content_length: int | None) -> dict:
    job = await _waiting_for_content(job_id)
    metadata = json.loads(job.source_metadata_json or "{}")
    expected_size = int(metadata.get("size") or 0)
    if content_length is not None and content_length > settings.max_direct_upload_size:
        raise JobError("upload_too_large", "The local file exceeds the configured upload limit.")
    require_room(content_length or expected_size)
    extension = _extension(metadata.get("filename"), metadata.get("mimeType"))
    directory = job_dir(job_id)
    part = directory / f"source.part{extension}"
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
                if transferred > settings.max_direct_upload_size:
                    raise JobError("upload_too_large", "The local file exceeds the configured upload limit.")
                require_room()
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
        await _content_arrived(job_id, part, metadata, transferred)
    except Exception as exc:
        raise await _content_failed(job_id, part, exc) from exc
    finally:
        end_cancellable(job_id)
    return await snapshot(job_id)


async def content_from_pieces(job_id: str, pieces_id: str) -> dict:
    """The same with a file that has arrived in pieces."""
    job = await _waiting_for_content(job_id)
    metadata = json.loads(job.source_metadata_json or "{}")
    part = job_dir(job_id) / f"source.part{_extension(metadata.get('filename'), metadata.get('mimeType'))}"
    await take_whole_file(pieces_id, job.owner_id, part)
    return await _content_taken(job_id, part, metadata)


async def content_from_upload(job_id: str, token: str) -> dict:
    """The same with a file that is an upload already: the AI has looked at it, or yt-dlp brought it."""
    job = await _waiting_for_content(job_id)
    path = own_upload_path(token, job.owner_id)
    if path is None:
        raise JobError("upload_not_found", "The server no longer has this file. Add it again.")
    metadata = {**json.loads(job.source_metadata_json or "{}"), "filename": upload_name(token)}
    result = await _content_taken(job_id, job_dir(job_id) / f"source.part{path.suffix}", metadata, still_at=path)
    remove_upload_token(token)
    return result


async def _content_taken(job_id: str, part: Path, metadata: dict, *, still_at: Path | None = None) -> dict:
    """Check the file and have it as the job's; ``still_at``: move it from there first."""
    try:
        await update_job(job_id, status="uploading", operation="upload", ready_for=None, stages=new_stages("upload"), overall_progress=0, message="Checking local file", error=None, source_metadata=metadata)
        if still_at is not None:
            await asyncio.to_thread(shutil.move, still_at, part)  # the cache may be on another disk
        await _content_arrived(job_id, part, metadata, part.stat().st_size)
    except Exception as exc:
        raise await _content_failed(job_id, part, exc) from exc
    return await snapshot(job_id)


async def _content_arrived(job_id: str, part: Path, metadata: dict, size: int) -> None:
    expected_size = int(metadata.get("size") or 0)
    if expected_size and size != expected_size:
        raise JobError("upload_size_mismatch", "The uploaded byte count does not match the declared file size.", retryable=True)
    await set_progress(job_id, "upload", "register", 95, "Registering local upload")
    await _register_source(job_id, part, metadata.get("filename") or "", "upload", {})
    await update_job(job_id, status="content_ready", ready_for="publish", overall_progress=100, message="Local file ready", stages=completed_stages("upload"), metrics={"downloadedBytes": size, "totalBytes": size})


async def _content_failed(job_id: str, part: Path, exc: Exception) -> JobError:
    """End the job; returns what whoever sent the content is told."""
    part.unlink(missing_ok=True)
    await fail(job_id, exc)
    if isinstance(exc, JobError):
        return exc
    if isinstance(exc, JobCancelled):
        return JobError("cancelled", "Upload was cancelled.")
    return JobError("upload_failed", str(exc), retryable=True)


async def run_direct(job_id: str, cancel: threading.Event) -> None:
    part: Path | None = None
    try:
        job = await get_job(job_id)
        if not job:
            return
        await update_job(job_id, status="downloading", operation="direct", ready_for=None, stages=new_stages("direct"), overall_progress=0, message="Resolving direct media URL", error=None, cancel_requested=False)
        await set_progress(job_id, "direct", "resolve", 5, "Resolving direct media URL")
        directory = job_dir(job_id)
        async with slot(network_slots, job, cancel):
            await require_tick(job)
            async with public_client(60) as client:
                async with client.stream("GET", job.source_url or "", headers={"User-Agent": "NekoBooru/4 remote-ingest", "Accept": "image/*,video/*,*/*"}) as response:
                    response.raise_for_status()
                    extension = _extension(urlparse(str(response.url)).path, response.headers.get("content-type"))
                    total = int(response.headers.get("content-length") or 0)
                    if total > settings.max_upload_size:
                        raise JobError("upload_too_large", "The remote file exceeds the configured upload limit.")
                    require_room(total)
                    part = directory / f"source.part{extension}"
                    transferred = 0
                    await set_progress(job_id, "direct", "download", 10, "Downloading remote media")
                    async with aiofiles.open(part, "wb") as handle:
                        async for chunk in response.aiter_bytes(256 * 1024):
                            if cancel.is_set():
                                raise JobCancelled()
                            transferred += len(chunk)
                            if transferred > settings.max_upload_size:
                                raise JobError("upload_too_large", "The remote file exceeds the configured upload limit.")
                            require_room()
                            await handle.write(chunk)
                            percent = min(99, int(transferred / total * 100)) if total else 1
                            await set_progress(job_id, "direct", "download", 10 + int(percent * 0.8), "Downloading remote media", metrics={"downloadedBytes": transferred, "totalBytes": total or None})
        if transferred == 0:
            raise JobError("empty_download", "The remote server returned an empty file.")
        await set_progress(job_id, "direct", "register", 95, "Registering remote upload")
        filename, mime_type = await _register_source(
            job_id, part, urlparse(job.source_url or "").path, "download", {"sourceUrl": str(response.url)}
        )
        await update_job(job_id, status="content_ready", ready_for="publish", overall_progress=100, message="Remote media ready", source_metadata={"canonicalUrl": str(response.url), "filename": filename, "mimeType": mime_type}, stages=completed_stages("direct"), metrics={"downloadedBytes": transferred, "totalBytes": total or transferred})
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
        async with slot(network_slots, job, cancel):
            await require_tick(job)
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
            extension = source_path.suffix
            final = directory / f"source-{index}{extension}"
            await asyncio.to_thread(shutil.move, source_path, final)  # the cache may be on another disk
            remove_upload_token(token)
            pending_tokens.discard(token)
            await set_progress(job_id, "fediverse", "download", 30 + int(index / len(imported) * 55), f"Downloaded attachment {index} of {len(imported)}")
            await register_artifact(job_id, "source", final, Path(item.get("filename") or final.name).name, {"mimeType": content_type(extension), "attachmentIndex": index})
        await set_progress(job_id, "fediverse", "register", 95, "Registering Fediverse media")
        await update_job(job_id, status="content_ready", ready_for="publish", overall_progress=100, message=f"{len(imported)} attachment(s) ready", source_metadata={"canonicalUrl": result.get("source") or job.source_url, "tags": result.get("tags") or [], "title": result.get("title"), "platform": result.get("platform")}, stages=completed_stages("fediverse"), metrics={"attachmentCount": len(imported)})
    except ImportFailed as exc:
        await fail(job_id, JobError("import_failed", str(exc.detail), retryable=True))
    except Exception as exc:
        await fail(job_id, exc)
    finally:
        if pending_tokens:
            for token in pending_tokens:
                source_path = get_upload_path(token)
                if source_path:
                    source_path.unlink(missing_ok=True)
                remove_upload_token(token)
