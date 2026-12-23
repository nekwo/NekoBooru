"""Finding boorus: those of this server, those on its list, and those that the owners of an account's boorus added.

There is no central list. Each account, and an admin for everybody, can hide what they do not want to see.
"""
from __future__ import annotations

import asyncio
import re

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..accounts import NotAllowed, Refusal, in_lookup_session, record_admin_action
from ..models import DirectoryEntry, HiddenBooru, SavedBooru, User
from .other_answers import about_booru, line, rows_of
from .other_servers import BOORU_NAME, AddressWrong, BooruAddress, Place, ask, read_booru_address
from .saved import Saved, answer_of, as_asked

_MOST_ASKED = 30  # of an account's boorus, for whom their owners added
_ASKED_AT_ONCE = 15
_MOST_ADDED = 100
# A booru of this server has no other address here: which server that is depends on how one came to it.
_HERE = re.compile(rf"/b/{BOORU_NAME.pattern}")


def listed_boorus(db: DbSession) -> list[dict]:
    """What the admins of this server have put on its list."""
    listed = db.scalars(select(DirectoryEntry).where(DirectoryEntry.state == "listed").order_by(DirectoryEntry.title))
    return [
        {"address": entry.address, "title": entry.title, "note": entry.note, "adult": entry.adult} for entry in listed
    ]


def boorus_added_by(db: DbSession, owner_id: int) -> list[dict]:
    """The public ones this account added. A library it was invited to is nobody else's business."""
    added = db.scalars(
        select(SavedBooru)
        .where(SavedBooru.owner_id == owner_id, SavedBooru.token == "", SavedBooru.state != "gone")
        .where(SavedBooru.address.not_in(select(HiddenBooru.address).where(HiddenBooru.owner_id.is_(None))))
        .order_by(SavedBooru.position)
        .limit(_MOST_ADDED)
    )
    return [{"address": booru.address, "title": booru.title, "adult": booru.adult} for booru in added]


async def find_boorus(user: User, here: list[dict], own_address: str) -> dict:
    """``{here, listed, neighbours}``, without what is hidden. A booru whose server does not answer now adds nothing.

    ``here`` are the boorus of this server, at /b/<name>, and are shown once although others name them too, by
    ``own_address``.
    """

    def read(db: DbSession) -> tuple[list[dict], set[str], dict[str, tuple[str, Saved]]]:
        hidden = select(HiddenBooru.address).where(or_(HiddenBooru.owner_id == user.id, HiddenBooru.owner_id.is_(None)))
        own = db.scalars(select(SavedBooru).where(SavedBooru.owner_id == user.id).order_by(SavedBooru.position))
        added = {booru.address: (booru.title, as_asked(booru)) for booru in own if not booru.token}
        return listed_boorus(db), set(db.scalars(hidden)), added

    listed, hidden, added = await in_lookup_session(read)
    at_once = asyncio.Semaphore(_ASKED_AT_ONCE)

    async def neighbours_of(title: str, saved: Saved) -> list[dict]:
        async with at_once:
            try:
                # An older NekoBooru does not know the question, which says nothing about the booru.
                there = await answer_of(saved, "/neighbours", {}, _neighbours, one=True)
            except Refusal:
                return []
        return [{**booru, "via": title} for booru in there["boorus"]]

    asked = [booru for booru in added.values() if booru[1].state != "gone"][:_MOST_ASKED]
    found = await asyncio.gather(*(neighbours_of(title, saved) for title, saved in asked))
    neighbours: dict[str, dict] = {}
    for booru in (booru for there in found for booru in there):
        neighbours.setdefault(booru["address"], booru)

    def shown(boorus, server: str = "") -> list[dict]:
        addresses = ((booru, server + booru["address"]) for booru in boorus)
        return [{**booru, "added": address in added} for booru, address in addresses if address not in hidden]

    hidden |= {own_address + address for address in hidden if _HERE.fullmatch(address)}
    own = shown(here, own_address)
    hidden |= {own_address + booru["address"] for booru in own}
    return {"here": own, "listed": shown(listed), "neighbours": shown(neighbours.values())}


def _neighbours(answer: dict) -> dict:
    boorus = []
    for raw in rows_of(answer, "boorus", _MOST_ADDED):
        try:
            address = read_booru_address(line(raw.get("address"), 400)) if isinstance(raw, dict) else None
        except AddressWrong:
            address = None
        if address is not None:
            title = line(raw.get("title"), 100) or address.name
            boorus.append({"address": str(address), "title": title, "adult": raw.get("adult") is not False})
    return {"boorus": boorus}


async def hidden_boorus(db: AsyncSession, user: User) -> list[dict]:
    """What this account has hidden, and for an admin what is hidden for everybody."""
    mine = HiddenBooru.owner_id == user.id
    found = await db.scalars(
        select(HiddenBooru).where(or_(mine, HiddenBooru.owner_id.is_(None)) if user.is_admin else mine).order_by(HiddenBooru.address)
    )
    return [{"address": booru.address, "everyone": booru.owner_id is None} for booru in found]


async def hide(db: AsyncSession, user: User, address: str, *, everyone: bool, hidden: bool) -> None:
    """Hide a booru from this account, or from everybody here, or show it again."""
    if everyone and not user.is_admin:
        raise NotAllowed("Only an admin can hide a booru for everyone.")
    booru = address if _HERE.fullmatch(address) else str(read_booru_address(address))
    owner_id = None if everyone else user.id
    this = (HiddenBooru.address == booru, HiddenBooru.owner_id.is_not_distinct_from(owner_id))
    done = await db.execute(delete(HiddenBooru).where(*this))  # from here on this is the only writer
    if hidden:
        db.add(HiddenBooru(owner_id=owner_id, address=booru))
    if everyone and hidden != bool(done.rowcount):
        record_admin_action(db, user, "booru_hidden" if hidden else "booru_shown_again", booru)
    await db.commit()


async def ask_about(booru: BooruAddress) -> dict:
    """See other_answers.about_booru()."""
    return about_booru(await ask(booru.place))


async def ask_for_key(origin: str) -> str:
    """The public key this server says is its own."""
    return line((await ask(Place(origin), "/server")).get("publicKey"), 64)


async def send_application(server: str, application: dict) -> None:
    """Ask another server for a place on its list."""
    await ask(Place(server), "/directory/applications", send=application)
