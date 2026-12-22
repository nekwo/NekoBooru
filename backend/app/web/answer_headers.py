"""What every answer says about keeping it and about what a browser may do with it."""
from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

from ..core import settings
from ..media import CDN_PATH
from .browser_policy import NO_FRAMES, NOTHING_RUNS

# An API answer is for one account: no browser, proxy or CDN may hold on to it.
_KEEP_NOWHERE = "private, no-store"
_PROTECTIONS = {
    "content-security-policy": NOTHING_RUNS,  # the web app's own page brings a wider one
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    # Danbooru's and e621's hosts refuse a picture or video asked for without a referrer; the
    # images of boorus that refuse ours say "no-referrer" themselves (imageReferrerPolicy).
    "referrer-policy": "strict-origin-when-cross-origin",
}
_HTTPS_ONLY = "max-age=31536000"
# FastAPI's own pages load their scripts from a CDN.
_API_DOCS = {"/docs", "/redoc"}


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
                if scope["path"].startswith(CDN_PATH):
                    _for_any_page(headers)
                if settings.api_docs and scope["path"] in _API_DOCS:
                    headers["content-security-policy"] = NO_FRAMES
                for name, value in _PROTECTIONS.items():
                    headers.setdefault(name, value)
                if settings.https_only:
                    headers["strict-transport-security"] = _HTTPS_ONLY
                message = {**message, "headers": headers.raw}
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            # Starlette's own answer to a crash is made outside every middleware.
            if not started:
                await JSONResponse({"detail": "Internal Server Error"}, status_code=500)(scope, receive, send_with_headers)
            raise


def _for_any_page(headers: MutableHeaders) -> None:
    """The CDN keeps one copy for every page: it must not name the origin of the first one that asked."""
    for name in ("access-control-allow-credentials", "access-control-expose-headers", "vary"):
        if name in headers:
            del headers[name]
    headers["access-control-allow-origin"] = "*"
