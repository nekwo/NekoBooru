"""Runtime diagnostics and restart endpoints."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin, get_current_user, hide_server_paths, record_admin_action
from ...core import disk_status, get_db, refuse_when_managed
from ...models import User
from ..background_failures import background_failures
from ..restart import request_restart, restart_under_way
from ..diagnostics import runtime_status


router = APIRouter(prefix="/api/runtime", tags=["runtime"])


@router.get("/status")
async def get_runtime_status(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    # Spawns ffmpeg/ffprobe and probes the AI runtimes: keep it off the event loop.
    status = await asyncio.to_thread(runtime_status)
    if current_user.is_admin:
        status["backgroundFailures"] = await background_failures(db)
        status["disk"] = disk_status()
    return hide_server_paths(status, current_user)


@router.post("/restart")
async def restart_app(current_user: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    refuse_when_managed("restart itself")
    under_way = restart_under_way()
    try:
        answer = request_restart()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if not under_way:
        record_admin_action(db, current_user, "server_restart_started")
        await db.commit()  # now, while the next copy still loads: this one stops after that
    return answer
