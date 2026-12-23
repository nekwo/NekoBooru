"""This server's list of boorus on other servers, asking to be on another server's, and finding what is on lists.

Whoever wants to be listed applies, and an admin decides. An application is signed with
the key of the applying server. What is signed names its purpose, the server it is for and
the time, so that it is good for nothing else and not for long. A key alone proves no
address, for anybody can make one: the first time it has to be the one that the address
itself answers with.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..accounts import Refusal, in_lookup_session, in_visitor_session, record_admin_action
from ..boorus import (
    BooruAddress,
    BooruGone,
    Refused,
    ask_about,
    ask_for_key,
    find_boorus,
    one_line,
    read_booru_address,
    send_application,
)
from ..core import NoServerKey, SettingsManager, async_session, is_signed_by, settings, sign
from ..models import DirectoryEntry, PublishedBooru, User
from .boorus import Published, read_open_boorus
from .posts import about

MOST_NOTE = 500

_PURPOSE = "nekobooru: put this booru on your list"
_GOOD_FOR = timedelta(minutes=15)
_MOST_WAITING = 500
_MOST_WAITING_OF_ONE = 5  # server
_STATES = {"listed": "booru_listed", "refused": "booru_refused", "removed": "booru_taken_off_list"}

# What another server says to an application, in our words.
_ANSWERS = {
    "not_taking": "That server does not take applications at the moment.",
    "already_asked": "This booru is waiting for an answer from that server already.",
    "already_listed": "This booru is on that server's list already.",
    "application_refused": "That server could not make sure that this booru is yours. Open your NekoBooru at the address "
                           "that others use, and send it again from there.",
    "turned_down": "An admin of that server has turned this booru down.",
    "too_many_waiting": "Too many boorus are waiting for that server's admins. Try again another day.",
}


# ---------------------------------------------------------------------------
# Finding boorus
# ---------------------------------------------------------------------------

async def find(user: User, own_address: str) -> dict:
    """See boorus.find_boorus(). Those of this server are the ones whose owners want them found, but for one's own."""
    others = PublishedBooru.listed.is_(True), PublishedBooru.owner_id != user.id
    said = await in_visitor_session(lambda db: [about(db, booru) for booru in read_open_boorus(db, *others)])
    here = [
        {"address": f"/b/{booru['name']}", "title": booru["title"], "note": booru["description"], "adult": booru["adult"]}
        for booru in said
    ]
    return await find_boorus(user, here, own_address)


# ---------------------------------------------------------------------------
# Asking to be on another server's list
# ---------------------------------------------------------------------------

async def apply(library: Published, server: str, note: str, own_address: str) -> None:
    """Send an application for this library's booru. Raises Refusal with what became of it when it was not taken."""
    boorus = await in_lookup_session(lambda db: read_open_boorus(db, PublishedBooru.owner_id == library.owner_id))
    if not boorus:
        raise Refusal(409, "booru_closed", "Open your public booru first, so that there is something to look at.")
    message = json.dumps({
        "purpose": _PURPOSE,
        "to": server,
        "at": datetime.now(timezone.utc).isoformat(),
        "booru": str(BooruAddress(own_address, boorus[0].name)),
        "note": note.strip()[:MOST_NOTE],
    })
    try:
        signature, public_key = await asyncio.to_thread(sign, message.encode())
    except NoServerKey as exc:
        raise Refusal(503, "no_server_key", "This server has no key to sign with. Its admin finds the reason in the log.") from exc
    try:
        await send_application(server, {"message": message, "signature": signature, "publicKey": public_key})
    except BooruGone as exc:
        raise Refusal(409, "not_taking", "That server keeps no list of boorus.") from exc
    except Refused as exc:
        code = exc.code if exc.code in _ANSWERS else "application_refused"
        raise Refusal(409, code, _ANSWERS[code]) from exc


# ---------------------------------------------------------------------------
# Being asked
# ---------------------------------------------------------------------------

def list_settings() -> dict:
    """``{taking, address}``: whether applications are taken, and which address of this server they must be for."""
    saved = SettingsManager(settings.config_file).get_directory_settings()
    return {"taking": saved.get("taking") is True, "address": saved.get("address")}


async def take_applications(db: AsyncSession, admin: User, taking: bool, own_address: str) -> dict:
    """``own_address`` is how the admin reached this server. Someone who only asks could name any."""
    before = list_settings()
    after = {"taking": taking, "address": own_address if taking else before["address"]}
    if after != before:
        if taking != before["taking"]:
            record_admin_action(db, admin, "booru_list_opened" if taking else "booru_list_closed")
        await db.flush()
        SettingsManager(settings.config_file).set_directory_settings(after)
        await db.commit()
    return after


