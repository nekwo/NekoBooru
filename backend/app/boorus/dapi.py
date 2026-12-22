"""The dapi interface Gelbooru and Safebooru share: requests, errors and rows."""
from __future__ import annotations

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


async def request(params: dict[str, str | int], timeout: float | httpx.Timeout, site: str) -> httpx.Response:
    # Credentials travel only inside httpx params - never formatted into a URL
    # string by this service - and outbound's httpx log filter redacts
    # api_key from the request line httpx logs.
    label, url = UPSTREAMS[site]
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
        ) as client:
            response = await client.get(url, params=params)
    except httpx.ReadTimeout as exc:
        raise UpstreamError(f"{label} is responding too slowly, try again later") from exc
    except httpx.HTTPError as exc:
        raise UpstreamError(f"{label} could not be reached") from exc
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


async def fetch_json(
    params: dict[str, str | int], timeout: float | httpx.Timeout, *, site: str = "gelbooru", empty_ok: bool = False
):
    """The site's answer. A search without results is an empty body; ``empty_ok`` reads that as None."""
    response = await request(params, timeout, site)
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
