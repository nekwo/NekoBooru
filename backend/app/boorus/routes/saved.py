"""The boorus an account added, and what they show, asked through our own server."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import booru_search_allowed, for_signed_in_user, refuse_boorus, require_booru_search
from ...core import AttemptLimit, count_request, get_db
from ...models import HIDE_PATTERN, User
from .. import saved
from ..other_answers import MOST_PAGES, MOST_POSTS
from ..relay import relay_file

router = APIRouter(prefix="/api/boorus", tags=["boorus"])

# Requests that name an address, for each account: nobody is to search the internet through this server.
_ADDRESSES = AttemptLimit(30, forget_every=4)


class AddressRequest(BaseModel):
    address: str = Field(max_length=2000)


class OrderRequest(BaseModel):
    ids: list[int] = Field(max_length=1000)


async def _may_name_addresses(user: User = Depends(require_booru_search)) -> User:
    count_request(_ADDRESSES, user.id)
    return user


async def saved_booru(booru_id: int, request: Request) -> tuple[User, saved.Saved]:
    """The booru of whoever is asking, in one trip to the database: a page of thumbnails asks a hundred times."""

    def find(db, user: User) -> tuple[User, saved.Saved]:
        if not booru_search_allowed(user):
            refuse_boorus(user)
        return user, saved.read_saved(db, user, booru_id)

    return await for_signed_in_user(request, find)


@router.get("")
async def list_boorus(user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)):
    return {"boorus": await saved.saved_boorus(db, user)}


@router.post("")
async def add_booru(request: AddressRequest, user: User = Depends(_may_name_addresses)):
    return await saved.add_booru(user, request.address)


@router.post("/preview")
async def preview_booru(request: AddressRequest, user: User = Depends(_may_name_addresses)):
    """What would be added. Changes nothing, here or there."""
    return await saved.preview_booru(user, request.address)


@router.get("/previews/{preview_id}/{file}")
async def get_sample(preview_id: str, file: str, user: User = Depends(require_booru_search)):
    return await relay_file(user.id, saved.place_of_sample(user, preview_id, file), "thumbs", file, None)


@router.put("/order")
async def order_boorus(
    request: OrderRequest, user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)
):
    await saved.put_in_order(db, user, request.ids)
    return {"boorus": await saved.saved_boorus(db, user)}


@router.delete("/{booru_id:int}")
async def remove_booru(booru_id: int, user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)):
    await saved.remove_saved(db, user, booru_id)
    return {"ok": True}


@router.get("/{booru_id:int}/posts")
async def list_posts(
    q: str = Query("", max_length=1000),
    hide: str = Query("", pattern=HIDE_PATTERN),
    page: int = Query(1, ge=1, le=MOST_PAGES),
    limit: int = Query(42, ge=1, le=MOST_POSTS),
    sort: str = "date",
    order: str = "desc",
    asked: tuple[User, saved.Saved] = Depends(saved_booru),
):
    return await saved.posts_of(asked[1], q, page, limit, sort, order, hide)


@router.get("/{booru_id:int}/posts/{post_id:int}")
async def get_post(post_id: int, asked: tuple[User, saved.Saved] = Depends(saved_booru)):
    return await saved.post_of(asked[1], post_id)


@router.get("/{booru_id:int}/tags")
async def suggest_tags(q: str = Query("", max_length=200), asked: tuple[User, saved.Saved] = Depends(saved_booru)):
    return await saved.tags_of(asked[1], q)


@router.get("/{booru_id:int}/media/{kind}/{file}")
async def get_file(
    kind: str,
    file: str,
    byte_range: str | None = Header(default=None, alias="Range"),
    asked: tuple[User, saved.Saved] = Depends(saved_booru),
):
    """A thumbnail or original, relayed; Range passes through for video."""
    user, booru = asked
    return await relay_file(user.id, booru.place, kind, file, byte_range)
