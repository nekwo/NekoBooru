"""Whose libraries a user may see, and what in them they may change."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, delete, or_, select, union_all, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..models import DeclinedShare, LibraryShare, Post, ServerLibraryChoice, User
from .refusals import NotAllowed, Refusal
from .server_library import ServerLibrary, find_server_library, read_server_library


# What a list's ``library`` parameter may be: "mine", "server", "user:<name>", or nothing for all.
LIBRARY_PATTERN = "^(mine|server|user:.+)?$"


@dataclass(frozen=True)
class Rights:
    """What a user may change: everything in some libraries, and in the server library what they added.

    Every write asks this, and nothing else decides it. Tags and pools have no one
    who added them: they are changed by whoever may change the whole library.
    """

    user_id: int
    libraries: frozenset[int]
    additions_in: int | None = None

    def may_change(self, post: Post) -> bool:
        return post.owner_id in self.libraries or (
            self.additions_in is not None
            and (post.owner_id, post.added_by_id) == (self.additions_in, self.user_id)
        )

    @property
    def posts(self) -> ColumnElement[bool]:
        """may_change() as a condition, for a query on posts."""
        whole = Post.owner_id.in_(self.libraries)
        if self.additions_in is None:
            return whole
        return or_(whole, and_(Post.owner_id == self.additions_in, Post.added_by_id == self.user_id))

    def may_restore(self, post: Post) -> bool:
        """may_change(), but where the user only adds, a deleted post is theirs to restore, or to
        remove for good, only if they deleted it themselves."""
        return post.owner_id in self.libraries or (
            self.may_change(post) and (post.deleted_at is None or post.deleted_by_id == self.user_id)
        )

    @property
    def restorable(self) -> ColumnElement[bool]:
        """may_restore() as a condition, for a query on posts."""
        own = or_(Post.deleted_at.is_(None), Post.deleted_by_id == self.user_id)
        return and_(self.posts, or_(Post.owner_id.in_(self.libraries), own))


async def rights_of(db: AsyncSession, user: User) -> Rights:
    return _rights(user, await db.run_sync(read_server_library))


async def rights_now(db: AsyncSession, user_id: int) -> Rights:
    """rights_of() for work that goes on after its request: the account is read again."""
    user = await db.get(User, user_id, populate_existing=True)
    return await rights_of(db, user) if user else Rights(user_id, frozenset())


async def library_to_manage(db: AsyncSession, user: User, library: str | None) -> int:
    """Whose tags or pools a request is about: this user's own, or with "server" the server library's.

    Those are for whoever may change that whole library; contributors only use its tags. Raises NotAllowed.
    """
    if library != "server":
        return user.id
    server = await find_server_library(db)
    if server is None or server.owner_id not in _rights(user, server).libraries:
        raise NotAllowed("Only an admin can change the tags and pools of the server library.")
    return server.owner_id


def _rights(user: User, server: ServerLibrary | None) -> Rights:
    if not user.is_active:
        return Rights(user.id, frozenset())
    if server is None or not server.may_add(user):
        return Rights(user.id, frozenset({user.id}))
    if user.is_admin:
        return Rights(user.id, frozenset({user.id, server.owner_id}))
    return Rights(user.id, frozenset({user.id}), additions_in=server.owner_id)


@dataclass(frozen=True)
class Libraries(Mapping[int, str | None]):
    """Whose posts a user is shown: each owner's id, with their name when it is somebody else."""

    names: dict[int, str | None]
    rights: Rights
    server: ServerLibrary | None

    def __getitem__(self, owner_id: int) -> str | None:
        return self.names[owner_id]

    def __iter__(self) -> Iterator[int]:
        return iter(self.names)

    def __len__(self) -> int:
        return len(self.names)

    def is_server_library(self, owner_id: int) -> bool:
        return self.server is not None and self.server.owner_id == owner_id


async def visible_libraries(db: AsyncSession, user: User, library: str | None = None) -> Libraries:
    """This user's own library, first, every one shared with them, and the server library.

    ``library`` keeps to one of them (see LIBRARY_PATTERN). A name that shares
    nothing with this user gives none, whether or not there is such an account.
    """
    return await db.run_sync(read_visible_libraries, user, library)


def read_visible_libraries(db: DbSession, user: User, library: str | None = None) -> Libraries:
    """visible_libraries() for work inside for_signed_in_user()."""
    server = read_server_library(db)
    return Libraries(_visible_names(db, user, server, library), _rights(user, server), server)


