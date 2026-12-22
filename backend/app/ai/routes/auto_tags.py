"""The auto-tagging API for this server's own accounts: settings, models, secrets and bulk jobs."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ...accounts import get_current_admin, get_current_user, hide_server_paths
from ...models import AutoTagJob, User
from ...boorus import delete_gelbooru_credentials, save_gelbooru_credentials
from .. import jobs
from ..auto_tagger import (
    cancel_model_download,
    delete_model_cache,
    delete_huggingface_token,
    delete_tagger_worker_token,
    download_all_model_ids,
    load_options,
    current_download_job,
    model_registry_payload,
    current_model_load_job,
    model_statuses,
    save_huggingface_token,
    save_options,
    save_tagger_worker_token,
    start_model_load,
    start_model_download,
    status as tagger_status,
    unload_model,
)
from . import worker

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
        # Waits for the tagging run that is using the models.
        return await asyncio.to_thread(unload_model, model_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/models/{model_id}")
async def delete_one_auto_tag_model(model_id: str, current_user: User = Depends(get_current_admin)):
    try:
        return await asyncio.to_thread(delete_model_cache, model_id)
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
    return await asyncio.to_thread(tagger_status)


@router.delete("/huggingface-token")
async def delete_huggingface_token_endpoint(current_user: User = Depends(get_current_admin)):
    delete_huggingface_token()
    return await asyncio.to_thread(tagger_status)


@router.put("/gelbooru-credentials")
async def put_gelbooru_credentials(body: GelbooruCredentialsBody, current_user: User = Depends(get_current_admin)):
    try:
        save_gelbooru_credentials(body.userId, body.apiKey)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return await asyncio.to_thread(tagger_status)


@router.delete("/gelbooru-credentials")
async def delete_gelbooru_credentials_endpoint(current_user: User = Depends(get_current_admin)):
    delete_gelbooru_credentials()
    return await asyncio.to_thread(tagger_status)


@router.put("/worker-token")
async def put_worker_token(body: WorkerTokenBody, current_user: User = Depends(get_current_admin)):
    try:
        save_tagger_worker_token(body.token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return await asyncio.to_thread(tagger_status)


@router.delete("/worker-token")
async def delete_worker_token_endpoint(current_user: User = Depends(get_current_admin)):
    delete_tagger_worker_token()
    return await asyncio.to_thread(tagger_status)


router.include_router(worker.router)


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
    job = await jobs.current_job(current_user.id)
    return job.to_dict() if job else None


@router.get("/jobs/{job_id}")
async def get_auto_tag_job(job_id: int, current_user: User = Depends(get_current_user)):
    return (await _own_job(job_id, current_user)).to_dict()


@router.get("/jobs/{job_id}/suggestions")
async def get_auto_tag_suggestions(
    job_id: int, page: int = 1, limit: int = 100, current_user: User = Depends(get_current_user)
):
    await _own_job(job_id, current_user)
    return await jobs.job_suggestions(job_id, page=page, limit=limit)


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
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
