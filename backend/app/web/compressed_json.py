"""Sending long lists compressed to other machines."""
from __future__ import annotations

import gzip
from ipaddress import ip_address

from starlette.datastructures import Headers, MutableHeaders

_COMPRESS_FROM_BYTES = 2048
# A post list shrinks to a twelfth at the fastest level already, in about 2 ms.
_LEVEL = 1


class CompressJson:
    """Compresses JSON answers, whole ones only: pictures, video, progress streams and files pass untouched.

    A browser on this computer gets them as they are: there is no network to
    save, so compressing would only add its own time.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or "gzip" not in Headers(scope=scope).get("accept-encoding", "")
            or _is_this_computer(scope.get("client"))
        ):
            await self.app(scope, receive, send)
            return

        held = None  # the start of a JSON answer, until its body is known

        async def send_compressed(message):
            nonlocal held
            if message["type"] == "http.response.start":
                headers = Headers(raw=message["headers"])
                if headers.get("content-type", "").startswith("application/json") and "content-encoding" not in headers:
                    held = message
                    return
            elif held is not None:
                start, held = held, None
                headers = MutableHeaders(raw=start["headers"])
                headers.add_vary_header("Accept-Encoding")
                body = message.get("body", b"")
                if len(body) >= _COMPRESS_FROM_BYTES and not message.get("more_body"):
                    body = gzip.compress(body, _LEVEL)
                    headers["content-encoding"] = "gzip"
                    headers["content-length"] = str(len(body))
                    message = {**message, "body": body}
                await send({**start, "headers": headers.raw})
            await send(message)

        await self.app(scope, receive, send_compressed)


def _is_this_computer(client) -> bool:
    try:
        return ip_address(client[0]).is_loopback
    except (TypeError, ValueError):
        return False
