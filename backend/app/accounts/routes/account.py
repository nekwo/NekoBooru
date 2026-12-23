"""What people ask about their own account."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...models import User
from ..current_user import get_current_user
from ..storage import storage_of_deleted, storage_used

router = APIRouter(prefix="/api/account", tags=["account"])


@router.get("/storage")
async def get_storage(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """``deleted``: the part of ``used`` that posts take which are deleted, but still have their file."""
    return {
        "used": await storage_used(db, current_user.id),
        "limit": current_user.storage_limit,
        "deleted": await storage_of_deleted(db, current_user.id),
    }
