"""Reporting a post, and what the admins do about posts and files that should not be here."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import Refusal, get_current_admin, get_current_user
from ...core import AttemptLimit, get_db, take_turn
from ...media import content_type
from ...models import User
from ..blocked_files import blocked_files, unblock_file
from ..reports import AlreadyReported, dismiss_report, open_reports, report_post, reported_file
from ..take_down import take_down
from .access import visible_post

router = APIRouter(prefix="/api", tags=["moderation"])
admin_router = APIRouter(prefix="/admin", dependencies=[Depends(get_current_admin)])

# Every report counts, also a good one: this is against flooding the admins.
_REPORTS = AttemptLimit(20, forget_every=10 * 60)


class ReportRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class RemoveRequest(BaseModel):
    block: bool = False
    everywhere: bool = False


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
async def get_reported_file(report_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    stored = await reported_file(db, report_id)
    # Not kept by the browser: once the report is closed, the admin may not see it any more.
    answer = stored and await stored.answer(
        request, content_type(stored.extension), {"cache-control": "private, no-store"}
    )
    if answer is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return answer


@admin_router.post("/reports/{report_id}/dismiss")
async def dismiss(report_id: int, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    if not await dismiss_report(db, admin, report_id):
        raise HTTPException(status_code=404, detail="Report not found")
    return {"ok": True}


@admin_router.post("/posts/{post_id}/remove")
async def remove_post(
    post_id: int, request: RemoveRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    """Take a post you can see, or that is reported, off the server for good."""
    done = await take_down(db, admin, post_id, block=request.block, everywhere=request.everywhere)
    if done is None:
        raise HTTPException(status_code=404, detail="Post not found")
    return done


@admin_router.get("/blocked-files")
async def list_blocked_files(db: AsyncSession = Depends(get_db)):
    return await blocked_files(db)


@admin_router.delete("/blocked-files/{sha256}")
async def allow_file_again(sha256: str, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    if not await unblock_file(db, admin, sha256):
        raise HTTPException(status_code=404, detail="This file is not blocked")
    return {"ok": True}


router.include_router(admin_router)
