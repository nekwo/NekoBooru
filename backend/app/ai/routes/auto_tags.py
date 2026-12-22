import asyncio
import hmac
import json
import tempfile
from ipaddress import ip_address
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from starlette.datastructures import FormData, UploadFile

from ...core import async_session, settings
from ...accounts import get_current_admin, get_current_user, hide_server_paths
from ...models import AutoTagJob, AutoTagSuggestion, User
from .. import jobs
from ...boorus import delete_gelbooru_credentials, save_gelbooru_credentials
from ..auto_tagger import (
    cancel_model_download,
    delete_model_cache,
    delete_huggingface_token,
    delete_tagger_worker_token,
    download_all_model_ids,
    infer_local,
    load_options,
    current_download_job,
    model_registry_payload,
    current_model_load_job,
    model_statuses,
    result_to_json,
    save_huggingface_token,
    save_options,
    save_tagger_worker_token,
    start_model_load,
    start_model_download,
    status as tagger_status,
    tagger_worker_token,
    unload_model,
    validate_options,
    worker_status,
)

router = APIRouter(prefix="/api/auto-tags", tags=["auto-tags"])


class AutoTagSettingsBody(BaseModel):
    settings: dict


class JobCreateBody(BaseModel):
    mode: str = "lightly_tagged"
    dryRun: bool = True
    postIds: list[int] = []
    settings: dict = {}


class HuggingFaceTokenBody(BaseModel):
    token: str


class GelbooruCredentialsBody(BaseModel):
    userId: str
    apiKey: str


class WorkerTokenBody(BaseModel):
    token: str


# A proxy on this machine connects from loopback on behalf of anyone; these are how it says so.
_FORWARDING_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip", "cf-connecting-ip")


