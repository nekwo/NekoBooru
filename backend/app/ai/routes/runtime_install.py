"""Installing the optional AI packages from the Settings page."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ...accounts import get_current_admin, get_current_user
from ...models import User
from .. import runtime_installer

router = APIRouter(prefix="/api/runtime/ai", tags=["runtime"])


class AiRuntimeInstallRequest(BaseModel):
    profile: str = "auto"
    force: bool = False


@router.get("/profiles")
async def get_ai_runtime_profiles(current_user: User = Depends(get_current_user)):
    return runtime_installer.profiles()


@router.post("/install")
async def install_ai_runtime(body: AiRuntimeInstallRequest, current_user: User = Depends(get_current_admin)):
    try:
        return runtime_installer.start_install(body.profile, force=body.force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/install-job")
async def get_ai_runtime_install_job(current_user: User = Depends(get_current_user)):
    return runtime_installer.current_job()


@router.post("/cancel-install")
async def cancel_ai_runtime_install(current_user: User = Depends(get_current_admin)):
    return runtime_installer.cancel_install()
