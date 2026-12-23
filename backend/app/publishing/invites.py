"""Letting somebody on another server look at a whole library, and taking it back.

An invite is a link that works once: their server exchanges the code in it for a token.
Both are kept as hashes only. Whether a token still opens anything is asked anew with
every request, so that taking it back, the admin's switch or a deactivated account end
it at once.
"""
from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..accounts import (
    Refusal,
    hash_token,
    in_lookup_session,
    invites_allowed,
    is_stale,
    record_activity,
    record_admin_action,
)
from ..boorus import one_line
from ..models import BooruGrant, PublishedBooru, User
from .boorus import Published, still_theirs_to_offer

_MOST_INVITES = 100


async def invites_of(db: AsyncSession, library: Published) -> list[dict]:
    found = await db.scalars(select(BooruGrant).where(*_of(library)).order_by(BooruGrant.id.desc()))
    return [grant.to_dict() for grant in found]


async def make_invite(
    db: AsyncSession, user: User, library: Published, label: str, days: int | None, address: str
) -> dict:
    """The invite with its link, which nobody can be told again. ``address`` is this server's."""
    if not invites_allowed():
        raise Refusal(403, "invites_off", "Invites are turned off on this server. An admin can turn them on.")
    if await db.scalar(select(func.count(BooruGrant.id)).where(*_of(library))) >= _MOST_INVITES:
        raise Refusal(409, "too_many_invites", f"There can be {_MOST_INVITES} invites. Take one back first.")
    code = secrets.token_urlsafe(24)
    grant = BooruGrant(
        owner_id=library.owner_id,
        for_server_library=library.is_server_library,
        label=one_line(label),
        code_hash=hash_token(code),
        expires_at=None if days is None else datetime.utcnow() + timedelta(days=days),
    )
    db.add(grant)
    if library.is_server_library:
        record_admin_action(db, user, "server_library_invite_made", grant.label)
    await db.commit()
    # Behind the #, so that no server on the way and no preview of the link gets to see it.
    return {**grant.to_dict(), "link": f"{address}/invite#{code}"}


async def take_back(db: AsyncSession, user: User, invite_id: int) -> bool:
    """One's own, or for an admin one to the server library, whichever library that was."""
    own = and_(BooruGrant.owner_id == user.id, BooruGrant.for_server_library.is_(False))
    theirs = or_(own, BooruGrant.for_server_library.is_(True)) if user.is_admin else own
    grant = await db.scalar(select(BooruGrant).where(BooruGrant.id == invite_id, theirs))
    if grant is None:
        return False
    await db.delete(grant)
    if grant.for_server_library:
        record_admin_action(db, user, "server_library_invite_removed", grant.label)
    await db.commit()
    return True


async def redeem(db: AsyncSession, code: str) -> dict | None:
    """``{token, title}`` for a code that works, once; None for any other."""
    if not invites_allowed():
        return None
    token, now = secrets.token_urlsafe(32), datetime.utcnow()
    # Judged and marked in one step: of two at once only one finds it unused.
    await db.execute(
        update(BooruGrant)
        .where(
            BooruGrant.code_hash == hash_token(code),
            BooruGrant.redeemed_at.is_(None),
            or_(BooruGrant.expires_at.is_(None), BooruGrant.expires_at > now),
            still_theirs_to_offer(BooruGrant),
        )
        .values(redeemed_at=now, token_hash=hash_token(token))
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    shown = await in_lookup_session(lambda lookup: read_shown(lookup, token))
    return {"token": token, "title": shown.booru.title} if shown else None


@dataclass(frozen=True)
class Shown:
    """A library somebody was invited to, as the booru it is shown as."""

    grant_id: int
    booru: PublishedBooru


def read_shown(db: DbSession, token: str) -> Shown | None:
    """What this token opens now. For work inside in_lookup_session()."""
    if not token or not invites_allowed():
        return None
    found = db.execute(
        select(BooruGrant.id, BooruGrant.owner_id, BooruGrant.last_used_at, User.username)
        .join(User, User.id == BooruGrant.owner_id)
        .where(BooruGrant.token_hash == hash_token(token), still_theirs_to_offer(BooruGrant))
    ).first()
    if found is None:
        return None
    now = datetime.utcnow()
    if is_stale(found.last_used_at, now):
        record_activity(db, update(BooruGrant).where(BooruGrant.id == found.id).values(last_used_at=now))
    return Shown(found.id, _whole_library(found.owner_id, _title(found.username)))


def read_shared_libraries(db: DbSession) -> Sequence[PublishedBooru]:
    if not invites_allowed():
        return []
    owners = db.scalars(
        select(BooruGrant.owner_id)
        .where(BooruGrant.token_hash.is_not(None), still_theirs_to_offer(BooruGrant))
        .distinct()
    )
    return [_whole_library(owner_id, "") for owner_id in owners]


def _whole_library(owner_id: int, title: str) -> PublishedBooru:
    """Never saved: the same rules and answers serve visitors and guests. What a file says about itself stays here."""
    return PublishedBooru(
        owner_id=owner_id, name="", title=title, description="", contact="",
        ratings=["safe", "sketchy", "unsafe"], required_tags=[], excluded_tags=[], everything=True,
        keep_metadata=False, show_sources=True,
    )


def _title(username: str) -> str:
    return f"Library of {username}"


def _of(library: Published) -> tuple:
    return BooruGrant.owner_id == library.owner_id, BooruGrant.for_server_library.is_(library.is_server_library)
