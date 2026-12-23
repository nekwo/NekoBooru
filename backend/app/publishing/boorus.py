"""The boorus of this server: what each owner has chosen, and which of them are open."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..accounts import (
    NotAllowed,
    Refusal,
    find_server_library,
    in_lookup_session,
    publishing_allowed,
    record_admin_action,
    remembered,
)
from ..boorus import BOORU_NAME, may_be_a_link, one_line
from ..core import normalize_tag
from ..models import BooruGrant, PublishedBooru, ServerLibraryChoice, Tag, TagAlias, User
from ..tags import when_made


class BooruForm(BaseModel):
    """What an owner sends. Whatever is left out lets nothing more be seen."""

    name: str = ""
    title: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=2000)
    contact: str = Field(default="", max_length=300)
    ratings: list[Literal["safe", "sketchy", "unsafe"]] = []
    requiredTags: list[str] = Field(default=[], max_length=20)
    excludedTags: list[str] = Field(default=[], max_length=50)
    everything: bool = False
    keepMetadata: bool = False
    showSources: bool = False
    listed: bool = False
    showAdded: bool = False
    searchEngines: bool = False
    enabled: bool = False


@dataclass(frozen=True)
class Published:
    """The library a request is about, and whether it is there as the server library."""

    owner_id: int
    is_server_library: bool


async def library_to_publish(db: AsyncSession, user: User, library: Literal["mine", "server"]) -> Published | None:
    """None when there is no server library. The server library is the admins' to publish, also for the account it belongs to."""
    server = await find_server_library(db)
    if library == "mine" and (server is None or server.owner_id != user.id):
        return Published(user.id, False)
    if not user.is_admin:
        raise NotAllowed("Only an admin can offer the server library to others.")
    return Published(server.owner_id, True) if server else None


async def booru_settings(db: AsyncSession, library: Published) -> dict | None:
    booru = await _booru_of(db, library.owner_id)
    return await _as_settings(db, booru, library) if booru else None


async def save_booru(db: AsyncSession, user: User, library: Published, form: BooruForm) -> dict:
    if not BOORU_NAME.fullmatch(form.name):
        raise Refusal(422, "bad_name", "The name can have 3 to 40 characters: a to z, 0 to 9 and -.")
    booru = await _booru_of(db, library.owner_id) or PublishedBooru(owner_id=library.owner_id)
    was_open = _is_on(booru, library)
    await fill_in(db, booru, form)
    if not booru.ratings or not (booru.required_tags or booru.everything):
        raise Refusal(
            422, "nothing_chosen", "Choose at least one rating, and a tag that posts must have or everything."
        )
    booru.for_server_library = library.is_server_library
    db.add(booru)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Refusal(409, "name_taken", "Another booru on this server has this name.") from exc
    if library.is_server_library:
        action = "changed" if was_open == form.enabled else "published" if form.enabled else "closed"
        record_admin_action(db, user, f"server_booru_{action}", booru.name)
    await db.commit()
    return await _as_settings(db, booru, library)


async def remove_booru(db: AsyncSession, user: User, library: Published) -> None:
    booru = await _booru_of(db, library.owner_id)
    if booru is None:
        return
    await db.delete(booru)
    if library.is_server_library:
        record_admin_action(db, user, "server_booru_removed", booru.name)
    await db.commit()


async def fill_in(db: AsyncSession, booru: PublishedBooru, form: BooruForm) -> None:
    """Write the form into a booru, which need not be in the database, with the tags as its library calls them."""
    booru.name = form.name
    booru.title = one_line(form.title)
    booru.description = form.description.strip()
    booru.contact = _contact(form.contact)
    booru.ratings = sorted(set(form.ratings))
    required = await _tags_named(db, booru.owner_id, form.requiredTags)
    booru.required_tags = [name for _, _, name in required]
    booru.excluded_tags = await _tags_named(db, booru.owner_id, form.excludedTags)
    booru.everything = form.everything
    booru.keep_metadata = form.keepMetadata
    booru.show_sources = form.showSources
    booru.listed = form.listed
    booru.show_added = form.showAdded
    booru.search_engines = form.searchEngines
    booru.enabled = form.enabled


def read_open_booru(db: DbSession, name: str) -> PublishedBooru | None:
    """The booru a visitor asks for by name; None for one that is unknown, not published or switched off."""
    # The switch is a setting, not in the database: it is looked at every time.
    if not BOORU_NAME.fullmatch(name) or not publishing_allowed():
        return None
    return remembered(
        db, ("booru", name), lambda: db.scalar(select(PublishedBooru).where(PublishedBooru.name == name, _open()))
    )


