"""The boorus an account added: keeping the list, and asking one of them.

Everything but adding names a saved booru, never an address, and only its own account can.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..accounts import Refusal, in_lookup_session
from ..core import FairSlots, ServerBusy, async_session
from ..models import SavedBooru, User
from .moved import ask_for_key, follow, learn_key
from .other_answers import MOST_POSTS, about_booru, line, one_post, posts_page, suggested_tags
from .other_servers import (
    AddressWrong,
    BooruAddress,
    BooruGone,
    BooruUnreachable,
    InviteLink,
    LeadsElsewhere,
    Place,
    Refused,
    ask,
    open_file,
    read_address,
)

logger = logging.getLogger(__name__)

_MOST_SAVED = 200
_SORTS = ("date", "id", "size", "width", "height")

_PREVIEW_SECONDS = 15 * 60
_MOST_PREVIEWS = 10  # of one account
_SAMPLES = 6

# So that paging back, or opening a post just seen in a list, does not ask again.
_KEEP_SECONDS = 5 * 60
_MOST_KEPT = 200
_MOST_KEPT_BYTES = 32 * 1024**2
_MOST_ANSWER_BYTES = 2 * 1024**2  # a larger one is asked for again
# Until when, and the answer as JSON: how much memory a dict takes is hard to say.
_kept: OrderedDict[tuple, tuple[float, bytes]] = OrderedDict()

# Questions on their way. With the files of relay.py that is every connection other_servers.py has.
_questions = FairSlots(16, each=4)


@dataclass(frozen=True)
class Saved:
    """A saved booru as it is asked; it outlives the database session it was read in."""

    id: int
    owner_id: int
    place: Place
    state: str
    public_key: str | None

    @property
    def media(self) -> str:
        return f"/api/boorus/{self.id}/media"


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------

async def saved_boorus(db: AsyncSession, user: User) -> list[dict]:
    found = await db.scalars(
        select(SavedBooru).where(SavedBooru.owner_id == user.id).order_by(SavedBooru.position, SavedBooru.id)
    )
    return [booru.to_dict() for booru in found]


def read_saved(db: DbSession, user: User, booru_id: int) -> Saved:
    """Raises BooruGone for one that is not this account's, as for one that does not exist."""
    booru = db.scalar(select(SavedBooru).where(SavedBooru.id == booru_id, SavedBooru.owner_id == user.id))
    if booru is None:
        raise BooruGone()
    return as_asked(booru)


def as_asked(booru: SavedBooru) -> Saved:
    path = f"/boorus/{booru.name}" if booru.name else "/shared"
    return Saved(booru.id, booru.owner_id, Place(booru.origin, path, booru.token or None), booru.state, booru.public_key)


async def add_booru(user: User, text: str) -> dict:
    """Ask the booru about itself and save it. An invite is used up by this, and only by this."""
    address = read_address(text)
    await in_lookup_session(lambda db: _check_room(db, user, address))
    booru = SavedBooru(owner_id=user.id, origin=address.origin)
    if isinstance(address, InviteLink):
        # Not twice for one invite, whatever goes wrong afterwards: it works once.
        try:
            given = await _ask(user.id, Place(address.origin), "/invites/redeem", send={"code": address.code})
        except BooruGone as exc:
            raise BooruGone("This invite was used already, or is over.") from exc
        booru.token = line(given.get("token"), 200)
        if not booru.token:
            raise BooruUnreachable("What answers at this address is not a NekoBooru.")
        booru.address = f"{address.origin}/invite"
        booru.title = line(given.get("title"), 100)
        try:
            booru.adult = (await _ask(user.id, as_asked(booru).place, clean=about_booru))["adult"]
        except Refusal:
            booru.adult = True
    else:
        about = await _ask(user.id, address.place, clean=about_booru)
        booru.name, booru.address = address.name, str(address)
        booru.title, booru.adult = about["title"], about["adult"]
    booru.title = booru.title or booru.name or address.origin.partition("://")[2]
    try:
        booru.public_key = await ask_for_key(address.origin) or None
    except (Refusal, Refused):  # then it cannot be followed to another address, and all else works
        pass
    async with async_session() as db:
        last = select(func.coalesce(func.max(SavedBooru.position), 0)).where(SavedBooru.owner_id == user.id)
        booru.position = await db.scalar(last) + 1
        db.add(booru)
        try:
            await db.commit()
        except IntegrityError as exc:
            raise _already_added() from exc
        return booru.to_dict()


