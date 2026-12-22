"""Letting someone in with a name and a password, and how often that may be tried."""
from __future__ import annotations

from collections import OrderedDict

from fastapi import HTTPException, Request
from sqlalchemy import select

from ..core import AttemptLimit, take_turn, visitor_network
from ..models import User
from .lookup_db import in_lookup_session
from .passwords import password_matches

# One stranger is stopped by their address long before the account's own limit, which is
# for guessing from many addresses at once. That one would also refuse the owner, so
# whoever signed in to an account from an address before is counted apart from strangers.
_BY_ADDRESS = AttemptLimit(10, forget_every=60)
_BY_NAME = AttemptLimit(50, forget_every=30)
_BY_KNOWN_VISITOR = AttemptLimit(10, forget_every=60)
# Someone at a browser left signed in; what strangers do elsewhere does not count here.
_OWN_PASSWORD = AttemptLimit(10, forget_every=60)

_MOST_KNOWN = 10_000
_known: OrderedDict[tuple[str, str], None] = OrderedDict()


async def check_sign_in(request: Request, username: str, password: str) -> User:
    """The account these belong to. A wrong password and a name nobody has get the same answer."""
    name = username.strip()
    visitor = visitor_network(request)
    if (name, visitor) in _known:
        attempt = await take_turn((_BY_KNOWN_VISITOR, (name, visitor)))
    else:
        attempt = await take_turn((_BY_ADDRESS, visitor), (_BY_NAME, name))
    # Read and let go of the database first: the check that follows is slow on purpose.
    user = await in_lookup_session(lambda db: db.scalar(select(User).where(User.username == name)))
    if not await password_matches(password, user.password_hash if user else None) or user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    attempt.succeeded()
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been deactivated")
    _remember(name, visitor)
    return user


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
