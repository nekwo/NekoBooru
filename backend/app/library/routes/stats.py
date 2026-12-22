"""Counts and sizes of a library: the Stats page and the settings numbers."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_user, visible_owner_ids
from ...core import get_db
from ...models import Post, User
from ..stats import dashboard, database_size, format_size, post_totals, tag_and_pool_counts

router = APIRouter(prefix="/api", tags=["stats"])


class StatsResponse(BaseModel):
    total_files: int
    images: int
    gifs: int
    videos: int
    total_size: int
    total_size_formatted: str
    oldest_post: Optional[str] = None
    newest_post: Optional[str] = None
    database_size: int
    database_size_formatted: str


async def _stats_user(
    userId: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Which user's stats to compute - self by default, or (admin-only) another user via ?userId=.

    Non-admins always get their own; passing someone else's id without
    admin rights is a 403, not a silent fallback.
    """
    if userId is None or userId == current_user.id:
        return current_user
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin only")
    target = (await db.execute(select(User).where(User.id == userId))).scalars().first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    return target


@router.get("/settings/dashboard")
async def get_dashboard(user: User = Depends(_stats_user), db: AsyncSession = Depends(get_db)):
    """Rich library statistics for the dashboard view - this user's own library plus
    whatever's shared with them, or (admin-only, via ``userId``) another user's."""
    return await dashboard(db, user)


@router.get("/settings/stats")
async def get_library_stats(user: User = Depends(_stats_user), db: AsyncSession = Depends(get_db)):
    """The stored files' statistics, deleted posts included, for the same libraries as the dashboard."""
    totals = await post_totals(db, Post.owner_id.in_(await visible_owner_ids(db, user)))
    db_size = database_size()
    return StatsResponse(
        total_files=totals.posts,
        images=totals.images,
        gifs=totals.gifs,
        videos=totals.videos,
        total_size=totals.size,
        total_size_formatted=format_size(totals.size),
        oldest_post=totals.oldest.isoformat() if totals.oldest else None,
        newest_post=totals.newest.isoformat() if totals.newest else None,
        database_size=db_size,
        database_size_formatted=format_size(db_size),
    )


@router.get("/stats")
async def get_stats(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """How many posts (deleted ones included), tags and pools this user can see."""
    owner_ids = await visible_owner_ids(db, current_user)
    totals = await post_totals(db, Post.owner_id.in_(owner_ids))
    return {"posts": totals.posts, **await tag_and_pool_counts(db, owner_ids)}
