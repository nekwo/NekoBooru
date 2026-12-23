"""What an account may do: one tick each, set by an admin on the Users page."""
from __future__ import annotations

from fastapi import Depends
from sqlalchemy import select

from ..models import User
from .booru_access import booru_search_allowed, refuse_boorus
from .current_user import get_current_user
from .lookup_db import in_lookup_session
from .refusals import NotAllowed
from .server_library import ServerLibrary

BROWSE_BOORUS, DOWNLOAD_LINKS, USE_AI = "browseBoorus", "downloadLinks", "useAi"
ADD_TO_SERVER_LIBRARY = "addToServerLibrary"

_COLUMNS = {
    BROWSE_BOORUS: User.can_browse_boorus,
    DOWNLOAD_LINKS: User.can_download_links,
    USE_AI: User.can_use_ai,
    ADD_TO_SERVER_LIBRARY: User.can_add_to_server_library,
}
_REFUSALS = {
    DOWNLOAD_LINKS: "An admin has not allowed this account to have the server download links.",
    USE_AI: "An admin has not allowed this account to use the AI.",
}


def usual_ticks() -> dict[str, bool]:
    """The ticks of an account nobody decided anything about."""
    return {tick: column.default.arg for tick, column in _COLUMNS.items()}


def ticks(user: User) -> dict[str, bool]:
    """The ticks as they are set."""
    return {tick: bool(getattr(user, column.key)) for tick, column in _COLUMNS.items()}


def what_it_may(user: User, server: ServerLibrary | None) -> dict[str, bool]:
    """The ticks as they work out for this account, the server's own switches included."""
    return {
        **ticks(user),
        BROWSE_BOORUS: booru_search_allowed(user),
        ADD_TO_SERVER_LIBRARY: server is not None and server.may_add(user),
    }


def set_ticks(user: User, wanted: dict[str, bool]) -> list[str]:
    """Set these and leave the others; returns the ones that changed."""
    # Not yet saved, an account has none of them set either way.
    changed = [tick for tick, on in wanted.items() if getattr(user, _COLUMNS[tick].key) is not on]
    for tick in changed:
        setattr(user, _COLUMNS[tick].key, wanted[tick])
    return changed


def check_may(user: User, tick: str) -> None:
    """Raise unless this account has the tick."""
    if getattr(user, _COLUMNS[tick].key):
        return
    if tick == BROWSE_BOORUS:
        refuse_boorus(user)
    raise NotAllowed(_REFUSALS[tick])


async def may_still(user_id: int | None, tick: str) -> bool:
    """Whether the account has the tick now, for work that was asked for earlier."""
    found = select(_COLUMNS[tick]).where(User.id == user_id, User.is_active.is_(True))
    return bool(await in_lookup_session(lambda db: db.scalar(found)))


async def require_links(current_user: User = Depends(get_current_user)) -> User:
    check_may(current_user, DOWNLOAD_LINKS)
    return current_user


async def require_ai(current_user: User = Depends(get_current_user)) -> User:
    check_may(current_user, USE_AI)
    return current_user
