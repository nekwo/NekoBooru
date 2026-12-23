"""The boorus of other servers on this server's list: which are offered, and whether they are still there and still the same.

Each is asked about once a day. One that is closed, or whose server has not answered for more than
a day, is marked for the admins and offered to nobody until it answers again. Only an admin takes it off.
A new title, or that it has become one for adults, is taken over and shown to the admins. That it no
longer is one is only shown: the mark is the admins' to take off.
"""
from __future__ import annotations

import random
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from functools import partial

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..accounts import Refusal
from ..core import async_session
from ..models import DirectoryEntry
from .other_answers import about_booru
from .other_servers import BooruAddress, BooruGone, Refused, ask, read_booru_address

_LOOK_AFTER = 24 * 60 * 60
# After a look that failed: this long, then twice as long each time, up to a day.
_TRY_AGAIN_AFTER = 60 * 60
_AWAY_AFTER = 6  # looks in a row without an answer, which take some 31 hours


def listed_boorus(db: DbSession) -> list[dict]:
    """What the admins of this server have put on its list and is not marked."""
    offered = (DirectoryEntry.state == "listed", DirectoryEntry.problem.is_(None))
    listed = db.scalars(select(DirectoryEntry).where(*offered).order_by(DirectoryEntry.title))
    return [
        {"address": entry.address, "title": entry.title, "note": entry.note, "adult": entry.adult} for entry in listed
    ]


async def looks_due(db: AsyncSession) -> list[tuple[str, Callable[[], Awaitable[None]]]]:
    """For regular_looks.py: every listed booru whose turn it is, as its server and what asks it."""
    turn = or_(DirectoryEntry.next_check_at.is_(None), DirectoryEntry.next_check_at <= datetime.utcnow())
    due = await db.execute(
        select(DirectoryEntry.origin, DirectoryEntry.id, DirectoryEntry.address)
        .where(DirectoryEntry.state == "listed", turn)
        .order_by(DirectoryEntry.next_check_at)
    )
    return [(origin, partial(_look, entry_id, address)) for origin, entry_id, address in due.tuples()]


async def _look(entry_id: int, address: str) -> None:
    booru, said, closed = read_booru_address(address), None, False
    try:
        said = about_booru(await ask(booru.place))
    except (Refusal, Refused) as exc:
        closed = isinstance(exc, BooruGone)
    async with async_session() as db:
        entry = await db.get(DirectoryEntry, entry_id)
        if entry is None or entry.state != "listed":  # an admin decided meanwhile
            return
        now, wait = datetime.utcnow(), _LOOK_AFTER
        if said is not None:
            entry.problem, entry.failures, entry.checked_at = None, 0, now
            _take_over(entry, booru, said)
        else:
            entry.failures += 1
            if closed:
                entry.problem = "closed"
            elif entry.failures >= _AWAY_AFTER:
                entry.problem = "unreachable"
            wait = min(_TRY_AGAIN_AFTER * 2 ** min(entry.failures - 1, 5), _LOOK_AFTER)
        entry.next_check_at = now + timedelta(seconds=wait * random.uniform(0.9, 1.1))
        await db.commit()


def _take_over(entry: DirectoryEntry, booru: BooruAddress, said: dict) -> None:
    title = said["title"] or booru.name
    if title != entry.title:
        decided_on = entry.title if entry.title_before is None else entry.title_before
        entry.title, entry.title_before = title, None if title == decided_on else decided_on
    entry.says_adult = said["adult"]
    if said["adult"] and not entry.adult:
        entry.adult = entry.adult_added = True
