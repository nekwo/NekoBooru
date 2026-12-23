from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...accounts import check_may, get_current_user
from ...models import UploadArtifact, UploadJob, User
from ..clip_jobs import create_remote_job, request_render, request_sample
from ..file_jobs import content_from_pieces, content_from_upload, create_ingest_job, store_local_content
from ..job_retry import retry, retry_signed_in
from ..job_state import ACTIVE_STATES, JobError, artifact_path, cancel, delete_job, snapshot, subscribe
from ..publish import PublishRequest, start_publishing
from ..remote_files import tick_for
from ..waiting import require_room_for
from ..ytdlp import forget_cookies


router = APIRouter(prefix="/api", tags=["upload-jobs"])


async def require_own_job(
    job_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> None:
    owner_id = await db.scalar(select(UploadJob.owner_id).where(UploadJob.id == job_id))
    if owner_id != current_user.id:
        raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": "Upload job not found."})


OWN_JOB = [Depends(require_own_job)]


class SelectionRequest(BaseModel):
    startMs: int
    endMs: int


class OpenSelectionRequest(BaseModel):
    startMs: int = 0
    endMs: int | None = None  # None: to the end of the video, capped at the X limit


class CreateUploadJobRequest(BaseModel):
    kind: str = "remote_clip"
    library: Literal["mine", "server"] | None = None  # where its post goes; publishing may still say another
    sourceUrl: str | None = None
    selection: OpenSelectionRequest | None = None
    profile: str = "x-standard"
    wholeVideo: bool = False  # no preview or trimming; ignores selection (X-ready still stops at its limit)
    filename: str | None = None
    size: int | None = None
    mimeType: str | None = None


class SampleRequest(SelectionRequest):
    revision: int


class ContentFromRequest(BaseModel):
    piecesId: str = ""  # what came through /api/uploads/pieces
    token: str = ""  # or any finished upload


class SignInRequest(BaseModel):
    cookies: str = Field(min_length=1, max_length=1024 * 1024)  # as in a cookies.txt


class RenderRequest(BaseModel):
    revision: int
    profile: str = "x-standard"


def _http_error(exc: JobError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail=exc.to_dict())


@router.post("/upload-jobs", status_code=202)
async def create_upload_job(
    request: CreateUploadJobRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
):
    if request.kind != "local":
        check_may(current_user, tick_for(request.sourceUrl))
    await require_room_for(current_user.id, request.size or 0)
    try:
        if request.kind == "remote_clip":
            if not request.sourceUrl:
                raise JobError("invalid_url", "A sourceUrl is required for remote clips.")
            return await create_remote_job(
                request.sourceUrl,
                request.selection.model_dump() if request.selection else None,
                request.profile,
                idempotency_key,
                request.wholeVideo,
                owner_id=current_user.id,
                library=request.library,
            )
        return await create_ingest_job(
            request.kind,
            request.sourceUrl,
            request.filename,
            request.size,
            request.mimeType,
            idempotency_key,
            owner_id=current_user.id,
            library=request.library,
        )
    except JobError as exc:
        raise _http_error(exc)


@router.put("/upload-jobs/{job_id}/content", dependencies=OWN_JOB)
async def put_upload_job_content(job_id: str, request: Request, current_user: User = Depends(get_current_user)):
    raw_length = request.headers.get("content-length")
    try:
        content_length = int(raw_length) if raw_length is not None else None
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "invalid_content_length", "message": "Content-Length is invalid."})
    await require_room_for(current_user.id, content_length or 0)
    try:
        return await store_local_content(job_id, request.stream(), content_length)
    except JobError as exc:
        raise _http_error(exc)


@router.post("/upload-jobs/{job_id}/content-from", dependencies=OWN_JOB)
async def take_upload_job_content(
    job_id: str, request: ContentFromRequest, current_user: User = Depends(get_current_user)
):
    """Give a local job a file that the server has already, in place of sending it here."""
    try:
        if request.token:
            return await content_from_upload(job_id, request.token)
        return await content_from_pieces(job_id, request.piecesId)
    except JobError as exc:
        raise _http_error(exc)


