"""Application update endpoints."""
import asyncio
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin, get_current_user, record_admin_action
from ...core import get_db, refuse_when_managed
from ...models import User
from .. import app_updates

router = APIRouter(prefix="/api/updates", tags=["updates"])


class UpdateSettingsRequest(BaseModel):
    owner: str = app_updates.DEFAULT_OWNER
    repo: str = app_updates.DEFAULT_REPO
    channel: str = "stable"
    autoCheck: bool = True
    autoDownload: bool = False
    includePrereleases: bool = False


@router.get("/status")
async def get_update_status(auto: bool = False, current_user: User = Depends(get_current_user)):
    # An auto check calls GitHub (up to 12 s) and saves the result: admins only,
    # and off the event loop.
    return await asyncio.to_thread(app_updates.status, auto_check=auto and current_user.is_admin)


@router.put("/settings")
async def put_update_settings(
    request: UpdateSettingsRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    refuse_when_managed("update itself")
    before, answer = app_updates.load_settings(), app_updates.save_settings(request.model_dump())
    after = answer["settings"]
    if any(after[key] != before[key] for key in UpdateSettingsRequest.model_fields):
        checks = "on" if after["autoCheck"] else "off"
        about = f"{after['channel']} releases of {after['owner']}/{after['repo']}, automatic checks {checks}"
        record_admin_action(db, current_user, "app_updates_set", about)
    return answer


@router.post("/check")
async def check_updates(current_user: User = Depends(get_current_admin)):
    refuse_when_managed("update itself")
    return await asyncio.to_thread(app_updates.check_now)
