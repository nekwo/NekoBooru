"""Another NekoBooru at a new address: believing that it moved, and taking its boorus along.

Anybody can say so, and anybody can show a key that is not theirs. What counts is a message of
the server itself: signed with the key that is known here for the old address, meant for
whoever reads it, new, and naming both addresses. The new address has to answer with that key too.
Until all of it holds, the new address is asked for nothing else and gets no invite's token.
"""
from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Refusal
from ..core import NoServerKey, async_session, read_signed
from ..models import DirectoryEntry, HiddenBooru, SavedBooru
from .other_answers import line
from .other_servers import Place, Refused, ask, read_server_address

MOVED = "nekobooru: this server has another address now"

_TRY_AGAIN_AFTER = 60 * 60
# Servers that were asked whether they moved, or for their key, and when they may be asked that again.
_asked: dict[tuple[str, str], float] = {}


class NotProven(ValueError):
    """The message proves nothing, or not to us."""


@dataclass(frozen=True)
class Move:
    before: str
    now: str
    public_key: str
    signed_at: datetime


async def ask_for_key(origin: str) -> str:
    """The public key this server says is its own."""
    return line((await ask(Place(origin), "/server")).get("publicKey"), 64)


async def read_move(signed: dict, to: str) -> Move:
    """Raises NotProven. Whether the key is the one known for the old address is still to be asked, and then confirm()."""
    try:
        said, signed_at = await asyncio.to_thread(read_signed, signed, to, MOVED)
        before, now = said["from"], said["address"]
        written_well = before != now and all(read_server_address(address) == address for address in (before, now))
    except (NoServerKey, ValueError, TypeError, KeyError, AttributeError, Refusal) as exc:
        raise NotProven from exc
    if not written_well:
        raise NotProven
    return Move(before, now, signed["publicKey"], signed_at)


async def confirm(move: Move) -> None:
    """Raises NotProven unless the new address answers with the same key."""
    try:
        if await ask_for_key(move.now) != move.public_key:
            raise NotProven
    except (Refusal, Refused) as exc:
        raise NotProven from exc


async def follow(origin: str, public_key: str | None, ask_at: str) -> str | None:
    """Where the server that was at ``origin`` is now, once what this server has of it is moved; None if that is not proven.

    ``ask_at`` is who to ask: the old address, or the one it leads to.
    """
    if not public_key or not _may_ask("moved", origin):
        return None
    name = secrets.token_urlsafe(16)  # what this server calls itself, so that no older answer will do
    try:
        move = await read_move(await ask(Place(ask_at), "/moved", {"to": name}), name)
        if (move.before, move.public_key) != (origin, public_key):
            return None
        await confirm(move)
    except (NotProven, Refusal, Refused):
        return None
    async with async_session() as db:
        try:
            await carry_over(db, move)
            await db.commit()
        except IntegrityError:  # somebody adds the same one just now
            return None
    return move.now


async def learn_key(origin: str) -> None:
    """Keep the key of a server that answers at its address, for the boorus of it that were added without."""
    if not _may_ask("key", origin):
        return
    try:
        key = await ask_for_key(origin)
    except (Refusal, Refused):
        return
    if key:
        async with async_session() as db:
            await db.execute(
                update(SavedBooru).where(SavedBooru.origin == origin, SavedBooru.public_key.is_(None)).values(public_key=key)
            )
            await db.commit()


def _may_ask(what: str, origin: str) -> bool:
    """Once in a while; a True counts as asking."""
    now = time.monotonic()
    if _asked.get((what, origin), 0) > now:
        return False
    for over in [each for each, until in _asked.items() if until <= now]:
        del _asked[over]
    _asked[what, origin] = now + _TRY_AGAIN_AFTER
    return True


async def carry_over(db: AsyncSession, move: Move) -> None:
    """Move what is known here by this address and key, with what is hidden. One that is at the new address already stays there."""
    known = lambda table: (table.origin == move.before, table.public_key == move.public_key)  # noqa: E731
    for entry in (await db.scalars(select(DirectoryEntry).where(*known(DirectoryEntry)))).all():
        address = _moved(entry.address, move)
        there = await db.scalar(select(DirectoryEntry.id).where(DirectoryEntry.address == address))
        if there is None and not entry.key_changed and entry.signed_at < move.signed_at:
            entry.address, entry.origin, entry.moved_from = address, move.now, move.before
            entry.signed_at, entry.next_check_at = move.signed_at, None
    for booru in (await db.scalars(select(SavedBooru).where(*known(SavedBooru)))).all():
        address = _moved(booru.address, move)
        same = SavedBooru.owner_id == booru.owner_id, SavedBooru.address == address, SavedBooru.token == booru.token
        if await db.scalar(select(SavedBooru.id).where(*same)) is None:
            booru.address, booru.origin, booru.state = address, move.now, "ok"
    # The old address stays hidden: something else may be there one day.
    hidden = select(HiddenBooru).where(HiddenBooru.address.startswith(f"{move.before}/b/", autoescape=True))
    for booru in (await db.scalars(hidden)).all():
        address = _moved(booru.address, move)
        same = HiddenBooru.owner_id.is_not_distinct_from(booru.owner_id), HiddenBooru.address == address
        if await db.scalar(select(HiddenBooru.id).where(*same)) is None:
            db.add(HiddenBooru(owner_id=booru.owner_id, address=address))


def _moved(address: str, move: Move) -> str:
    return move.now + address.removeprefix(move.before)
