"""The admin's choice of the library everybody on this server sees."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...models import User
from ..current_user import get_current_admin
from ..refusals import Refusal
from ..server_library import (
    CannotBeServerLibrary,
    choose_server_library,
    posts_that_would_show,
    server_library_settings,
)

router = APIRouter(prefix="/api/admin/server-library", tags=["admin"], dependencies=[Depends(get_current_admin)])


class ServerLibraryRequest(BaseModel):
    name: str | None
    everyoneShares: bool = False
    removeMetadata: bool = True


def _unknown_account(exc: CannotBeServerLibrary) -> Refusal:
    return Refusal(404, "unknown_account", str(exc))


@router.get("")
async def get_server_library(db: AsyncSession = Depends(get_db)):
    return await server_library_settings(db)


@router.put("")
async def put_server_library(
    request: ServerLibraryRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    try:
        return await choose_server_library(
            db, admin, request.name, everyone_shares=request.everyoneShares, remove_metadata=request.removeMetadata
        )
    except CannotBeServerLibrary as exc:
        raise _unknown_account(exc) from exc


@router.get("/preview")
async def preview_server_library(name: str, db: AsyncSession = Depends(get_db)):
    """What becomes visible to everybody, to be told before it is saved."""
    try:
        return {"posts": await posts_that_would_show(db, name)}
    except CannotBeServerLibrary as exc:
        raise _unknown_account(exc) from exc
