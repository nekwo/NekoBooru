"""Finding boorus to add: those on this server's own list, and what another server says about itself."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..models import DirectoryEntry
from .other_answers import about_booru, line
from .other_servers import BooruAddress, Place, ask


def listed_boorus(db: DbSession) -> list[dict]:
    """What the admins of this server have put on its list."""
    listed = db.scalars(select(DirectoryEntry).where(DirectoryEntry.state == "listed").order_by(DirectoryEntry.title))
    return [
        {"address": entry.address, "title": entry.title, "note": entry.note, "adult": entry.adult} for entry in listed
    ]


async def ask_about(booru: BooruAddress) -> dict:
    """See other_answers.about_booru()."""
    return about_booru(await ask(booru.place))


async def ask_for_key(origin: str) -> str:
    """The public key this server says is its own."""
    return line((await ask(Place(origin), "/server")).get("publicKey"), 64)


async def send_application(server: str, application: dict) -> None:
    """Ask another server for a place on its list."""
    await ask(Place(server), "/directory/applications", send=application)
