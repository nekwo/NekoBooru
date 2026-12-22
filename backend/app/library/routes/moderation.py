"""Reporting a post, and what the admins do about it."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import Refusal, get_current_admin, get_current_user
from ...core import AttemptLimit, get_db, take_turn
from ...media import content_type
from ...models import User
from ..reports import AlreadyReported, dismiss_report, open_reports, report_post, reported_file
from .access import visible_post

router = APIRouter(prefix="/api", tags=["moderation"])
admin_router = APIRouter(prefix="/admin", dependencies=[Depends(get_current_admin)])

# Every report counts, also a good one: this is against flooding the admins.
_REPORTS = AttemptLimit(20, forget_every=10 * 60)


class ReportRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


@router.post("/posts/{post_id}/report")
async def report(
    post_id: int,
    request: ReportRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Tell the admins about a post somebody shares with you, once."""
    await take_turn((_REPORTS, current_user.id))
    post = await visible_post(db, current_user, post_id)
    if post.owner_id == current_user.id:
        raise Refusal(400, "own_post", "This post is your own.")
    try:
        await report_post(db, current_user, post_id, request.reason)
    except AlreadyReported as exc:
        raise Refusal(409, "already_reported", str(exc)) from exc
    return {"ok": True}


@admin_router.get("/reports")
async def list_reports(db: AsyncSession = Depends(get_db)):
    return await open_reports(db)


@admin_router.get("/reports/{report_id}/file")
async def get_reported_file(report_id: int, db: AsyncSession = Depends(get_db)):
    path = await reported_file(db, report_id)
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="Report not found")
    # Not kept by the browser: once the report is closed, the admin may not see it any more.
    return FileResponse(path, media_type=content_type(path.suffix), headers={"cache-control": "private, no-store"})


@admin_router.post("/reports/{report_id}/dismiss")
async def dismiss(report_id: int, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    if not await dismiss_report(db, admin, report_id):
        raise HTTPException(status_code=404, detail="Report not found")
    return {"ok": True}


router.include_router(admin_router)
