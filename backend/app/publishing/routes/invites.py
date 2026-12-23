"""Invites: the admin's switch, and making and taking back one's own."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import Refusal, allow_invites, get_current_admin, get_current_user, invites_allowed
from ...core import address_asked, get_db
from ...models import User
from ..boorus import Published, library_to_publish
from ..invites import invites_of, make_invite, take_back
from .owner import Library

router = APIRouter(prefix="/api", tags=["publishing"])


class InvitesRequest(BaseModel):
    enabled: bool


class InviteRequest(BaseModel):
    label: str = Field(default="", max_length=100)
    days: int | None = Field(default=7, ge=1, le=365)


@router.get("/admin/invites")
async def get_invites_switch(admin: User = Depends(get_current_admin)):
    return {"enabled": invites_allowed()}


@router.put("/admin/invites")
async def put_invites_switch(
    request: InvitesRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    await allow_invites(db, admin, request.enabled)
    return {"enabled": invites_allowed()}


async def _library(
    library: Library = "mine", user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> Published:
    published = await library_to_publish(db, user, library)
    if published is None:
        raise Refusal(409, "no_server_library", "This server has no server library.")
    return published


@router.get("/publishing/invites")
async def list_invites(library: Published = Depends(_library), db: AsyncSession = Depends(get_db)):
    return {"invites": await invites_of(db, library)}


@router.post("/publishing/invites")
async def create_invite(
    invite: InviteRequest,
    request: Request,
    library: Published = Depends(_library),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await make_invite(db, user, library, invite.label, invite.days, address_asked(request))


@router.delete("/publishing/invites/{invite_id}")
async def delete_invite(
    invite_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Also while invites are turned off: what was given can always be taken back."""
    if not await take_back(db, user, invite_id):
        raise HTTPException(status_code=404, detail="Invite not found")
    return {"ok": True}
