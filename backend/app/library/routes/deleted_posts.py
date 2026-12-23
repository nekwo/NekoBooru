"""How long deleted posts keep their file, and removing one's own for good."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin, get_current_user
from ...core import get_db
from ...models import User
from ..deleted_posts import keep_for, kept_days, remove_own, what_would_go

router = APIRouter(prefix="/api", tags=["account"])
admin_router = APIRouter(prefix="/admin/deleted-posts", dependencies=[Depends(get_current_admin)])

_MOST_DAYS = 3650


class DeletedPostsRequest(BaseModel):
    days: int | None = Field(ge=1, le=_MOST_DAYS)


@admin_router.get("")
async def get_deleted_posts():
    return {"days": kept_days()}


@admin_router.put("")
async def put_deleted_posts(
    request: DeletedPostsRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    """After so many days a deleted post loses its file and cannot be restored; null: never."""
    await keep_for(db, admin, request.days)
    return {"days": kept_days()}


@admin_router.get("/preview")
async def preview_deleted_posts(days: int = Query(ge=1, le=_MOST_DAYS), db: AsyncSession = Depends(get_db)):
    return await what_would_go(db, days)


@router.post("/account/deleted-posts/remove")
async def remove_own_deleted_posts(current_user: User = Depends(get_current_user)):
    """Remove the files of posts you added, once deleted: in the server library only by you. They cannot be restored after that."""
    return await remove_own(current_user)


router.include_router(admin_router)
