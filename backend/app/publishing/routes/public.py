"""The public API: what anybody may ask of the boorus of this server, without an account.

Nothing here looks at who is asking: a session or token sent along is not read, and
an owner gets what strangers get. Other NekoBoorus build on these answers: fields may
be added to version 1, never taken away or given another meaning.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ...accounts import in_lookup_session, publishing_allowed
from ...boorus import boorus_added_by
from ...core import AttemptLimit, async_session, count_request, public_key, visitor_network
from ...library import NotForVisitors, cache_tags
from ...media import files_are_here, thumbnail
from ...models import Post, PublishedBooru
from ..boorus import read_open_booru, read_open_boorus
from ..copies import CannotBeSent, file_answer
from ..posts import API_VERSION, MOST_PAGES, about, find_post_of_file, one_post, posts_page, public_addresses, suggestions

router = APIRouter(prefix=f"/api/public/v{API_VERSION}", tags=["public"])

# For each address. A page of posts is one search and as many pictures as it shows.
_SEARCHES = AttemptLimit(120, forget_every=0.5)
_PICTURES = AttemptLimit(1500, forget_every=0.1)
# However many visitors there are, the accounts here have to get to the database too.
_search_slots = asyncio.Semaphore(4)

# Short, because closing a booru cannot take back what a CDN or browser holds.
_KEEP_SHORTLY = "public, max-age=300"


def not_found() -> HTTPException:
    """The same for what is unknown, not published and switched off, a booru as well as a post."""
    return HTTPException(status_code=404, detail="Not found")


async def _require_publishing() -> None:
    if not publishing_allowed():
        raise not_found()


async def limit_searches(request: Request) -> None:
    count_request(_SEARCHES, visitor_network(request))


async def _limit_pictures(request: Request) -> None:
    count_request(_PICTURES, visitor_network(request))


_searches = [Depends(_require_publishing), Depends(limit_searches)]


@asynccontextmanager
async def database() -> AsyncIterator[AsyncSession]:
    # Left before the answer is sent: whoever reads slowly must not keep a slot.
    async with _search_slots, async_session() as db:
        yield db


@asynccontextmanager
async def _open_booru(name: str) -> AsyncIterator[tuple[AsyncSession, PublishedBooru]]:
    async with database() as db:
        booru = await db.run_sync(read_open_booru, name)
        if booru is None:
            raise not_found()
        yield db, booru


@router.get("/server", dependencies=[Depends(limit_searches)])
async def get_server():
    """That this is a NekoBooru, and whether it has anything to show."""
    return {
        "apiVersion": API_VERSION,
        "software": "NekoBooru",
        "publishing": publishing_allowed(),
        "publicKey": await asyncio.to_thread(public_key),
    }


@router.get("/boorus", dependencies=_searches)
async def list_boorus():
    """The boorus whose owners want them to be found."""
    async with database() as db:
        listed = await db.run_sync(read_open_boorus, PublishedBooru.listed.is_(True))
        return {"boorus": [await about(db, booru, may_be_old=True) for booru in listed]}


@router.get("/boorus/{name}", dependencies=_searches)
async def get_booru(name: str):
    async with _open_booru(name) as (db, booru):
        return await about(db, booru)


@router.get("/boorus/{name}/posts", dependencies=_searches)
async def list_posts(
    name: str,
    q: str = Query("", max_length=1000),
    page: int = Query(1, ge=1, le=MOST_PAGES),
    limit: int = Query(42, ge=1, le=100),
    sort: str = "date",
    order: str = "desc",
):
    async with _open_booru(name) as (db, booru):
        return await search(db, booru, q, page, limit, sort, order)


async def search(
    db: AsyncSession, booru: PublishedBooru, q: str, page: int, limit: int, sort: str, order: str
) -> JSONResponse:
    try:
        return JSONResponse(await posts_page(db, booru, public_addresses(booru), q, page, limit, sort, order))
    except NotForVisitors as exc:
        raise HTTPException(status_code=400, detail={"code": "bad_search", "message": str(exc)}) from exc


@router.get("/boorus/{name}/posts/{post_id}", dependencies=_searches)
async def get_post(name: str, post_id: int):
    async with _open_booru(name) as (db, booru):
        post = await one_post(db, booru, post_id)
    if post is None:
        raise not_found()
    return post


@router.get("/boorus/{name}/tags", dependencies=_searches)
async def suggest_tags(name: str, q: str = Query("", max_length=200)):
    """The tags a half-typed name may mean, with how many published posts have each."""
    async with _open_booru(name) as (db, booru):
        return {"tags": await suggestions(db, booru, q)}


@router.get("/boorus/{name}/neighbours", dependencies=_searches)
async def list_neighbours(name: str):
    """The boorus its owner added, if they show them; none otherwise."""
    async with _open_booru(name) as (db, booru):
        return {"boorus": await db.run_sync(boorus_added_by, booru.owner_id) if booru.show_added else []}


@router.get("/boorus/{name}/media/{kind}/{file}", dependencies=[Depends(_limit_pictures)])
async def get_file(name: str, kind: str, file: str, request: Request):
    """The original file of a published post, or its thumbnail."""
    booru, sha256, answer = await send_file(lambda db: read_open_booru(db, name), kind, file, request, _KEEP_SHORTLY)
    # So that a CDN in front of the whole site drops it together with the post.
    answer.headers["cache-tag"] = cache_tags(sha256)
    if not booru.search_engines:
        answer.headers["x-robots-tag"] = "noindex"
    return answer


async def send_file(
    read_booru: Callable[[DbSession], PublishedBooru | None], kind: str, file: str, request: Request, cache_control: str
) -> tuple[PublishedBooru, str, Response]:
    """The booru, the SHA-256 of the post's file, and the answer. Raises not_found()."""

    def find(db: DbSession) -> tuple[Post, PublishedBooru, Response | None] | None:
        booru = read_booru(db) if kind in ("posts", "thumbs") else None
        post = booru and find_post_of_file(db, booru, kind, file)
        if not post:
            return None
        # From the disk in the same trip; an object storage must not hold up who signs in.
        return post, booru, _thumbnail(post, request, cache_control) if kind == "thumbs" and files_are_here() else None

    found = await in_lookup_session(find)
    if found is None:
        raise not_found()
    post, booru, answer = found
    if kind == "posts":
        try:
            answer = await file_answer(post, booru.keep_metadata, request, cache_control)
        except CannotBeSent as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "file_unavailable", "message": "This file cannot be sent at the moment."},
                headers={"Retry-After": str(exc.retry_after)},
            ) from exc
    elif not files_are_here():
        answer = await asyncio.to_thread(_thumbnail, post, request, cache_control)
    if answer is None:
        raise not_found()
    return booru, post.sha256, answer


def _thumbnail(post: Post, request: Request, cache_control: str) -> Response | None:
    """It is drawn anew when a file comes in, and so says nothing about the file."""
    return thumbnail(post.sha256).small_answer("image/jpeg", cache_control, request.headers.get("if-none-match"))
