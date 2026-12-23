"""The auto-tagging API for this server's own accounts: settings, models, secrets and bulk jobs."""
import asyncio
import re
import textwrap
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin, get_current_user, hide_server_paths, record_admin_action, require_ai
from ...core import SettingsManager, get_db, settings as server_settings
from ...models import AutoTagJob, User
from ...boorus import delete_gelbooru_credentials, save_gelbooru_credentials
from .. import jobs, runtime_installer
from ..auto_tagger import (
    MIRRORED_MODEL_FLAGS,
    MODEL_FLAGS,
    AutoTagOptions,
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
async def put_auto_tag_settings(
    body: AutoTagSettingsBody, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    before = load_options()
    after = save_options(body.settings)
    if changed := _changed_in_words(before, after):
        record_admin_action(db, admin, "ai_settings_changed", changed)
        await db.commit()
    return after.__dict__


def _changed_in_words(before: AutoTagOptions, after: AutoTagOptions) -> str:
    """Which settings are different, without their values: an address or a prompt is not for the log."""
    names = {flag["key"]: flag["name"] for flag in MODEL_FLAGS}
    words = []
    for key, value in after.__dict__.items():
        if key in MIRRORED_MODEL_FLAGS or value == getattr(before, key):
            continue
        name = names.get(key) or re.sub("([A-Z])", r" \1", key).lower()
        words.append(f"{name} {'on' if value else 'off'}" if isinstance(value, bool) else name)
    return textwrap.shorten(", ".join(words), 255, placeholder=" and more")


@router.get("/registry")
async def get_auto_tag_registry(current_user: User = Depends(get_current_user)):
    # Static model metadata: cheap, unlike /status, so every view can load it first.
    return model_registry_payload()


@router.get("/status")
async def get_auto_tag_status(current_user: User = Depends(get_current_user)):
    # Looks through the model folders, and asks a remote worker if there is one.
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
    answer = {"models": await asyncio.to_thread(model_statuses), "downloadJob": current_download_job()}
    return hide_server_paths(answer, current_user)


@router.post("/models/{model_id}/download")
async def download_one_auto_tag_model(
    model_id: str, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    try:
        return await _download(db, admin, [model_id])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/models/download-all")
async def download_all_auto_tag_models(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    try:
        return await _download(db, admin, download_all_model_ids())
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


async def _download(db: AsyncSession, admin: User, model_ids: list[str]) -> dict:
    before = runtime_installer.current_job() or {}
    # Reads the model cache, and for a GGUF model runs a process to look for llama.cpp.
    answer = await asyncio.to_thread(start_model_download, model_ids)
    install = answer.get("runtimeInstallJob") or {}
    if install.get("status") == "queued" and install["id"] != before.get("id"):  # not one that runs already
        record_admin_action(db, admin, "ai_packages_install_started", "llama.cpp")
        await db.commit()
    return answer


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
async def delete_one_auto_tag_model(
    model_id: str, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    try:
        answer = await asyncio.to_thread(delete_model_cache, model_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if answer["deleted"]:
        record_admin_action(db, admin, "ai_model_deleted", answer["model"])
        await db.commit()
    return answer


async def _change_secret(db: AsyncSession, admin: User, action: str, change: Callable[[], None]) -> dict:
    """Do and log it, and answer the new status. The log says that there was a change, not to what."""
    try:
        change()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    record_admin_action(db, admin, action)
    await db.commit()
    return await asyncio.to_thread(tagger_status)


@router.put("/huggingface-token")
async def put_huggingface_token(
    body: HuggingFaceTokenBody, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    return await _change_secret(db, admin, "huggingface_token_set", lambda: save_huggingface_token(body.token))


@router.delete("/huggingface-token")
async def delete_huggingface_token_endpoint(
    admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    if not _saved().get_huggingface_token():
        return await asyncio.to_thread(tagger_status)
    return await _change_secret(db, admin, "huggingface_token_removed", delete_huggingface_token)


@router.put("/gelbooru-credentials")
async def put_gelbooru_credentials(
    body: GelbooruCredentialsBody, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    return await _change_secret(
        db, admin, "gelbooru_key_set", lambda: save_gelbooru_credentials(body.userId, body.apiKey)
    )


@router.delete("/gelbooru-credentials")
async def delete_gelbooru_credentials_endpoint(
    admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    if not any(_saved().get_gelbooru_credentials()):
        return await asyncio.to_thread(tagger_status)
    return await _change_secret(db, admin, "gelbooru_key_removed", delete_gelbooru_credentials)


@router.put("/worker-token")
async def put_worker_token(
    body: WorkerTokenBody, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    return await _change_secret(db, admin, "worker_token_set", lambda: save_tagger_worker_token(body.token))


@router.delete("/worker-token")
async def delete_worker_token_endpoint(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    if not _saved().get_tagger_worker_token():
        return await asyncio.to_thread(tagger_status)
    return await _change_secret(db, admin, "worker_token_removed", delete_tagger_worker_token)


def _saved() -> SettingsManager:
    """What is stored here, without what the environment sets."""
    return SettingsManager(server_settings.config_file)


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
async def create_auto_tag_job(body: JobCreateBody, current_user: User = Depends(require_ai)):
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