def read_open_boorus(db: DbSession, *where: ColumnElement[bool]) -> list[PublishedBooru]:
    if not publishing_allowed():
        return []
    return list(db.scalars(select(PublishedBooru).where(_open(), *where).order_by(PublishedBooru.name)))


@dataclass(frozen=True)
class BooruPage:
    """What the page at /b/<name> says before any script runs."""

    name: str
    title: str
    search_engines: bool


async def find_booru_page(name: str) -> BooruPage | None:
    booru = await in_lookup_session(lambda db: read_open_booru(db, name))
    return BooruPage(booru.name, booru.title or booru.name, booru.search_engines) if booru else None


def _open() -> ColumnElement[bool]:
    return and_(PublishedBooru.enabled.is_(True), still_theirs_to_offer(PublishedBooru))


def still_theirs_to_offer(offered: type[PublishedBooru] | type[BooruGrant]) -> ColumnElement[bool]:
    """Whether whoever offered the library still could: its account is active, and it is the server library now as it was then."""
    active = select(User.id).where(User.is_active.is_(True))
    server_library = select(ServerLibraryChoice.owner_id).where(ServerLibraryChoice.owner_id.is_not(None))
    return and_(offered.owner_id.in_(active), offered.for_server_library == offered.owner_id.in_(server_library))


def _is_on(booru: PublishedBooru, library: Published) -> bool:
    return bool(booru.enabled) and booru.for_server_library == library.is_server_library


async def _booru_of(db: AsyncSession, owner_id: int) -> PublishedBooru | None:
    return await db.scalar(select(PublishedBooru).where(PublishedBooru.owner_id == owner_id))


async def _as_settings(db: AsyncSession, booru: PublishedBooru, library: Published) -> dict:
    return {
        "name": booru.name,
        "title": booru.title,
        "description": booru.description,
        "contact": booru.contact,
        "ratings": booru.ratings,
        "requiredTags": booru.required_tags,
        "excludedTags": await _names_now(db, booru),
        "everything": booru.everything,
        "keepMetadata": booru.keep_metadata,
        "showSources": booru.show_sources,
        "listed": booru.listed,
        "showAdded": booru.show_added,
        "searchEngines": booru.search_engines,
        "enabled": _is_on(booru, library),
        "address": f"/b/{booru.name}",
    }


async def _names_now(db: AsyncSession, booru: PublishedBooru) -> list[str]:
    """The excluded tags as they are called today, so that saving what was read keeps them all."""
    ids = [tag_id for tag_id, _, _ in booru.excluded_tags if tag_id is not None]
    tags = await db.execute(select(Tag.id, when_made(), Tag.name).where(Tag.id.in_(ids)))
    names = {(tag_id, made): name for tag_id, made, name in tags.tuples()}
    return [names.get((tag_id, made), name) for tag_id, made, name in booru.excluded_tags]


async def _tags_named(db: AsyncSession, owner_id: int, spellings: list[str]) -> list[tuple[int | None, str | None, str]]:
    """(id, when_made(), name) of each, an alias as the tag it stands for. One the library does not have yet has only the name."""
    names = list(dict.fromkeys(normalize_tag(spelling) for spelling in spellings))
    if "" in names:
        raise Refusal(422, "bad_tag", "One of these is not a tag.")
    tags = select(Tag.name, Tag.id, when_made(), Tag.name).where(Tag.owner_id == owner_id, Tag.name.in_(names))
    aliases = (
        select(TagAlias.alias_name, Tag.id, when_made(), Tag.name)
        .join(Tag, Tag.id == TagAlias.target_id)
        .where(TagAlias.owner_id == owner_id, TagAlias.alias_name.in_(names))
    )
    found = {
        name: (tag_id, made, stored)
        for query in (aliases, tags)
        for name, tag_id, made, stored in (await db.execute(query)).tuples()
    }
    return list(dict.fromkeys(found.get(name, (None, None, name)) for name in names))


def _contact(text: str) -> str:
    """An address or whatever else tells how to reach the owner. It is shown as a link, so no script may hide in it."""
    contact = one_line(text)
    if not may_be_a_link(contact):
        raise Refusal(422, "bad_contact", "The contact can be a web address, an e-mail address or plain text.")
    return contact
