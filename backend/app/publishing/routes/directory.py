"""The list of boorus this server keeps: asking for a place on another's, taking applications, deciding, and finding."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin, get_current_user, require_booru_search
from ...boorus import listed_boorus, read_server_address
from ...core import AttemptLimit, address_asked, count_request, get_db, visitor_network
from ...models import User
from .. import directory
from ..posts import API_VERSION
from .owner import Library, may_publish
from .public import limit_searches

router = APIRouter(prefix="/api", tags=["publishing"])

# Each application, or word that a server moved, has this one ask up to two things of an address that a stranger names.
_APPLICATIONS = AttemptLimit(10, forget_every=360)
_ALL_APPLICATIONS = AttemptLimit(100, forget_every=36)
_SENT = AttemptLimit(10, forget_every=60)


class ApplyRequest(BaseModel):
    server: str = Field(max_length=2000)
    note: str = Field(default="", max_length=directory.MOST_NOTE)
    library: Library = "mine"


class Application(BaseModel):
    message: str = Field(max_length=5000)
    signature: str = Field(max_length=200)
    publicKey: str = Field(max_length=64)


class TakingRequest(BaseModel):
    taking: bool


class DecisionRequest(BaseModel):
    state: Literal["listed", "refused", "removed"]
    adult: bool | None = None  # the mark; left out, it stays as it is


@router.get(f"/public/v{API_VERSION}/directory", dependencies=[Depends(limit_searches)])
async def get_directory(db: AsyncSession = Depends(get_db)):
    return {"boorus": await db.run_sync(listed_boorus)}


async def count_message(request: Request) -> None:
    count_request(_APPLICATIONS, visitor_network(request))
    count_request(_ALL_APPLICATIONS, None)


@router.post(f"/public/v{API_VERSION}/directory/applications", dependencies=[Depends(count_message)])
async def receive_application(application: Application):
    await directory.receive(application.model_dump())
    return {"ok": True}


@router.post("/publishing/applications")
async def apply(
    wanted: ApplyRequest, request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    library = await may_publish(db, user, wanted.library)
    count_request(_SENT, user.id)
    own_address = read_server_address(address_asked(request))
    await directory.apply(library, read_server_address(wanted.server), wanted.note, own_address)
    return {"ok": True}


@router.get("/boorus/find")
async def find(request: Request, user: User = Depends(require_booru_search)):
    return await directory.find(user, read_server_address(address_asked(request)))


@router.get("/admin/directory")
async def get_list_settings(admin: User = Depends(get_current_admin)):
    return directory.list_settings()


@router.put("/admin/directory")
async def put_list_settings(
    wanted: TakingRequest,
    request: Request,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    return await directory.take_applications(db, admin, wanted.taking, read_server_address(address_asked(request)))


@router.get("/admin/directory/entries")
async def list_entries(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    return await directory.entries(db)


@router.post("/admin/directory/entries/{entry_id}")
async def decide_on_entry(
    entry_id: int, decision: DecisionRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    entry = await directory.decide(db, admin, entry_id, decision.state, decision.adult)
    if entry is None:
        raise HTTPException(status_code=404, detail="Not found")
    return entry
