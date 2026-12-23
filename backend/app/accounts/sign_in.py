"""Letting someone in with a name and a password, and how often that may be tried."""
from __future__ import annotations

from collections import OrderedDict

from fastapi import HTTPException, Request
from sqlalchemy import select

from ..core import AttemptLimit, SpacedAttempts, take_turn, visitor_network
from ..models import User
from .lookup_db import in_lookup_session
from .passwords import password_matches
from .session_cookie import claims_to_have_been_here, has_been_here

# One stranger is stopped by their address. Against guessing from many addresses at once each
# account's attempts are spaced out, to one in 4 seconds, which slows the owner but keeps
# nobody out. Whoever signed in to an account from an address, or with this browser, before does
# not wait for strangers.
_BY_ADDRESS = AttemptLimit(10, forget_every=60)
_BY_NAME = SpacedAttempts(25, forget_every=30)
_BY_KNOWN_VISITOR = AttemptLimit(10, forget_every=60)
# Someone at a browser left signed in; what strangers do elsewhere does not count here.
_OWN_PASSWORD = AttemptLimit(10, forget_every=60)

_MOST_KNOWN = 10_000
_known: OrderedDict[tuple[str, str], None] = OrderedDict()


async def check_sign_in(request: Request, username: str, password: str) -> User:
    """The account these belong to. A wrong password and a name nobody has get the same answer."""
    name = username.strip()
    visitor = visitor_network(request)
    known = (name, visitor) if (name, visitor) in _known else None
    if known is None and claims_to_have_been_here(request) and has_been_here(request, await _account(name)):
        known = (name, "a browser")  # whatever address it comes from
    if known:
        attempt = await take_turn((_BY_KNOWN_VISITOR, known))
    else:
        failed_before = _BY_ADDRESS.failures(visitor)
        attempt = await take_turn((_BY_ADDRESS, visitor))
        await _BY_NAME.wait_for_turn(name, failed_before)
    # Read and let go of the database first: the check that follows is slow on purpose.
    user = await _account(name)
    if not await password_matches(password, user.password_hash if user else None) or user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    attempt.succeeded()
    if known is None:
        _BY_NAME.succeeded(name)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been deactivated")
    _remember(name, visitor)
    return user


async def _account(name: str) -> User | None:
    return await in_lookup_session(lambda db: db.scalar(select(User).where(User.username == name)))


async def check_own_password(user: User, password: str) -> None:
    """That whoever is signed in also knows the password."""
    attempt = await take_turn((_OWN_PASSWORD, user.id))
    if not await password_matches(password, user.password_hash):
        # Not 401, which clients take for a lost session.
        raise HTTPException(
            status_code=403, detail={"code": "wrong_password", "message": "That is not your current password."}
        )
    attempt.succeeded()


def _remember(name: str, visitor: str) -> None:
    _known[name, visitor] = None
    _known.move_to_end((name, visitor))
    if len(_known) > _MOST_KNOWN:
        _known.popitem(last=False)
