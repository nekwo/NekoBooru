"""A server that has another address now: this one saying so, whoever asks it, and others that tell this one's list."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin
from ...boorus import read_server_address
from ...core import address_asked, get_db
from ...models import User
from .. import moved
from ..directory import list_settings
from ..posts import API_VERSION
from .directory import Application, count_message
from .public import limit_searches, not_found

router = APIRouter(prefix="/api", tags=["publishing"])


class MovedRequest(BaseModel):
    before: str | None = Field(alias="from", max_length=2000)  # None: it did not move after all


@router.get(f"/public/v{API_VERSION}/moved", dependencies=[Depends(limit_searches)])
async def get_notice(to: str = Query(min_length=1, max_length=300)):
    """That this server moved, signed for whoever asks and calls itself ``to``."""
    signed = await asyncio.to_thread(moved.notice, to)
    if signed is None:
        raise not_found()
    return signed


@router.post(f"/public/v{API_VERSION}/directory/moves", dependencies=[Depends(count_message)])
async def receive_move(message: Application):
    await moved.hear_that_one_moved(message.model_dump(), list_settings()["address"])
    return {"ok": True}


@router.get("/admin/moved")
async def get_moved(admin: User = Depends(get_current_admin)):
    return moved.where_it_was()


@router.put("/admin/moved")
async def put_moved(
    wanted: MovedRequest, request: Request, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    before = read_server_address(wanted.before) if wanted.before else None
    return await moved.say_it_moved(db, admin, before, read_server_address(address_asked(request)))