def _require_worker_token(request: Request, x_tagger_token: Optional[str] = Header(None)) -> None:
    """Authenticate inbound worker calls.

    Without a configured token (NEKO_TAGGER_WORKER_TOKEN or the saved one) only
    this machine itself may call, and only while the server is bound to loopback.
    """
    expected = tagger_worker_token()
    if not expected:
        if not (_host_is_loopback(settings.host) and _called_from_this_machine(request)):
            raise HTTPException(
                status_code=403,
                detail="This tagger worker needs a worker token before it accepts calls from other machines",
            )
    elif not hmac.compare_digest((x_tagger_token or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid or missing tagger worker token")


def _called_from_this_machine(request: Request) -> bool:
    if any(header in request.headers for header in _FORWARDING_HEADERS):
        return False
    return request.client is not None and _host_is_loopback(request.client.host)


def _host_is_loopback(host: str) -> bool:
    normalized = str(host or "").strip().lower()
    if normalized in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ip_address(normalized).is_loopback
    except ValueError:
        return False


@router.get("/settings")
async def get_auto_tag_settings(current_user: User = Depends(get_current_user)):
    answer = dict(load_options().__dict__)
    if not current_user.is_admin:
        answer["remoteUrl"] = ""
    return answer


@router.put("/settings")
async def put_auto_tag_settings(body: AutoTagSettingsBody, current_user: User = Depends(get_current_admin)):
    return save_options(body.settings).__dict__


@router.get("/registry")
async def get_auto_tag_registry(current_user: User = Depends(get_current_user)):
    # Static model metadata: cheap, unlike /status, so every view can load it first.
    return model_registry_payload()


@router.get("/status")
async def get_auto_tag_status(current_user: User = Depends(get_current_user)):
    # The first call imports torch and probes CUDA (seconds); in a thread it
    # no longer stalls every other request behind it.
    return _hide_worker_address(hide_server_paths(await asyncio.to_thread(tagger_status), current_user), current_user)


def _hide_worker_address(answer: dict, user: User) -> dict:
    """Where the worker runs is for admins to know; that there is one is not."""
    remote = answer.get("remote")
    if user.is_admin or not remote:
        return answer
    # What follows the colon is the network library's own words, which can name the host.
    error = str(remote["error"]).split(":")[0] if remote["error"] else None
    return {**answer, "remote": {**remote, "url": "(worker address)" if remote["url"] else "", "error": error}}


@router.get("/models")
async def get_auto_tag_models(current_user: User = Depends(get_current_user)):
    return {
        "models": hide_server_paths(model_statuses(), current_user),
        "downloadJob": current_download_job(),
    }


@router.post("/models/{model_id}/download")
async def download_one_auto_tag_model(model_id: str, current_user: User = Depends(get_current_admin)):
    try:
        # Reads the model cache, and for a GGUF model runs a process to look for llama.cpp.
        return await asyncio.to_thread(start_model_download, [model_id])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/models/download-all")
async def download_all_auto_tag_models(current_user: User = Depends(get_current_admin)):
    try:
        ids = download_all_model_ids()
        return await asyncio.to_thread(start_model_download, ids)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/models/download-job")
async def get_auto_tag_download_job(current_user: User = Depends(get_current_user)):
    return hide_server_paths(current_download_job(), current_user)


@router.post("/models/download-job/cancel")
async def cancel_auto_tag_download_job(current_user: User = Depends(get_current_admin)):
    try:
        return cancel_model_download()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/models/{model_id}/load")
async def load_one_auto_tag_model(model_id: str, current_user: User = Depends(get_current_admin)):
    # Tagging loads what it needs by itself, so a regular account can do without this.
    try:
        return start_model_load(model_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/models/load-job")
async def get_auto_tag_load_job(current_user: User = Depends(get_current_user)):
    return hide_server_paths(current_model_load_job(), current_user)


@router.post("/models/{model_id}/unload")
async def unload_one_auto_tag_model(model_id: str, current_user: User = Depends(get_current_admin)):
    try:
        return unload_model(model_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/models/{model_id}")
async def delete_one_auto_tag_model(model_id: str, current_user: User = Depends(get_current_admin)):
    try:
        return delete_model_cache(model_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.put("/huggingface-token")
async def put_huggingface_token(body: HuggingFaceTokenBody, current_user: User = Depends(get_current_admin)):
    try:
        save_huggingface_token(body.token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return tagger_status()


@router.delete("/huggingface-token")
async def delete_huggingface_token_endpoint(current_user: User = Depends(get_current_admin)):
    delete_huggingface_token()
    return tagger_status()


@router.put("/gelbooru-credentials")
async def put_gelbooru_credentials(body: GelbooruCredentialsBody, current_user: User = Depends(get_current_admin)):
    try:
        save_gelbooru_credentials(body.userId, body.apiKey)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return tagger_status()


@router.delete("/gelbooru-credentials")
async def delete_gelbooru_credentials_endpoint(current_user: User = Depends(get_current_admin)):
    delete_gelbooru_credentials()
    return tagger_status()


@router.put("/worker-token")
async def put_worker_token(body: WorkerTokenBody, current_user: User = Depends(get_current_admin)):
    try:
        save_tagger_worker_token(body.token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return tagger_status()


@router.delete("/worker-token")
async def delete_worker_token_endpoint(current_user: User = Depends(get_current_admin)):
    delete_tagger_worker_token()
    return tagger_status()


@router.get("/worker-status", dependencies=[Depends(_require_worker_token)])
async def get_worker_status():
    # The token names no account, so the answer is cut down as for a regular one.
    return hide_server_paths(await asyncio.to_thread(worker_status), User(is_admin=False))


# Room beside the file for the options and the form's own framing.
_INFER_FORM_OVERHEAD = 2 * 1024 * 1024


async def _read_infer_form(request: Request) -> FormData:
    """The uploaded form, given up on as soon as it is larger than an upload may be."""
    too_large = HTTPException(status_code=413, detail="The file exceeds this worker's upload limit")
    received = 0

    async def receive():
        nonlocal received
        message = await request.receive()
        received += len(message.get("body") or b"")
        if received > settings.max_upload_size + _INFER_FORM_OVERHEAD:
            raise too_large
        return message

    form = await Request(request.scope, receive).form()
    file = form.get("file")
    if not isinstance(file, UploadFile):
        raise HTTPException(status_code=422, detail="file is required")
    if (file.size or 0) > settings.max_upload_size:
        await form.close()
        raise too_large
    return form


# The form is read in the handler, not declared as parameters: FastAPI would
# store the whole body before it checked the token.
@router.post("/infer", dependencies=[Depends(_require_worker_token)])
async def infer_media(request: Request):
    """Stateless inference endpoint served by a GPU worker instance.

    Accepts a form with a media ``file`` plus JSON ``options``, runs the model
    pipeline locally in this process, and returns the tag result. Used by another
    NekoBooru instance that has remote inference enabled.
    """
    form = await _read_infer_form(request)
    file = form["file"]
    try:
        parsed = json.loads(form.get("options") or "{}")
        if not isinstance(parsed, dict):
            parsed = {}
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=400, detail="options must be valid JSON")

    # Force local inference so a misconfigured worker can't bounce the request on.
    opts = validate_options({**load_options().__dict__, **parsed, "remoteEnabled": False, "enabled": True})

    suffix = Path(file.filename or "").suffix or ".bin"
    infer_dir = settings.cache_dir / "infer"
    infer_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(suffix=suffix, dir=infer_dir)
    tmp_path = Path(tmp_name)
    try:
        with open(fd, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        # Workers get hit by several callers at once; keep inference off the
        # event loop so queued requests are served instead of stalling the API.
        result = await asyncio.to_thread(infer_local, tmp_path, opts)
        return json.loads(result_to_json(result))
    finally:
        await form.close()
        tmp_path.unlink(missing_ok=True)


async def _own_job(job_id: int, current_user: User) -> AutoTagJob:
    job = await jobs.get_job(job_id)
    if not job or job.owner_id != current_user.id:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/estimate")
async def estimate_auto_tag_job(mode: str = Query("lightly_tagged"), current_user: User = Depends(get_current_user)):
    return await jobs.estimate(mode, owner_id=current_user.id)


@router.post("/jobs")
async def create_auto_tag_job(body: JobCreateBody, current_user: User = Depends(get_current_user)):
    try:
        job = await jobs.create_job(
            mode=body.mode,
            dry_run=body.dryRun,
            post_ids=body.postIds,
            overrides=body.settings,
            owner_id=current_user.id,
        )
        return job.to_dict()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/jobs/current")
async def current_auto_tag_job(current_user: User = Depends(get_current_user)):
    # The queued slot is one shared, instance-wide hardware resource (see
    # active_task_running in ai/jobs.py), so this deliberately
    # reflects whichever job is active regardless of owner - every user needs
    # to see "the GPU is busy" to make sense of their own 409s. Only counts/
    # mode are exposed here, never per-post tag content, so this doesn't leak
    # another user's library.
    job = await jobs.current_job()
    return job.to_dict() if job else None


@router.get("/jobs/{job_id}")
async def get_auto_tag_job(job_id: int, current_user: User = Depends(get_current_user)):
    return (await _own_job(job_id, current_user)).to_dict()


@router.get("/jobs/{job_id}/suggestions")
async def get_auto_tag_suggestions(
    job_id: int, page: int = 1, limit: int = 100, current_user: User = Depends(get_current_user)
):
    await _own_job(job_id, current_user)
    async with async_session() as db:
        result = await db.execute(
            select(AutoTagSuggestion)
            .where(AutoTagSuggestion.job_id == job_id)
            .order_by(AutoTagSuggestion.id)
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return [row.to_dict() for row in result.scalars().all()]


@router.post("/jobs/{job_id}/cancel")
async def cancel_auto_tag_job(job_id: int, current_user: User = Depends(get_current_user)):
    await _own_job(job_id, current_user)
    try:
        return await jobs.cancel_job(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/jobs/{job_id}/apply")
async def apply_auto_tag_job_suggestions(job_id: int, current_user: User = Depends(get_current_user)):
    await _own_job(job_id, current_user)
    try:
        return await jobs.apply_job_suggestions(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Job not found")
