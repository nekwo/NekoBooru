"""Search result pages of Gelbooru and Safebooru, for the aggregated booru search.

Danbooru, e621 and Sankaku are searched straight from the browser. Gelbooru
and Safebooru send no CORS header (and Gelbooru's API key must stay on the
server), so their result pages are relayed here - as the raw rows the site
returned; the frontend adapters do all normalisation.
"""
from __future__ import annotations

import re
import time

import httpx

from .dapi import DEFAULT_TIMEOUT, GELBOORU_TIMEOUT, fetch_json, gelbooru_auth, request, rows

MAX_QUERY_CHARS = 500
MAX_PAGE = 500
DAPI_PAGE_SIZE = 42  # Gelbooru's and Safebooru's own page size, the relays' default limit
MAX_LIMIT = 100


def _clean_query(tags: str) -> str:
    query = " ".join(str(tags or "").split())
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError(f"Search query is longer than {MAX_QUERY_CHARS} characters")
    return query


def _check_paging(page: int, limit: int) -> None:
    if not 1 <= int(page) <= MAX_PAGE:
        raise ValueError(f"Page must be between 1 and {MAX_PAGE}")
    if not 1 <= int(limit) <= MAX_LIMIT:
        raise ValueError(f"Limit must be between 1 and {MAX_LIMIT}")


def _dapi_params(tags: str, page: int, limit: int) -> dict[str, str | int]:
    _check_paging(page, limit)
    return {
        "page": "dapi",
        "s": "post",
        "q": "index",
        "json": 1,
        "tags": _clean_query(tags),
        "limit": int(limit),
        "pid": int(page) - 1,
    }


def _gelbooru_total(payload) -> int | None:
    attributes = payload.get("@attributes") if isinstance(payload, dict) else None
    if not isinstance(attributes, dict):
        return None
    try:
        return int(attributes.get("count"))
    except (TypeError, ValueError):
        return None


async def gelbooru_search_page(
    tags: str,
    page: int,
    limit: int,
    *,
    timeout: float | httpx.Timeout = GELBOORU_TIMEOUT,
) -> dict:
    params = _dapi_params(tags, page, limit)
    payload = await fetch_json({**params, **gelbooru_auth()}, timeout, empty_ok=True)
    return {
        "site": "gelbooru",
        "page": int(page),
        "limit": int(limit),
        "total": _gelbooru_total(payload),
        "posts": rows(payload, "post"),
    }


# Safebooru's JSON carries no count, but its XML answer does: one limit=0
# request per tag string, remembered for a while so paging never repeats it.
SAFEBOORU_COUNT_TTL = 10 * 60
MAX_COUNT_CACHE = 256
_POSTS_COUNT = re.compile(rb"<posts\b[^>]*?\bcount=[\"'](\d{1,12})[\"']")
_safebooru_count_cache: dict[str, tuple[float, int]] = {}


async def _safebooru_total(query: str, timeout: float) -> int | None:
    now = time.monotonic()
    cached = _safebooru_count_cache.get(query)
    if cached and now - cached[0] < SAFEBOORU_COUNT_TTL:
        return cached[1]
    params = {"page": "dapi", "s": "post", "q": "index", "tags": query, "limit": 0}
    try:
        response = await request(params, timeout, "safebooru")
    except RuntimeError:
        return None  # a missing count never fails the search
    match = _POSTS_COUNT.search(response.content or b"")
    if not match:
        return None
    if len(_safebooru_count_cache) >= MAX_COUNT_CACHE:
        for key, (stamp, _) in list(_safebooru_count_cache.items()):
            if now - stamp >= SAFEBOORU_COUNT_TTL:
                del _safebooru_count_cache[key]
        if len(_safebooru_count_cache) >= MAX_COUNT_CACHE:
            _safebooru_count_cache.clear()
    total = int(match.group(1))
    _safebooru_count_cache[query] = (now, total)
    return total


async def safebooru_search_page(tags: str, page: int, limit: int, *, timeout: float = DEFAULT_TIMEOUT) -> dict:
    params = _dapi_params(tags, page, limit)
    payload = await fetch_json(params, timeout, site="safebooru", empty_ok=True)
    posts = [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []
    # Asked only after the page succeeded, so a throttled site gets no extra request.
    total = await _safebooru_total(str(params["tags"]), timeout)
    return {"site": "safebooru", "page": int(page), "limit": int(limit), "total": total, "posts": posts}