async def put_in_order(db: AsyncSession, user: User, ids: list[int]) -> None:
    """The ones named come first, in this order; the others stay behind them as they were."""
    boorus = {booru["id"]: booru for booru in await saved_boorus(db, user)}
    order = [booru_id for booru_id in dict.fromkeys(ids) if booru_id in boorus]
    order += [booru_id for booru_id in boorus if booru_id not in order]
    for position, booru_id in enumerate(order, start=1):
        await db.execute(update(SavedBooru).where(SavedBooru.id == booru_id).values(position=position))
    await db.commit()


async def remove_saved(db: AsyncSession, user: User, booru_id: int) -> None:
    booru = await db.scalar(select(SavedBooru).where(SavedBooru.id == booru_id, SavedBooru.owner_id == user.id))
    if booru is None:
        raise BooruGone()
    await db.delete(booru)
    await db.commit()


def _check_room(db: DbSession, user: User, address: BooruAddress | InviteLink) -> None:
    if _is_added(db, user, address):
        raise _already_added()
    if db.scalar(select(func.count(SavedBooru.id)).where(SavedBooru.owner_id == user.id)) >= _MOST_SAVED:
        raise Refusal(409, "too_many_boorus", f"You can add {_MOST_SAVED} boorus. Remove one first.")


def _is_added(db: DbSession, user: User, address: BooruAddress | InviteLink) -> bool:
    found = select(SavedBooru.id).where(SavedBooru.owner_id == user.id, SavedBooru.address == str(address))
    return isinstance(address, BooruAddress) and db.scalar(found) is not None


def _already_added() -> Refusal:
    return Refusal(409, "already_added", "You have added this booru already.")


# ---------------------------------------------------------------------------
# Looking at one before it is added
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Preview:
    user_id: int
    place: Place
    files: frozenset[str]
    until: float


_previews: OrderedDict[str, _Preview] = OrderedDict()


async def preview_booru(user: User, text: str) -> dict:
    """What the booru says of itself, with a few posts. An invite is not used by this, so it shows no more than its server."""
    address = read_address(text)
    added = await in_lookup_session(lambda db: _is_added(db, user, address))
    private = isinstance(address, InviteLink)
    if private:
        server = await _ask(user.id, Place(address.origin), "/server")
        if server.get("software") != "NekoBooru":
            raise BooruUnreachable("What answers at this address is not a NekoBooru.")
        about, posts = {**about_booru({}), "posts": None, "adult": False}, []
    else:
        about = await _ask(user.id, address.place, clean=about_booru)
        page = await _ask(user.id, address.place, "/posts", {"limit": _SAMPLES}, clean=lambda answer: posts_page(answer, ""))
        posts = page["posts"][:_SAMPLES]
    files = [f"{post['sha256']}.jpg" for post in posts]
    place = Place(address.origin) if private else address.place
    preview_id = _keep_preview(_Preview(user.id, place, frozenset(files), time.monotonic() + _PREVIEW_SECONDS))
    host = address.origin.partition("://")[2]
    return {
        "previewId": preview_id,
        "address": f"{address.origin}/invite" if private else str(address),
        "host": host,
        "name": "" if private else address.name,
        **about,
        "title": about["title"] or (host if private else address.name),
        "private": private,
        "added": added,
        "samples": [{"thumbUrl": f"/api/boorus/previews/{preview_id}/{file}"} for file in files],
    }


def place_of_sample(user: User, preview_id: str, file: str) -> Place:
    preview = _previews.get(preview_id)
    if preview is None or preview.user_id != user.id or preview.until < time.monotonic() or file not in preview.files:
        raise BooruGone("This preview is over.")
    return preview.place


def _keep_preview(preview: _Preview) -> str:
    now = time.monotonic()
    own = [key for key, kept in _previews.items() if kept.user_id == preview.user_id]
    over = [key for key, kept in _previews.items() if kept.until < now]
    for key in {*over, *own[: len(own) + 1 - _MOST_PREVIEWS]}:
        del _previews[key]
    preview_id = secrets.token_urlsafe(16)
    _previews[preview_id] = preview
    return preview_id


# ---------------------------------------------------------------------------
# Asking one
# ---------------------------------------------------------------------------

async def posts_of(saved: Saved, query: str, page: int, limit: int, sort: str, order: str, hide: str = "") -> dict:
    """``hide``: as in our own search, see HIDE_PATTERN."""
    if hide:
        # A server from before ``hide`` knows only this. It comes first, where an unfinished "a OR" does not reach it.
        query = " ".join([*(f"-safety:{level}" for level in hide.split(",")), query]).strip()
    asked = {
        "q": query,
        "page": page,
        "limit": min(limit, MOST_POSTS),
        "sort": sort if sort in _SORTS else "date",
        "order": "asc" if order == "asc" else "desc",
        **({"hide": hide} if hide else {}),
    }
    return await answer_of(saved, "/posts", asked, lambda answer: posts_page(answer, saved.media))


