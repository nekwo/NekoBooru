"""How much a request may bring, so that nobody fills the memory with one."""
from __future__ import annotations

import re

from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from ..accounts import Refusal, get_current_user

_MB = 1024 * 1024
# The ids of 100,000 selected posts are 0.8 MB.
_MOST = 2 * _MB
# A pool of 100,000 posts from the phone is 6.7 MB of hashes; Danbooru has some 50,000 aliases.
_MOST_IN_A_LONG_LIST = 8 * _MB
_LONG_LISTS = {
    ("POST", "/api/sync/push"),
    ("POST", "/api/tag-aliases/danbooru-sync/apply"),
    ("POST", "/api/settings/ytdlp-cookies"),
}
# FastAPI reads a body before it looks at who is asking. A stranger has no more to send than a form.
_MOST_FROM_A_STRANGER = 256 * 1024
# These take files. They look at who is asking first, then read bit by bit, up to limits of their own.
_FILES = re.compile(
    r"POST /api/uploads|PUT /api/uploads/pieces/[^/]+|PUT /api/upload-jobs/[^/]+/content|POST /api/auto-tags/infer"
)


class LimitBody:
    """Answers 413 to a request with too large a body: before reading any of it when it says how
    large it is, else as soon as too much has come."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or _FILES.fullmatch(f"{scope['method']} {scope['path']}"):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        limit = _MOST_IN_A_LONG_LIST if (scope["method"], scope["path"]) in _LONG_LISTS else _MOST
        signed_in = False
        received = 0

        async def check(size: int) -> None:
            nonlocal signed_in
            if size > limit:
                raise Refusal(413, "body_too_large", f"This is more than the {limit // _MB} MB that one request may send here.")
            if size > _MOST_FROM_A_STRANGER and not signed_in:
                await get_current_user(request)  # raises 401
                signed_in = True

        async def receive_within_limit():
            nonlocal received
            message = await receive()
            received += len(message.get("body") or b"")
            await check(received)
            return message

        declared = request.headers.get("content-length", "")
        try:
            await check(int(declared) if declared.isdigit() else 0)
        except HTTPException as refused:
            await JSONResponse({"detail": refused.detail}, status_code=refused.status_code)(scope, receive, send)
            return
        await self.app(scope, receive_within_limit, send)
