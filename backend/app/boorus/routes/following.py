"""Following a search on a saved booru, and what is new in all of them."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import require_booru_search
from ...core import get_db
from ...models import User
from ..following import follow, follows_of, mark_seen, new_posts, stop_following

router = APIRouter(prefix="/api/boorus", tags=["boorus"])


class FollowRequest(BaseModel):
    booruId: int
    q: str = Field(default="", max_length=1000)


class SeenRequest(BaseModel):
    followId: int | None = None


@router.get("/follows")
async def list_follows(user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)):
    return {"follows": await follows_of(db, user)}


@router.post("/follows")
async def add_follow(request: FollowRequest, user: User = Depends(require_booru_search)):
    return await follow(user, request.booruId, request.q)


@router.delete("/follows/{follow_id}")
async def remove_follow(follow_id: int, user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)):
    if not await stop_following(db, user, follow_id):
        raise HTTPException(status_code=404, detail="Not found")
    return {"ok": True}


@router.get("/new")
async def list_new(
    page: int = Query(1, ge=1, le=1000),
    limit: int = Query(42, ge=1, le=100),
    user: User = Depends(require_booru_search),
    db: AsyncSession = Depends(get_db),
):
    return await new_posts(db, user, page, limit)


@router.post("/new/seen")
async def see_new(
    request: SeenRequest, user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)
):
    await mark_seen(db, user, request.followId)
    return {"ok": True}
