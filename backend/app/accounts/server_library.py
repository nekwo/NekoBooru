"""The library everybody on this server sees: which one it is, who may add to it, and the admin's choice of it."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..models import Post, ServerLibraryChoice, User
from .admin_log import record_admin_action
from .refusals import NotAllowed, Refusal


@dataclass(frozen=True)
class ServerLibrary:
    owner_id: int
    name: str
    everyone_shares: bool
    remove_metadata: bool

    def may_add(self, user: User) -> bool:
        return self.everyone_shares or user.id == self.owner_id or user.is_admin or user.can_add_to_server_library

    def must_add(self, user: User) -> bool:
        """Whether everything this user adds goes there. The account it belongs to has no other library."""
        return self.everyone_shares and not user.is_admin and user.id != self.owner_id

    def as_seen_by(self, user: User) -> dict:
        return {"name": self.name, "mayAdd": self.may_add(user), "mustAdd": self.must_add(user)}


def library_for_new_post(user: User, server: ServerLibrary | None, asked: str | None) -> int:
    """Whose library something this user adds goes into, raising Refusal when it may not.

    The only place that decides it. ``asked`` is "mine", "server", or None from
    a client that does not say. A request that is refused is never quietly changed.
    """
    if not user.is_active:
        raise NotAllowed("This account is deactivated.")
    must = server is not None and server.must_add(user)
    if (asked or ("server" if must else "mine")) == "mine":
        if must:
            raise Refusal(403, "must_share", "On this server everyone shares what they upload: it goes into the server library.")
        return user.id
    if server is None or not server.may_add(user):
        raise Refusal(403, "server_library_closed", "You cannot add to the server library.")
    return server.owner_id


async def find_server_library(db: AsyncSession) -> ServerLibrary | None:
    return await db.run_sync(read_server_library)


def read_server_library(db: DbSession) -> ServerLibrary | None:
    """find_server_library() for work inside for_signed_in_user(). A deactivated account's library is not one."""
    row = db.execute(
        select(User.id, User.username, ServerLibraryChoice.everyone_shares, ServerLibraryChoice.remove_metadata)
        .join(ServerLibraryChoice, ServerLibraryChoice.owner_id == User.id)
        .where(User.is_active.is_(True))
    ).first()
    return ServerLibrary(*row) if row else None


class CannotBeServerLibrary(LookupError):
    """There is no such account, or it is deactivated."""


async def server_library_settings(db: AsyncSession) -> dict:
    """The admin's choice, for the settings page."""
    library = await find_server_library(db)
    choice = await db.get(ServerLibraryChoice, 1)
    return {
        "name": library.name if library else None,
        "everyoneShares": library.everyone_shares if library else False,
        "removeMetadata": choice.remove_metadata if choice else True,
    }


async def choose_server_library(
    db: AsyncSession, admin: User, name: str | None, *, everyone_shares: bool, remove_metadata: bool
) -> dict:
    """Save the choice, with an entry in the admins' log for each thing that changed."""
    owner_id = (await _active_account(db, name)).id if name is not None else None
    before = await server_library_settings(db)
    choice = await db.get(ServerLibraryChoice, 1)
    if choice is None:
        choice = ServerLibraryChoice(id=1)
        db.add(choice)
    choice.owner_id = owner_id
    choice.everyone_shares = everyone_shares and owner_id is not None
    choice.remove_metadata = remove_metadata
    await db.flush()
    after = await server_library_settings(db)
    if after["name"] != name:  # this is the only writer now; the account was shut out since it was looked up
        raise CannotBeServerLibrary(f"There is no active account called {name}.")
    if before["name"] != after["name"]:
        record_admin_action(db, admin, "server_library_chosen" if name else "server_library_ended", name or before["name"])
    if before["everyoneShares"] != after["everyoneShares"]:
        record_admin_action(db, admin, "everyone_shares_on" if after["everyoneShares"] else "everyone_shares_off")
    if before["removeMetadata"] != after["removeMetadata"]:
        record_admin_action(db, admin, "remove_metadata_on" if after["removeMetadata"] else "remove_metadata_off")
    await db.commit()
    return after


async def posts_that_would_show(db: AsyncSession, name: str) -> int:
    """How many posts everybody would see if this account's library were chosen."""
    account = await _active_account(db, name)
    return await db.scalar(
        select(func.count(Post.id)).where(Post.owner_id == account.id, Post.deleted_at.is_(None))
    )


async def _active_account(db: AsyncSession, name: str) -> User:
    account = await db.scalar(select(User).where(User.username == name, User.is_active.is_(True)))
    if account is None:
        raise CannotBeServerLibrary(f"There is no active account called {name}.")
    return account
