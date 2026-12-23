"""Refusing what another website asks for with the cookie of somebody who is signed in here."""
from __future__ import annotations

from urllib.parse import urlsplit

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse

from ..accounts import SESSION_COOKIE_NAME
from ..core import address_asked, settings

_ONLY_READ = {"GET", "HEAD", "OPTIONS"}
_REFUSED = {
    "detail": {
        "code": "other_site",
        "message": "This came from another website, so it was not done. If this is NekoBooru's own page, the proxy in "
        "front of the server has to pass on the Host header, or its address has to be in NEKO_CORS_ORIGINS.",
    }
}


class RefuseOtherSites:
    """Answers 403 to a change that a browser sends from another site's page and signs with our cookie.

    The cookie's SameSite=Lax does not stop another port or subdomain of the same address. Requests
    with a token stay as they are: no page can add one without asking first, which CORS answers.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in _ONLY_READ and _from_another_site(HTTPConnection(scope)):
            await JSONResponse(_REFUSED, status_code=403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _from_another_site(request: HTTPConnection) -> bool:
    with_token = request.headers.get("authorization", "").lower().startswith("bearer ")
    if with_token or SESSION_COOKIE_NAME not in request.cookies:
        return False
    origin = request.headers.get("origin")
    if origin in settings.cors_origin_list:
        return False
    # What the browser says itself also holds behind a proxy that changes the Host header.
    if site := request.headers.get("sec-fetch-site"):
        return site not in {"same-origin", "none"}
    # Without the scheme: a proxy that is not trusted may be the one that does HTTPS.
    return origin is not None and urlsplit(origin).netloc != urlsplit(address_asked(request)).netloc
