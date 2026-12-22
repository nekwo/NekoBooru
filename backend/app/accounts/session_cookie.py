"""The cookie that keeps a browser signed in."""
from __future__ import annotations

from fastapi import Request, Response

from ..core import came_over_https, settings
from .current_user import SESSION_COOKIE_NAME

_MAX_AGE = settings.session_ttl_days * 24 * 60 * 60


def set_session_cookie(request: Request, response: Response, session_id: str) -> None:
    response.set_cookie(SESSION_COOKIE_NAME, session_id, max_age=_MAX_AGE, **_rules(request))


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, **_rules(request))


def _rules(request: Request) -> dict:
    """The same for setting and clearing it: browsers keep a Secure cookie that a plain one would replace."""
    secure = settings.session_cookie_secure or came_over_https(request)
    return {"httponly": True, "samesite": "lax", "secure": secure, "path": "/"}
