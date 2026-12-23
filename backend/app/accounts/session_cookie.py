"""The cookies of a browser: the one that keeps it signed in, and the one that tells it from a stranger."""
from __future__ import annotations

import hashlib
import hmac

from fastapi import Request, Response

from ..core import came_over_https, settings
from ..models import User
from .current_user import SESSION_COOKIE_NAME

_MAX_AGE = settings.session_ttl_days * 24 * 60 * 60
_BEEN_HERE = "neko_been_here"
_BEEN_HERE_MAX_AGE = 365 * 24 * 60 * 60


def set_session_cookie(request: Request, response: Response, session_id: str, user: User) -> None:
    response.set_cookie(SESSION_COOKIE_NAME, session_id, max_age=_MAX_AGE, **_rules(request))
    response.set_cookie(_BEEN_HERE, _been_here(user), max_age=_BEEN_HERE_MAX_AGE, **_rules(request))


def claims_to_have_been_here(request: Request) -> bool:
    return _BEEN_HERE in request.cookies


def has_been_here(request: Request, user: User | None) -> bool:
    """Whether this browser signed in to the account before, since its password was last changed.

    It lets nobody in: such a browser is only not slowed by what strangers guess.
    """
    given = request.cookies.get(_BEEN_HERE, "")
    return user is not None and hmac.compare_digest(given.encode(), _been_here(user).encode())


def _been_here(user: User) -> str:
    # Nobody outside knows the stored hash, and it changes with the password.
    return hmac.new(user.password_hash.encode(), b"been here", hashlib.sha256).hexdigest()


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, **_rules(request))


def _rules(request: Request) -> dict:
    """The same for setting and clearing one: browsers keep a Secure cookie that a plain one would replace."""
    secure = settings.session_cookie_secure or came_over_https(request)
    return {"httponly": True, "samesite": "lax", "secure": secure, "path": "/"}
