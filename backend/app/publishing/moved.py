"""This server at a new address: saying so to those who know it by the old one, and hearing it of others.

The lists its boorus applied to are told once. Whoever added one of its boorus asks here, for as long
as the old address leads to this server. What makes any of it true is in boorus/moved.py.
"""
from __future__ import annotations

import asyncio

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Refusal, in_lookup_session, record_admin_action
from ..boorus import MOVED, NotProven, Refused, carry_over, confirm, read_move, send_move
from ..core import NoServerKey, SettingsManager, async_session, settings, sign_for
from ..models import DirectoryEntry, User

_MOST_LISTS = 50
_TOLD_AT_ONCE = 10


def where_it_was() -> dict:
    """``{from, address}``, both None for a server that has not said that it moved."""
    saved = SettingsManager(settings.config_file).get_moved_settings()
    return {"from": saved.get("from"), "address": saved.get("address")}


def asked_at_old_address(address: str) -> bool:
    return address == where_it_was()["from"]


def remember_list(server: str) -> None:
    """A list that has to be told when this server moves."""
    store = SettingsManager(settings.config_file)
    others = [each for each in store.get_lists_applied_to() if each != server]
    store.set_lists_applied_to([*others, server][-_MOST_LISTS:])


async def say_it_moved(db: AsyncSession, admin: User, before: str | None, own_address: str) -> dict:
    """Say it, tell the lists, and answer ``{from, address, told, notTold}``. None takes it back and tells nobody."""
    if before == own_address:
        raise Refusal(422, "same_address", "This is the address this server has now. Open this page at the new one, and enter the old one.")
    moved = {"from": before, "address": own_address} if before else {}
    if before:
        await asyncio.to_thread(notice, own_address, moved)  # refused at once when there is no key
    if moved != SettingsManager(settings.config_file).get_moved_settings():
        about = f"{before} to {own_address}" if before else ""
        record_admin_action(db, admin, "server_moved" if before else "server_not_moved", about)
        await db.flush()
        SettingsManager(settings.config_file).set_moved_settings(moved)
        await db.commit()
    told, not_told = await _tell_lists(moved) if before else ([], [])
    return {**where_it_was(), "told": told, "notTold": not_told}


def notice(to: str, moved: dict | None = None) -> dict | None:
    """That this server moved, signed for whoever calls itself ``to``; None when it did not."""
    moved = moved or where_it_was()
    if not moved["from"]:
        return None
    try:
        return sign_for(to, MOVED, **moved)
    except NoServerKey as exc:
        raise Refusal(503, "no_server_key", "This server has no key to sign with. Its admin finds the reason in the log.") from exc


async def _tell_lists(moved: dict) -> tuple[list[str], list[str]]:
    at_once = asyncio.Semaphore(_TOLD_AT_ONCE)

    async def tell(server: str) -> bool:
        async with at_once:
            try:
                await send_move(server, await asyncio.to_thread(notice, server, moved))
            except (Refusal, Refused):
                return False
        return True

    servers = SettingsManager(settings.config_file).get_lists_applied_to()
    done = await asyncio.gather(*map(tell, servers))
    return tuple([server for server, was_told in zip(servers, done) if was_told is told] for told in (True, False))


async def hear_that_one_moved(signed: dict, own_address: str | None) -> None:
    """Take a server's boorus on this server's list to its new address. Raises Refusal when anything about it does not fit.

    Its new address is asked only once the message is signed with the key the list has for the old one.
    """
    try:
        move = await read_move(signed, own_address or "")
        known = select(DirectoryEntry.origin).where(
            DirectoryEntry.public_key == move.public_key, DirectoryEntry.key_changed.is_(False),
            DirectoryEntry.signed_at < move.signed_at,  # the same message does not count twice
        )
        origins = await in_lookup_session(lambda db: set(db.scalars(known)))
        if move.before not in origins:
            if move.now in origins:  # heard before
                return
            raise NotProven
        await confirm(move)
        async with async_session() as db:
            await carry_over(db, move)
            await db.commit()
    except (NotProven, IntegrityError) as exc:
        raise Refusal(422, "move_refused", "This server could not make sure of that.") from exc
