"""Publishing a library: the admin's switch, and each owner's choices."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import (
    Refusal,
    allow_publishing,
    get_current_admin,
    get_current_user,
    in_visitor_session,
    publishing_allowed,
)
from ...core import get_db
from ...models import PublishedBooru, User
from ..boorus import BooruForm, Published, booru_settings, fill_in, library_to_publish, remove_booru, save_booru
from ..posts import MOST_PAGES, own_addresses, posts_page

router = APIRouter(prefix="/api", tags=["publishing"])

Library = Literal["mine", "server"]


class PublishingRequest(BaseModel):
    enabled: bool


@router.get("/admin/publishing")
async def get_publishing(admin: User = Depends(get_current_admin)):
    return {"enabled": publishing_allowed()}


@router.put("/admin/publishing")
async def put_publishing(
    request: PublishingRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    await allow_publishing(db, admin, request.enabled)
    return {"enabled": publishing_allowed()}


@router.get("/publishing/booru")
async def get_booru(
    library: Library = "mine", user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    published = await library_to_publish(db, user, library)
    return await booru_settings(db, published) if published else None


@router.put("/publishing/booru")
async def put_booru(
    form: BooruForm,
    library: Library = "mine",
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await save_booru(db, user, await may_publish(db, user, library), form)


@router.delete("/publishing/booru")
async def delete_booru(
    library: Library = "mine", user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    published = await library_to_publish(db, user, library)
    if published:
        await remove_booru(db, user, published)
    return {"ok": True}


@router.post("/publishing/booru/preview")
async def preview_booru(
    form: BooruForm,
    library: Library = "mine",
    page: int = Query(1, ge=1, le=MOST_PAGES),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """What visitors would see. With nothing chosen that is nothing, which is no error here."""
    booru = PublishedBooru(owner_id=(await may_publish(db, user, library)).owner_id)
    await fill_in(db, booru, form)
    return await in_visitor_session(lambda db: posts_page(db, booru, own_addresses, page=page))


async def may_publish(db: AsyncSession, user: User, library: Library) -> Published:
    published = await library_to_publish(db, user, library)
    if not publishing_allowed():
        raise Refusal(403, "publishing_off", "Publishing is turned off on this server. An admin can turn it on.")
    if published is None:
        raise Refusal(409, "no_server_library", "This server has no server library.")
    return published
