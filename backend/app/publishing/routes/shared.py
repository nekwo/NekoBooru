"""The public API's other half: a whole library, for whoever was invited to it and says so with every request.

The answers are those of a published booru. No cache on the way may keep them.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import in_lookup_session, in_visitor_session
from ...core import AttemptLimit, count_request, get_db, visitor_network
from ...models import HIDE_PATTERN
from ..invites import Shown, read_shown, redeem
from ..posts import API_VERSION, MOST_PAGES, about, one_post, public_addresses, suggestions
from .public import not_found, search, send_file

router = APIRouter(prefix=f"/api/public/v{API_VERSION}", tags=["public"])

# As for a visitor, for each invite: whoever asks for one may be a whole server.
_SEARCHES = AttemptLimit(120, forget_every=0.5)
_PICTURES = AttemptLimit(1500, forget_every=0.1)
# For each address: codes tried, and requests with a token that opens nothing.
_REFUSED = AttemptLimit(60, forget_every=2)

_KEEP_YOURSELF = "private, max-age=300"


class RedeemRequest(BaseModel):
    code: str = Field(max_length=200)


@router.post("/invites/redeem")
async def redeem_invite(request: RedeemRequest, visitor: Request, db: AsyncSession = Depends(get_db)):
    """The same answer for a code that never was, was used, or is over."""
    count_request(_REFUSED, visitor_network(visitor))
    given = await redeem(db, request.code)
    if given is None:
        message = "This invite was used already, or is over."
        raise HTTPException(status_code=404, detail={"code": "invite_over", "message": message})
    return given


async def _shown(request: Request) -> Shown:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip() if scheme.lower() == "bearer" else ""
    shown = await in_lookup_session(lambda db: read_shown(db, token))
    if shown is None:
        count_request(_REFUSED, visitor_network(request))
        raise not_found()
    return shown


async def _searching(shown: Shown = Depends(_shown)) -> Shown:
    count_request(_SEARCHES, shown.grant_id)
    return shown


@router.get("/shared")
async def get_library(shown: Shown = Depends(_searching)):
    return await in_visitor_session(lambda db: about(db, shown.booru))


@router.get("/shared/posts")
async def list_posts(
    request: Request,
    q: str = Query("", max_length=1000),
    hide: str = Query("", pattern=HIDE_PATTERN),
    page: int = Query(1, ge=1, le=MOST_PAGES),
    limit: int = Query(42, ge=1, le=100),
    sort: str = "date",
    order: str = "desc",
    shown: Shown = Depends(_searching),
):
    return await in_visitor_session(lambda db: search(request, db, shown.booru, q, page, limit, sort, order, hide))


@router.get("/shared/posts/{post_id}")
async def get_post(post_id: int, shown: Shown = Depends(_searching)):
    post = await in_visitor_session(lambda db: one_post(db, shown.booru, post_id))
    if post is None:
        raise not_found()
    return post


@router.get("/shared/tags")
async def suggest_tags(q: str = Query("", max_length=200), shown: Shown = Depends(_searching)):
    return {"tags": await in_visitor_session(lambda db: suggestions(db, shown.booru, q))}


@router.get("/shared/media/{kind}/{file}")
async def get_file(kind: str, file: str, request: Request, shown: Shown = Depends(_shown)):
    count_request(_PICTURES, shown.grant_id)
    _booru, _sha256, answer = await send_file(lambda _db: shown.booru, kind, file, request, _KEEP_YOURSELF)
    return answer
