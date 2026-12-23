"""The HTTP client for addresses users paste, which reaches public hosts only.

Redirects are checked like the first address, and the connection itself is
checked too, because a name may resolve to something else the second time.
"""
from __future__ import annotations

import asyncio
import zlib

import httpcore
import httpx

from ..public_addresses import PrivateAddressError, check_public_url, proxy_for, refuse_private

_test_transport: httpx.AsyncBaseTransport | None = None  # tests swap in an httpx.MockTransport


class _PublicBackend(httpcore.AsyncNetworkBackend):
    """Checks the address a connection really reached before anything is sent over it."""

    def __init__(self):
        self._backend = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        stream = await self._backend.connect_tcp(host, port, timeout, local_address, socket_options)
        try:
            refuse_private(host, [stream.get_extra_info("server_addr")[0]])
        except PrivateAddressError as exc:
            await stream.aclose()
            raise httpcore.ConnectError(str(exc)) from exc
        return stream

    async def sleep(self, seconds):
        await self._backend.sleep(seconds)


class _PublicTransport(httpx.AsyncBaseTransport):
    """httpx calls this once per hop, so a redirect is checked like the first address."""

    def __init__(self, connections: int):
        self._connections = connections
        self._transports: dict[str | None, httpx.AsyncHTTPTransport] = {}

    def _transport(self, proxy: str | None) -> httpx.AsyncHTTPTransport:
        if proxy not in self._transports:
            transport = httpx.AsyncHTTPTransport(proxy=proxy, limits=httpx.Limits(max_connections=self._connections))
            if proxy is None:
                transport._pool = httpcore.AsyncConnectionPool(
                    ssl_context=httpx.create_ssl_context(),
                    max_connections=self._connections,
                    network_backend=_PublicBackend(),
                )
            self._transports[proxy] = transport
        return self._transports[proxy]

    async def handle_async_request(self, request):
        try:
            await asyncio.to_thread(check_public_url, str(request.url))
        except PrivateAddressError as exc:
            raise httpx.ConnectError(str(exc), request=request) from exc
        transport = self._transport(proxy_for(request.url.scheme, request.url.host))
        return await transport.handle_async_request(request)

    async def aclose(self):
        for transport in self._transports.values():
            await transport.aclose()


def public_client(
    timeout: float | httpx.Timeout, *, follow_redirects: bool = True, connections: int = 10
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=_test_transport or _PublicTransport(connections), follow_redirects=follow_redirects, timeout=timeout
    )


async def read_whole(response: httpx.Response, most_bytes: int) -> bytes:
    """The body of an answer that is still open, unpacked. Never more of it is held than a little past the limit.

    To be asked for with ``Accept-Encoding: gzip``. Raises httpx.DecodingError when it is too large, or packed in another way.
    """
    body = b""
    async for chunk in response.stream:
        body += chunk
        if len(body) > most_bytes:
            raise httpx.DecodingError("the answer is too large")
    encoding = response.headers.get("content-encoding", "identity").lower()
    if encoding == "gzip":
        return _unpacked(body, most_bytes)
    if encoding != "identity":
        raise httpx.DecodingError(f"packed as {encoding[:20]}")
    return body


def _unpacked(packed: bytes, most_bytes: int) -> bytes:
    try:
        body = zlib.decompressobj(31).decompress(packed, most_bytes + 1)
    except zlib.error as exc:
        raise httpx.DecodingError("damaged") from exc
    if len(body) > most_bytes:
        raise httpx.DecodingError("the answer is too large")
    return body