def _visible_names(
    db: DbSession, user: User, server: ServerLibrary | None, library: str | None
) -> dict[int, str | None]:
    if library == "server":
        library = f"user:{server.name}" if server else "user:"
    if library == "mine" or library == f"user:{user.username}":
        return {user.id: None}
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
    with_everybody = select(ServerLibraryChoice.owner_id)
    return select(*columns).where(
        User.id.in_(union_all(_shares_to(user, accepted=True), with_everybody)),
        User.id != user.id,
        User.is_active.is_(True),
    )


def _shares_to(user: User, *, accepted: bool):
    """SELECT whose shares this user accepted, or has not answered. A no counts whatever the share says."""
    declined = select(DeclinedShare.owner_id).where(DeclinedShare.grantee_id == user.id)
    return select(LibraryShare.owner_id).where(
        LibraryShare.grantee_id == user.id,
        LibraryShare.accepted.is_(accepted),
        LibraryShare.owner_id.not_in(declined),
    )


class UnknownUsers(LookupError):
    """A library cannot be shared with these names: nobody has them."""


def shared_with_me(db: DbSession, user: User) -> list[str]:
    """Whose libraries this user sees besides their own, the server library's included."""
    return list(db.scalars(_sharing_with(user, User.username)))


def read_shares(db: DbSession, user: User) -> dict:
    """This user's shares in both directions, by name, and how they were answered."""

    def names(whose, *conditions) -> list[str]:
        return list(db.scalars(select(User.username).join(whose.class_, whose == User.id).where(*conditions)))

    declined_by_others = names(DeclinedShare.grantee_id, DeclinedShare.owner_id == user.id)
    not_answered = names(LibraryShare.grantee_id, LibraryShare.owner_id == user.id, LibraryShare.accepted.is_(False))
    seen = shared_with_me(db, user)
    offered = db.scalars(
        select(User.username).where(User.id.in_(_shares_to(user, accepted=False)), User.is_active.is_(True))
    )
    return {
        "sharedByMe": names(LibraryShare.grantee_id, LibraryShare.owner_id == user.id),
        "waitingForOthers": [name for name in not_answered if name not in declined_by_others],
        "declinedByOthers": declined_by_others,
        "sharedWithMe": seen,
        # The server library's owner may offer it too, which would change nothing now.
        "offeredToMe": [name for name in offered if name not in seen],
        "declinedByMe": names(DeclinedShare.owner_id, DeclinedShare.grantee_id == user.id),
    }


async def decline_share(db: AsyncSession, user: User, owner_name: str, declined: bool) -> None:
    """Answer a share: see this account's library from now on, or not, also when it is shared once more."""
    owner_id = await db.scalar(select(User.id).where(User.username == owner_name))
    this = {"owner_id": owner_id, "grantee_id": user.id}
    if not declined:
        await db.execute(delete(DeclinedShare).filter_by(**this))
        await db.execute(update(LibraryShare).filter_by(**this).values(accepted=True))
    elif await db.scalar(select(LibraryShare.id).filter_by(**this)) is None:
        raise Refusal(404, "not_shared", "This library is not shared with you.")
    else:
        await db.execute(insert(DeclinedShare).values(**this).on_conflict_do_nothing())
        await db.execute(update(LibraryShare).filter_by(**this).values(accepted=False))
    await db.commit()


async def share_library_with(db: AsyncSession, owner: User, usernames: set[str]) -> None:
    """Offer the owner's library to exactly these accounts; who accepted it already goes on seeing it."""
    result = await db.execute(select(User).where(User.username.in_(usernames)))
    grantees = result.scalars().all()
    missing = usernames - {user.username for user in grantees}
    if missing:
        raise UnknownUsers(f"Unknown user(s): {', '.join(sorted(missing))}")

    grantees = [user for user in grantees if user.id != owner.id]
    await db.execute(
        delete(LibraryShare).where(
            LibraryShare.owner_id == owner.id, LibraryShare.grantee_id.not_in([user.id for user in grantees])
        )
    )
    if grantees:
        shares = [{"owner_id": owner.id, "grantee_id": user.id} for user in grantees]
        await db.execute(insert(LibraryShare).on_conflict_do_nothing(), shares)
    await db.commit()
