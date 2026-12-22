"""Answering only what came through the CDN in front of this server."""
from __future__ import annotations

import hmac

from starlette.responses import JSONResponse

from ..core import settings

_HEADER = b"x-origin-secret"
# Asked directly by whatever watches over the server; they tell nothing about anyone.
_OPEN_TO_ALL = {"/api/health", "/api/health/ready"}


class RequireOriginSecret:
    """With NEKO_ORIGIN_SECRET set, answers 403 to a request without it in ``X-Origin-Secret``."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        secret = settings.origin_secret.get_secret_value().encode()
        if scope["type"] == "http" and secret and scope["path"] not in _OPEN_TO_ALL:
            given = next((value for name, value in scope["headers"] if name == _HEADER), b"")
            if not hmac.compare_digest(given, secret):
                await JSONResponse({"detail": "Forbidden"}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
