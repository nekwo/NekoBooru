"""Whose libraries a user may see."""
from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import ColumnElement, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..models import LibraryShare, ServerLibraryChoice, User
from .server_library import read_server_library


# What a list's ``library`` parameter may be: "mine", "server", "user:<name>", or nothing for all.
LIBRARY_PATTERN = "^(mine|server|user:.+)?$"

# Whose posts a user is shown: each owner's id, with their name when it is somebody else.
Libraries = Mapping[int, str | None]


async def visible_libraries(db: AsyncSession, user: User, library: str | None = None) -> Libraries:
    """This user's own library, first, every one shared with them, and the server library.

    ``library`` keeps to one of them (see LIBRARY_PATTERN). A name that shares
    nothing with this user gives none, whether or not there is such an account.
    """
    return await db.run_sync(read_visible_libraries, user, library)


def read_visible_libraries(db: DbSession, user: User, library: str | None = None) -> Libraries:
    """visible_libraries() for work inside for_signed_in_user()."""
    if library == "mine" or library == f"user:{user.username}":
        return {user.id: None}
    if library == "server":
        server = read_server_library(db)
        return {server.owner_id: None if server.owner_id == user.id else server.name} if server else {}
    shared = _sharing_with(user, User.id, User.username)
    if library:
        return dict(db.execute(shared.where(User.username == library.removeprefix("user:"))).tuples().all())
    return {user.id: None, **dict(db.execute(shared).tuples().all())}


async def visible_owner_ids(db: AsyncSession, user: User) -> list[int]:
    """This user's own id plus every owner who has shared their library with them."""
    return await db.run_sync(read_visible_owner_ids, user)


def read_visible_owner_ids(db: DbSession, user: User) -> list[int]:
    """visible_owner_ids() for work inside for_signed_in_user()."""
    return list(read_visible_libraries(db, user))


def visible_to(owner_id: ColumnElement[int], user: User) -> ColumnElement[bool]:
    """The rule of visible_owner_ids() as a condition, for a query that should not need two trips."""
    return or_(owner_id == user.id, owner_id.in_(_sharing_with(user, User.id)))


def _sharing_with(user: User, *columns):
    """SELECT these columns of the accounts whose library this user may see besides their own."""
    named = select(LibraryShare.owner_id).where(LibraryShare.grantee_id == user.id)
    with_everybody = select(ServerLibraryChoice.owner_id)
    return select(*columns).where(
        User.id.in_(union_all(named, with_everybody)), User.id != user.id, User.is_active.is_(True)
    )


class UnknownUsers(LookupError):
    """A library cannot be shared with these names: nobody has them."""


def shared_with_me(db: DbSession, user: User) -> list[str]:
    """Whose libraries this user sees besides their own, the server library's included."""
    return list(db.scalars(_sharing_with(user, User.username)))


async def shared_by_me(db: AsyncSession, user: User) -> list[str]:
    """Whom this user has shared their library with."""
    result = await db.execute(
        select(User.username)
        .join(LibraryShare, LibraryShare.grantee_id == User.id)
        .where(LibraryShare.owner_id == user.id)
    )
    return [row[0] for row in result.all()]


async def share_library_with(db: AsyncSession, owner: User, usernames: set[str]) -> list[str]:
    """Share the owner's library with exactly these accounts; returns their names, the owner's left out."""
    result = await db.execute(select(User).where(User.username.in_(usernames)))
    grantees = result.scalars().all()
    missing = usernames - {user.username for user in grantees}
    if missing:
        raise UnknownUsers(f"Unknown user(s): {', '.join(sorted(missing))}")

    existing = await db.execute(select(LibraryShare).where(LibraryShare.owner_id == owner.id))
    for share in existing.scalars().all():
        await db.delete(share)
    grantees = [user for user in grantees if user.id != owner.id]
    for grantee in grantees:
        db.add(LibraryShare(owner_id=owner.id, grantee_id=grantee.id))
    await db.commit()
    return sorted(user.username for user in grantees)
