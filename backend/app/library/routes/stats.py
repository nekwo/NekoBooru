"""The Stats page: a library in numbers."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_user
from ...core import get_db
from ...models import User
from ..stats import dashboard

router = APIRouter(prefix="/api", tags=["stats"])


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
async def get_dashboard(
    user: User = Depends(_stats_user),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rich library statistics for the dashboard view - this user's own library plus
    whatever's shared with them, or (admin-only, via ``userId``) another user's numbers."""
    return await dashboard(db, user, current_user)
