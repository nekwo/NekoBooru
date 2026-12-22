"""What every answer says about keeping it."""
from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

# An API answer is for one account: no browser, proxy or CDN may hold on to it.
_KEEP_NOWHERE = "private, no-store"


class AnswerHeaders:
    """Adds them where the answer has none of its own. The outermost layer, so refusals and errors get them too."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_with_headers(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(raw=list(message["headers"]))
                if scope["path"].startswith("/api/"):
                    headers.setdefault("cache-control", _KEEP_NOWHERE)
                message = {**message, "headers": headers.raw}
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            # Starlette's own answer to a crash is made outside every middleware.
            if not started:
                await JSONResponse({"detail": "Internal Server Error"}, status_code=500)(scope, receive, send_with_headers)
            raise
