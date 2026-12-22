"""The dapi interface Gelbooru and Safebooru share: requests, errors and rows."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from .outbound import GELBOORU, gelbooru_credentials, retry_after, SAFEBOORU

USER_AGENT = "NekoBooru/1.0 (Gelbooru and Safebooru)"
DEFAULT_TIMEOUT = 10.0
# Gelbooru can take 20 s and more to answer when it is busy; a host that does
# not even accept the connection still fails fast.
GELBOORU_TIMEOUT = httpx.Timeout(30.0, connect=DEFAULT_TIMEOUT)
UPSTREAMS = {
    "gelbooru": ("Gelbooru", f"{GELBOORU}/index.php"),
    "safebooru": ("Safebooru", f"{SAFEBOORU}/index.php"),
}
CREDENTIALS_MISSING = "Gelbooru needs an API user id and key; save them in NekoBooru under Settings → Search and tags"


class UpstreamThrottled(RuntimeError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class UpstreamError(RuntimeError):
    """The site failed, could not be reached, or answered nonsense."""


def gelbooru_configured() -> bool:
    return gelbooru_credentials() is not None


def gelbooru_auth() -> dict[str, str]:
    credentials = gelbooru_credentials()
    if not credentials:
        raise PermissionError(CREDENTIALS_MISSING)
    user_id, api_key = credentials
    return {"user_id": user_id, "api_key": api_key}


def _unreachable(exc: httpx.HTTPError, site: str) -> UpstreamError:
    label = UPSTREAMS[site][0]
    if isinstance(exc, httpx.ReadTimeout):
        return UpstreamError(f"{label} is responding too slowly, try again later")
    return UpstreamError(f"{label} could not be reached")


def _checked(response: httpx.Response, site: str) -> httpx.Response:
    label = UPSTREAMS[site][0]
    status = response.status_code
    if site == "gelbooru" and status in {401, 403}:
        raise PermissionError("Gelbooru rejected the saved API credentials")
    if status in {429, 503}:
        raise UpstreamThrottled(
            f"{label} is rate limiting requests (HTTP {status})",
            retry_after(response.headers.get("retry-after")),
        )
    if status >= 400:
        raise UpstreamError(f"{label} returned HTTP {status}")
    return response


async def request(params: dict[str, str | int], timeout: float | httpx.Timeout, site: str) -> httpx.Response:
    # Credentials travel only inside httpx params - never formatted into a URL
    # string by this service - and outbound's httpx log filter redacts
    # api_key from the request line httpx logs.
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
        ) as client:
            response = await client.get(UPSTREAMS[site][1], params=params)
    except httpx.HTTPError as exc:
        raise _unreachable(exc, site) from exc
    return _checked(response, site)


def request_sync(params: dict[str, str | int], timeout: float | httpx.Timeout, site: str) -> httpx.Response:
    """:func:`request` for tagging, whose code is not async."""
    try:
        response = httpx.get(
            UPSTREAMS[site][1],
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.HTTPError as exc:
        raise _unreachable(exc, site) from exc
    return _checked(response, site)


async def fetch_json(
    params: dict[str, str | int], timeout: float | httpx.Timeout, *, site: str = "gelbooru", empty_ok: bool = False
):
    """The site's answer. A search without results is an empty body; ``empty_ok`` reads that as None."""
    return read_json(await request(params, timeout, site), site, empty_ok=empty_ok)


def read_json(response: httpx.Response, site: str, *, empty_ok: bool = False):
    if empty_ok and not response.content.strip():
        return None
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(
            f"{UPSTREAMS[site][0]} returned an invalid response (HTTP {response.status_code})"
        ) from exc


def rows(payload, key: str) -> list[dict]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    found = payload.get(key)
    if isinstance(found, dict):
        return [found]
    return [row for row in (found or []) if isinstance(row, dict)]


def tag_types(response: httpx.Response, site: str) -> dict[str, int]:
    """Tag name -> type number. Safebooru answers a tag query in XML even with ``json=1``."""
    if response.content.lstrip().startswith(b"<"):
        try:
            found = [node.attrib for node in ET.fromstring(response.content).iter("tag")]
        except ET.ParseError as exc:
            raise UpstreamError(f"{UPSTREAMS[site][0]} returned an invalid response") from exc
    else:
        found = rows(read_json(response, site, empty_ok=True), "tag")
    return {str(row["name"]): int(row.get("type") or 0) for row in found if row.get("name")}
