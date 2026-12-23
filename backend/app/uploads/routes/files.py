import uuid
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from ...core import DiskFull, require_disk_room, settings, unexpected
from ...accounts import Refusal, get_current_user, require_ai
from ...models import User
from ...media import MediaRefused, content_type, normalize_upload_extension, own_upload_path
from ..tag_preview import model_tags, preview_job, preview_tags, start_preview
from ..waiting import accept, require_room_for
from . import imports, left_over, pieces


class UploadAutoTagPreviewRequest(BaseModel):
    tags: list[str] = []
    safety: str = "safe"
    settings: dict = {}


router = APIRouter(prefix="/api/uploads", tags=["uploads"])


async def _read_upload(request: Request) -> UploadFile:
    """The form's ``content`` file, refused as soon as the request grows past the limit.

    Declared as a parameter, FastAPI would first save the whole request to a
    temporary file, before it even looks at who is asking.
    """
    limit = settings.max_direct_upload_size
    too_large = HTTPException(status_code=413, detail=f"The file is larger than the limit of {limit // 1024**2} MB")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise too_large
    received = 0

    async def body():
        nonlocal received
        async for chunk in request.stream():
            received += len(chunk)
            if received > limit:
                raise MultiPartException("too large")  # the one error the parser removes its temporary file for
            yield chunk

    form = {}
    if request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        try:
            form = await MultiPartParser(request.headers, body()).parse()
        except MultiPartException as exc:
            raise too_large if received > limit else HTTPException(status_code=400, detail=exc.message) from exc
    content = form.get("content")
    if not isinstance(content, StarletteUploadFile):
        raise RequestValidationError([{"type": "missing", "loc": ("body", "content"), "msg": "Field required", "input": None}])
    return content


_UPLOAD_FORM = {
    "requestBody": {
        "required": True,
        "content": {"multipart/form-data": {"schema": {
            "type": "object", "required": ["content"], "properties": {"content": {"type": "string", "format": "binary"}},
        }}},
    }
}


@router.post("", openapi_extra=_UPLOAD_FORM)
async def upload_file(request: Request, current_user: User = Depends(get_current_user)):
    """
    Upload a file and get a token for creating a post.
    Compatible with szurubooru API.
    """
    try:
        declared = request.headers.get("content-length", "")
        size = int(declared) if declared.isdigit() else 0
        require_disk_room(size)
        await require_room_for(current_user.id, size - 4096)  # the form around the file is not part of it
        content = await _read_upload(request)
        try:
            return await _save_upload(content, current_user.id)
        finally:
            await content.close()
    except DiskFull as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc


async def _save_upload(content: UploadFile, owner_id: int) -> dict:
    # Validate file extension
    filename = content.filename or "unknown"
    extension = normalize_upload_extension(Path(filename).suffix.lower())

    if extension not in settings.allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"File type {extension} not allowed. Allowed types: {settings.allowed_extensions}",
        )

    # Generate unique token
    token = str(uuid.uuid4())

    # Save to temporary location
    temp_path = settings.uploads_dir / f"{token}{extension}"

    try:
        async with aiofiles.open(temp_path, "wb") as f:
            while chunk := await content.read(1024 * 1024):  # 1MB chunks
                require_disk_room()
                await f.write(chunk)
        await accept(owner_id, token, temp_path, content.filename)
    except MediaRefused as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except BaseException as e:
        temp_path.unlink(missing_ok=True)
        if isinstance(e, (DiskFull, Refusal)) or not isinstance(e, Exception):
            raise
        raise HTTPException(status_code=500, detail=unexpected("Saving the file", e)) from e

    return {"token": token}


def _own_upload(token: str, current_user: User = Depends(get_current_user)) -> Path:
    path = own_upload_path(token, current_user.id)
    if not path:
        raise HTTPException(status_code=404, detail="Invalid or expired content token")
    return path


@router.get("/{token}/content")
async def get_upload_content(path: Path = Depends(_own_upload)):
    """Serve a pending upload's file.

    The browser extension cannot preview media it never had a playable URL for
    - anything routed through yt-dlp arrives as a page URL, which is why videos
    never appeared in the popup. Once the server has fetched the file it can
    hand it back, which also gives the popup something to scrub for frame
    selection. FileResponse answers Range requests, so seeking works.
    """
    return FileResponse(path, media_type=content_type(path.suffix))


@router.get("/{token}/auto-tags")
async def auto_tags_for_upload(path: Path = Depends(_own_upload), current_user: User = Depends(require_ai)):
    """Preview optional model tags for an uploaded token."""
    return await model_tags(path)


@router.post("/{token}/auto-tags/preview")
async def preview_auto_tags_for_upload(
    request: UploadAutoTagPreviewRequest, path: Path = Depends(_own_upload), current_user: User = Depends(require_ai)
):
    """Preview AI tag suggestions for a temporary upload token without creating a post.

    Synchronous variant kept for backwards compatibility. Clients behind a
    reverse proxy should prefer the async start/poll endpoints below, since AI
    inference (video frames, Whisper, etc.) can exceed a proxy's gateway
    timeout and surface as an HTTP 504.
    """
    return await preview_tags(path, request.tags, request.safety, request.settings, current_user.id)


@router.post("/{token}/auto-tags/preview/start")
async def start_preview_auto_tags_for_upload(
    request: UploadAutoTagPreviewRequest, path: Path = Depends(_own_upload), current_user: User = Depends(require_ai)
):
    """Kick off an AI tag preview in the background and return a job id to poll."""
    job_id = start_preview(path, request.tags, request.safety, request.settings, current_user.id)
    return {"jobId": job_id, "status": "running"}


@router.get("/auto-tags/preview-jobs/{job_id}")
async def get_preview_auto_tags_job(job_id: str, current_user: User = Depends(get_current_user)):
    """Poll an AI tag preview job started via the start endpoint."""
    job = preview_job(job_id, current_user.id)
    if job is None:
        raise HTTPException(status_code=404, detail="Preview job not found or expired")
    return job


# Route order is part of matching: these come after the token routes.
router.include_router(imports.router)
router.include_router(pieces.router)
router.include_router(left_over.router)