async def receive(message: str, signature: str, public_key: str) -> None:
    """Take in an application, or raise Refusal. Nothing is asked of its server before the signature was found right."""
    chosen = list_settings()
    if not chosen["taking"]:
        raise _no("not_taking", 403)
    booru, signed_at, note = await _read(message, signature, public_key, chosen["address"])
    server_known, keys = await in_lookup_session(lambda db: _known_keys(db, booru, public_key, signed_at))
    try:
        if public_key not in keys and await ask_for_key(booru.origin) != public_key:
            raise _no("application_refused")
        said = await ask_about(booru)
    except (Refusal, Refused) as exc:
        raise _no("application_refused") from exc
    async with async_session() as db:
        entry = await db.scalar(select(DirectoryEntry).where(DirectoryEntry.address == str(booru)))
        if entry is None:
            entry = DirectoryEntry(address=str(booru), origin=booru.origin)
            db.add(entry)
        entry.title, entry.adult, entry.note = said["title"] or booru.name, said["adult"], note
        entry.public_key, entry.signed_at = public_key, signed_at
        entry.key_changed = server_known and public_key not in keys
        entry.title_before, entry.adult_added, entry.says_adult = None, False, said["adult"]
        entry.state, entry.at, entry.decided_by = "asked", datetime.utcnow(), None
        try:
            await db.commit()
        except IntegrityError as exc:  # two at once
            raise _no("already_asked", 409) from exc


async def _read(message: str, signature: str, public_key: str, own_address: str) -> tuple[BooruAddress, datetime, str]:
    try:
        if not await asyncio.to_thread(is_signed_by, public_key, signature, message.encode()):
            raise _no("application_refused")
        said = json.loads(message)
        purpose, to, at, address, note = (said[name] for name in ("purpose", "to", "at", "booru", "note"))
        signed_at = datetime.fromisoformat(at).astimezone(timezone.utc).replace(tzinfo=None)
        booru = read_booru_address(address)
    except NoServerKey as exc:
        raise _no("not_taking", 403) from exc
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError, Refusal) as exc:
        raise _no("application_refused") from exc
    in_time = abs(datetime.utcnow() - signed_at) <= _GOOD_FOR
    if (purpose, to) != (_PURPOSE, own_address) or not in_time or not isinstance(note, str):
        raise _no("application_refused")
    return booru, signed_at, "\n".join(map(one_line, note[:MOST_NOTE].splitlines())).strip()


def _known_keys(db: DbSession, booru: BooruAddress, public_key: str, signed_at: datetime) -> tuple[bool, set[str]]:
    """Whether its server has applied before, and with which keys, but for those an admin has yet to judge.

    Raises Refusal when the booru may not apply now.
    """
    entries = list(db.scalars(select(DirectoryEntry).where(DirectoryEntry.origin == booru.origin)))
    entry = next((entry for entry in entries if entry.address == str(booru)), None)
    if entry is not None:
        if signed_at <= entry.signed_at:
            raise _no("application_refused")
        if entry.state in ("refused", "removed"):
            raise _no("turned_down", 403)
        if entry.public_key == public_key:
            raise _no("already_asked" if entry.state == "asked" else "already_listed", 409)
    if (
        sum(other.state == "asked" for other in entries if other is not entry) >= _MOST_WAITING_OF_ONE
        or db.scalar(_waiting()) >= _MOST_WAITING
    ):
        raise _no("too_many_waiting", 409)
    return bool(entries), {other.public_key for other in entries if not other.key_changed}


def _no(code: str, status: int = 422) -> Refusal:
    return Refusal(status, code, _ANSWERS[code])


# ---------------------------------------------------------------------------
# Deciding
# ---------------------------------------------------------------------------

def _waiting() -> Select:
    return select(func.count(DirectoryEntry.id)).where(DirectoryEntry.state == "asked")


async def count_applications(db: AsyncSession) -> int:
    """How many boorus wait for an admin to put them on the list."""
    return await db.scalar(_waiting())


async def entries(db: AsyncSession) -> list[dict]:
    """Those that wait first, the latest first."""
    found = await db.scalars(
        select(DirectoryEntry).order_by(DirectoryEntry.state != "asked", DirectoryEntry.at.desc(), DirectoryEntry.id.desc())
    )
    return [entry.to_dict() for entry in found]


async def decide(db: AsyncSession, admin: User, entry_id: int, state: str, adult: bool | None = None) -> dict | None:
    """Whatever is decided, the key it applied with is the one known from now on, and what it says of itself was seen.

    ``adult`` puts the mark on or takes it off; None leaves it.
    """
    entry = await db.get(DirectoryEntry, entry_id)
    if entry is None:
        return None
    if state != entry.state:
        record_admin_action(db, admin, _STATES[state], entry.address)
    if adult is not None and adult != entry.adult:
        entry.adult = adult
        record_admin_action(db, admin, "booru_marked_adult" if adult else "booru_adult_mark_off", entry.address)
    entry.state, entry.key_changed, entry.decided_by = state, False, admin.username
    entry.problem, entry.failures, entry.checked_at, entry.next_check_at = None, 0, None, None
    entry.title_before, entry.adult_added = None, False
    await db.commit()
    return entry.to_dict()
