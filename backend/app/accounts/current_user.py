from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session as DbSession

from ..models import User
from .auth import get_api_token_user, get_session_user
from .lookup_db import in_lookup_session

SESSION_COOKIE_NAME = "neko_session"

T = TypeVar("T")


def bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else None


async def get_current_user(request: Request) -> User:
    """Resolve the logged-in user from a session cookie or a bearer token.

    Uses its own short-lived session rather than ``Depends(get_db)``, which
    would otherwise stay open (via FastAPI's per-request dependency caching)
    for the whole request - including while an endpoint that never even
    declares a ``db`` parameter itself calls into a service that opens its
    *own* separate session (e.g. ai/jobs.py's preview_post/apply_post),
    which deadlocks SQLite with "database is locked". Closing this one before
    the endpoint body runs avoids ever holding two connections open at once.
    """
    return await for_signed_in_user(request, lambda _db, user: user)


async def for_signed_in_user(request: Request, work: Callable[[DbSession, User], T]) -> T:
    """What ``work`` returns for whoever is asking, found in the same trip that checks who that is.

    For the requests a page makes by the hundred. ``work`` runs in a worker
    thread, must be quick and must not write.
    """
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    token = bearer_token(request)

    def check_then_work(db: DbSession) -> T:
        user = get_session_user(db, session_id) if session_id else None
        if user is None and token is not None:
            user = get_api_token_user(db, token)
        if user is None:
            raise HTTPException(status_code=401, detail="Not authenticated")
        return work(db, user)

    return await in_lookup_session(check_then_work)


async def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin only")
    return current_user
