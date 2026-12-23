"""Installing the optional AI packages from the Settings page."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin, record_admin_action
from ...core import get_db, refuse_when_managed
from ...models import User
from .. import runtime_installer

router = APIRouter(prefix="/api/runtime/ai", tags=["runtime"])


class AiRuntimeInstallRequest(BaseModel):
    profile: str = "auto"
    force: bool = False


@router.get("/profiles")
async def get_ai_runtime_profiles(current_user: User = Depends(get_current_admin)):
    return runtime_installer.profiles()


@router.post("/install")
async def install_ai_runtime(
    body: AiRuntimeInstallRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    refuse_when_managed("install AI packages")
    before = runtime_installer.current_job() or {}
    try:
        job = runtime_installer.start_install(body.profile, force=body.force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if job["status"] == "queued" and job["id"] != before.get("id"):  # not one that runs already, or nothing to do
        record_admin_action(db, admin, "ai_packages_install_started", runtime_installer.DEFAULT_PROFILES[body.profile]["label"])
        await db.commit()
    return job


@router.get("/install-job")
async def get_ai_runtime_install_job(current_user: User = Depends(get_current_admin)):
    return runtime_installer.current_job()


@router.post("/cancel-install")
async def cancel_ai_runtime_install(current_user: User = Depends(get_current_admin)):
    return runtime_installer.cancel_install()
