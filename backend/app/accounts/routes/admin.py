"""What only admins may ask of the accounts here."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...models import User
from ..admin_log import read_admin_log
from ..current_user import get_current_admin
from ..hosting import choose_for_others, for_others, in_use

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(get_current_admin)])


@router.get("/log")
async def get_admin_log(before: int | None = None, db: AsyncSession = Depends(get_db)):
    return await read_admin_log(db, before)


class HostingRequest(BaseModel):
    forOthers: bool


@router.get("/hosting")
async def get_hosting(db: AsyncSession = Depends(get_db)):
    """Whether other people use this server, and what says so without anybody having chosen it."""
    return {"forOthers": await db.run_sync(for_others), "inUse": await db.run_sync(in_use)}


@router.put("/hosting")
async def set_hosting(
    payload: HostingRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    await choose_for_others(db, admin, payload.forOthers)
    return await get_hosting(db)