async def post_of(saved: Saved, post_id: int) -> dict:
    try:
        post = await answer_of(saved, f"/posts/{post_id}", {}, lambda answer: one_post(answer, saved.media) or {}, one=True)
    except BooruGone as exc:
        raise Refusal(404, "post_gone", "This post is no longer there.") from exc
    if post.get("id") != post_id:
        raise BooruUnreachable("The server of this booru does not send this post.")
    return post


async def tags_of(saved: Saved, typed: str) -> dict:
    return await answer_of(saved, "/tags", {"q": typed}, lambda answer: {"tags": suggested_tags(answer)})


@asynccontextmanager
async def original_of(user: User, booru_id: int, post_id: int) -> AsyncIterator[tuple[dict, httpx.Response]]:
    """A post of a booru this account saved, and its file, not read yet."""
    saved = await in_lookup_session(lambda db: read_saved(db, user, booru_id))
    post = await post_of(saved, post_id)
    response = await open_file(saved.place, f"/media/posts/{post['sha256']}{post['extension']}")
    try:
        yield post, response
    finally:
        await response.aclose()


async def answer_of(
    saved: Saved, path: str, asked: dict, clean: Callable[[dict], dict], *, one: bool = False
) -> dict:
    """``one``: that there is nothing says nothing about the booru itself."""
    key = (saved.id, path, *asked.values())
    kept = _kept.get(key)
    if kept and kept[0] > time.monotonic():
        _kept.move_to_end(key)
        return await asyncio.to_thread(json.loads, kept[1])
    says_it_moved = False

    def cleaned(said: dict) -> dict:
        nonlocal says_it_moved
        says_it_moved = said.get("moved") is True
        return clean(said)

    try:
        answer = await _ask(saved.owner_id, saved.place, path, asked, clean=cleaned)
    except LeadsElsewhere as exc:
        moved_to = await follow(saved.place.origin, saved.public_key, exc.origin)
        if moved_to is None:
            await note_state(saved, "unreachable")
            raise Refusal(
                502, "booru_moved",
                f"The address of this booru leads to {line(exc.origin, 200)} now. If it moved there, add it again from its new address"
                f"{', with a new invite' if saved.place.token else ''}.",
            ) from exc
        # Without the key: one move for one question, or a server with a thousand names could lead on through all of them.
        there = replace(saved, place=replace(saved.place, origin=moved_to), public_key=None)
        return await answer_of(there, path, asked, clean, one=one)
    except BooruUnreachable:
        await note_state(saved, "unreachable")
        raise
    except BooruGone:
        if not one:
            await note_state(saved, "gone")
        raise
    await note_state(saved, "ok")
    if says_it_moved:  # what it answers at the old address will do for this time
        await follow(saved.place.origin, saved.public_key, saved.place.origin)
    if saved.public_key is None:
        await learn_key(saved.place.origin)
    _keep(key, await asyncio.to_thread(lambda: json.dumps(answer).encode()))
    return answer


def _keep(key: tuple, answer: bytes) -> None:
    now = time.monotonic()
    for over in [each for each, (until, _) in _kept.items() if until < now or each == key]:
        del _kept[over]
    if len(answer) > _MOST_ANSWER_BYTES:
        return
    _kept[key] = now + _KEEP_SECONDS, answer
    room = _MOST_KEPT_BYTES - sum(len(kept) for _, kept in _kept.values())
    while _kept and (room < 0 or len(_kept) > _MOST_KEPT):
        room += len(_kept.popitem(last=False)[1][1])


async def note_state(saved: Saved, state: str) -> None:
    if saved.state == state:
        return
    async with async_session() as db:
        await db.execute(update(SavedBooru).where(SavedBooru.id == saved.id).values(state=state))
        await db.commit()


async def _ask(
    user_id: int, place: Place, path: str = "", params: dict | None = None, *, send: dict | None = None,
    clean: Callable[[dict], dict] = dict,
) -> dict:
    """What ``clean`` makes of the answer, when it is this account's turn; a refusal of the other server's is one of ours."""
    try:
        async with _questions.turn_for_request(user_id):
            return await asyncio.to_thread(clean, await ask(place, path, params, send=send))
    except ServerBusy as exc:
        raise Refusal(503, "server_busy", str(exc), retry_after=int(exc.headers["Retry-After"])) from exc
    except Refused as exc:
        message = line(exc.message, 300)
        if exc.code == "bad_search" and message:
            raise Refusal(400, "bad_search", message) from exc
        raise BooruUnreachable("The server of this booru does not answer this.") from exc
