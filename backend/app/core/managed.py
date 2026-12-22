"""A server run from outside, by a container for example, leaves its own upkeep to whoever runs it."""
from __future__ import annotations

from fastapi import HTTPException

from .config import settings


def refuse_when_managed(what: str) -> None:
    """Answer 403 to a request for upkeep such as "update itself" on a managed server."""
    if settings.managed:
        message = f"This server is managed from outside, for example by a container, so NekoBooru cannot {what} here."
        raise HTTPException(status_code=403, detail={"code": "managed", "message": message})
