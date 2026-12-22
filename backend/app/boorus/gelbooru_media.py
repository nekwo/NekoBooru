"""Relaying Gelbooru's thumbnails, samples and originals to the browser."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit, urlunsplit

import httpx

from .dapi import USER_AGENT
from .outbound import GELBOORU

# Gelbooru's CDN redirects every referer but gelbooru.com to hotlink.php, and
# a page cannot choose its own Referer, so the browser shows Gelbooru media
# through this relay. Only Gelbooru's own media hosts and paths, https only.
GELBOORU_MEDIA_HOST = re.compile(r"^(?:img\d*|video-cdn\d*)\.gelbooru\.com$")
GELBOORU_MEDIA_PATHS = ("/thumbnails/", "/samples/", "/images/")
GELBOORU_REFERER = f"{GELBOORU}/"
MEDIA_TIMEOUT = 30.0
MEDIA_HEADERS = ("content-type", "content-length", "content-range", "accept-ranges", "etag", "last-modified")
_media_transport: httpx.AsyncBaseTransport | None = None  # tests swap in an httpx.MockTransport
# One pooled client for every relayed file: building one costs ~400 ms (the CA
# bundle) on the event loop plus a fresh TLS handshake, which queued a page of
# thumbnails behind each other. Rebuilt only for another loop or transport.
MEDIA_LIMITS = httpx.Limits(max_connections=16, max_keepalive_connections=8, keepalive_expiry=60)
_media_client: httpx.AsyncClient | None = None
_media_client_key: tuple[int, int] | None = None


def gelbooru_media_url(url: str) -> str:
    """The URL itself when it is Gelbooru media, else ValueError."""
    parsed = urlsplit(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not GELBOORU_MEDIA_HOST.match(host) or parsed.port or parsed.username:
        raise ValueError("Only Gelbooru media URLs can be relayed")
    segments = parsed.path.split("/")
    if (
        not parsed.path.startswith(GELBOORU_MEDIA_PATHS)
        or any(segment in {".", ".."} for segment in segments)
        or "%2e" in parsed.path.lower()
        or "\\" in parsed.path
    ):
        raise ValueError("Only Gelbooru media URLs can be relayed")
    return urlunsplit(("https", host, parsed.path, parsed.query, ""))


def _shared_media_client() -> httpx.AsyncClient:
    global _media_client, _media_client_key
    key = (id(asyncio.get_running_loop()), id(_media_transport))
    if _media_client is None or _media_client.is_closed or _media_client_key != key:
        _media_client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT, "Referer": GELBOORU_REFERER},
            timeout=MEDIA_TIMEOUT,
            follow_redirects=False,
            limits=MEDIA_LIMITS,
            transport=_media_transport,
        )
        _media_client_key = key
    return _media_client


async def open_gelbooru_media(url: str, byte_range: str | None) -> httpx.Response:
    """A streamed GET of Gelbooru media with its referer; the caller closes the response."""
    client = _shared_media_client()
    request = client.build_request("GET", url, headers={"Range": byte_range} if byte_range else None)
    return await client.send(request, stream=True)


async def close_media_client() -> None:
    global _media_client, _media_client_key
    if _media_client is not None:
        await _media_client.aclose()
    _media_client, _media_client_key = None, None
