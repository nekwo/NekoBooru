"""Runtime diagnostics and restart endpoints."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException

from ...accounts import get_current_admin, get_current_user, hide_server_paths
from ...core import refuse_when_managed
from ...models import User
from ..restart import request_restart
from ..diagnostics import runtime_status


router = APIRouter(prefix="/api/runtime", tags=["runtime"])


@router.get("/status")
async def get_runtime_status(current_user: User = Depends(get_current_user)):
    # Spawns ffmpeg/ffprobe and probes the AI runtimes: keep it off the event loop.
    return hide_server_paths(await asyncio.to_thread(runtime_status), current_user)


@router.post("/restart")
async def restart_app(current_user: User = Depends(get_current_admin)):
    refuse_when_managed("restart itself")
    try:
        return request_restart()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