@router.get("/upload-jobs/{job_id}", dependencies=OWN_JOB)
async def get_upload_job(job_id: str, current_user: User = Depends(get_current_user)):
    result = await snapshot(job_id)
    if result is None:
        raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": "Upload job not found."})
    return result


@router.get("/upload-jobs/{job_id}/events", dependencies=OWN_JOB)
async def upload_job_events(job_id: str, request: Request):
    if await snapshot(job_id) is None:
        raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": "Upload job not found."})

    async def stream():
        first = True
        async for payload in subscribe(job_id):
            try:
                await get_current_user(request)
            except HTTPException:  # signed out, or shut out, since it began
                return
            if payload is None:
                yield ": heartbeat\n\n"
            else:
                if first:
                    event = "snapshot"
                    first = False
                elif payload.get("status") == "failed":
                    event = "error"
                elif payload.get("status") in ACTIVE_STATES:
                    event = "progress"
                else:
                    event = "state"
                yield f"event: {event}\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/upload-jobs/{job_id}/sample", dependencies=OWN_JOB, status_code=202)
async def sample_upload_job(job_id: str, request: SampleRequest, current_user: User = Depends(get_current_user)):
    try:
        return await request_sample(job_id, request.startMs, request.endMs, request.revision)
    except JobError as exc:
        raise _http_error(exc)


@router.post("/upload-jobs/{job_id}/render", dependencies=OWN_JOB, status_code=202)
async def render_upload_job(job_id: str, request: RenderRequest, current_user: User = Depends(get_current_user)):
    try:
        return await request_render(job_id, request.revision, request.profile)
    except JobError as exc:
        raise _http_error(exc)


@router.post("/upload-jobs/{job_id}/publish", dependencies=OWN_JOB, status_code=202)
async def publish_upload_job(
    job_id: str,
    request: PublishRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
):
    forget_cookies(job_id)  # everything is downloaded
    try:
        return await start_publishing(job_id, request, current_user.id)
    except JobError as exc:
        raise _http_error(exc)


@router.post("/upload-jobs/{job_id}/cancel", dependencies=OWN_JOB, status_code=202)
async def cancel_upload_job(job_id: str, current_user: User = Depends(get_current_user)):
    try:
        return await cancel(job_id)
    except JobError as exc:
        raise _http_error(exc)


@router.post("/upload-jobs/{job_id}/retry", dependencies=OWN_JOB, status_code=202)
async def retry_upload_job(job_id: str, current_user: User = Depends(get_current_user)):
    try:
        return await retry(job_id)
    except JobError as exc:
        raise _http_error(exc)


@router.post("/upload-jobs/{job_id}/sign-in", dependencies=OWN_JOB, status_code=202)
async def sign_in_upload_job(job_id: str, request: SignInRequest, current_user: User = Depends(get_current_user)):
    """The browser extension lends this one job a login to the video's site. It is never saved or told."""
    try:
        return await retry_signed_in(job_id, request.cookies)
    except JobError as exc:
        raise _http_error(exc)


@router.delete("/upload-jobs/{job_id}", dependencies=OWN_JOB, status_code=204)
async def remove_upload_job(job_id: str, current_user: User = Depends(get_current_user)):
    try:
        await delete_job(job_id)
        forget_cookies(job_id)
    except JobError as exc:
        raise _http_error(exc)


@router.get("/upload-artifacts/{artifact_id}/content")
async def get_upload_artifact(
    artifact_id: str,
    download: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    artifact = await db.get(UploadArtifact, artifact_id)
    if not artifact:
        raise HTTPException(status_code=404, detail={"code": "artifact_not_found", "message": "Upload artifact not found."})
    await require_own_job(artifact.job_id, current_user, db)
    try:
        path = artifact_path(artifact)
    except JobError as exc:
        raise _http_error(exc)
    if not path.exists():
        raise HTTPException(status_code=404, detail={"code": "artifact_missing", "message": "Upload artifact expired."})
    disposition = "attachment" if download else "inline"
    return FileResponse(path, media_type=artifact.mime_type, filename=artifact.filename, content_disposition_type=disposition)
