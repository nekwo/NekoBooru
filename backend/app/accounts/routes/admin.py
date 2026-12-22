"""What only admins may ask of the accounts here."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ..admin_log import read_admin_log
from ..current_user import get_current_admin

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(get_current_admin)])


@router.get("/log")
async def get_admin_log(before: int | None = None, db: AsyncSession = Depends(get_db)):
    return await read_admin_log(db, before)
