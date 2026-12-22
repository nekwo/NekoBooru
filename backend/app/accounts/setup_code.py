"""The code that shows whoever creates the first account to be the one who runs the server."""
from __future__ import annotations

import hmac
import logging
import secrets
from functools import cache

from fastapi import HTTPException, Request

from ..core import AttemptLimit, bound_to_loopback, came_through_a_proxy, settings, take_turn, visitor_network

logger = logging.getLogger(__name__)

_BY_ADDRESS = AttemptLimit(10, forget_every=60)
_BY_EVERYONE = AttemptLimit(50, forget_every=30)


def setup_code_needed(request: Request) -> bool:
    """Whether anyone but the person at this computer could be asking. For a server without accounts."""
    needed = bool(settings.setup_code) or not bound_to_loopback() or came_through_a_proxy(request)
    if needed:
        _code()  # in the log by the time the page asks for it
    return needed


async def check_setup_code(request: Request, given: str) -> None:
    attempt = await take_turn((_BY_ADDRESS, visitor_network(request)), (_BY_EVERYONE, ""))
    if not hmac.compare_digest(given.strip().encode(), _code().encode()):
        raise HTTPException(
            status_code=403,
            detail={"code": "setup_code_wrong", "message": "That is not the setup code. It is in the server's log."},
        )
    attempt.succeeded()


def _code() -> str:
    return settings.setup_code.strip() or _random_code()


@cache
def _random_code() -> str:
    code = secrets.token_hex(8)
    logger.warning("This server has no account yet. Creating the first one asks for this setup code: %s", code)
    return code
