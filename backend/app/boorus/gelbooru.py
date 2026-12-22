"""The saved Gelbooru account, and what a one-click import needs from a Gelbooru post."""
from __future__ import annotations

import html
import time

import httpx

from ..core import settings, SettingsManager
from . import suggest
from .outbound import GELBOORU, gelbooru_credentials

USER_AGENT = "NekoBooru/1.0 (Gelbooru original importer)"
DEFAULT_TIMEOUT = 10.0
# Gelbooru can take 20 s and more to answer when it is busy; a host that does
# not even accept the connection still fails fast. search uses it too.
GELBOORU_TIMEOUT = httpx.Timeout(30.0, connect=DEFAULT_TIMEOUT)
TAG_TYPE_TO_CATEGORY = {
    0: "general",
    1: "artist",
    3: "copyright",
    4: "character",
    5: "meta",
    6: "meta",
}


def save_gelbooru_credentials(user_id: str, api_key: str) -> None:
    user_id = str(user_id or "").strip()
    api_key = str(api_key or "").strip()
    if not user_id.isdigit() or int(user_id) <= 0:
        raise ValueError("Gelbooru user ID must be a positive number")
    if not api_key:
        raise ValueError("Gelbooru API key cannot be empty")
    SettingsManager(settings.config_file).set_gelbooru_credentials(user_id, api_key)
    suggest.clear_cache()


def delete_gelbooru_credentials() -> None:
    SettingsManager(settings.config_file).delete_gelbooru_credentials()
    suggest.clear_cache()


def _rows(payload, key: str) -> list[dict]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    rows = payload.get(key)
    if isinstance(rows, dict):
        return [rows]
    return [row for row in (rows or []) if isinstance(row, dict)]


async def _fetch_json(params: dict[str, str | int], timeout: float | httpx.Timeout):
    # outbound installs an httpx logging filter that redacts api_key. Use
    # params separately as well, so credentials never become a string built or
    # logged by this service. httpx's CA bundle is also more reliable than the
    # host Python urllib trust chain on Windows.
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
        ) as client:
            response = await client.get(f"{GELBOORU}/index.php", params=params)
    except httpx.ReadTimeout as exc:
        raise RuntimeError("Gelbooru is responding too slowly, try again later") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError("Gelbooru could not be reached") from exc
    if response.status_code in {401, 403}:
        raise PermissionError("Gelbooru rejected the saved API credentials")
    if response.status_code >= 400:
        raise RuntimeError(f"Gelbooru returned HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError("Gelbooru returned an invalid response") from exc


def _auth_params() -> dict[str, str]:
    credentials = gelbooru_credentials()
    if not credentials:
        raise PermissionError("Gelbooru API credentials are not configured in NekoBooru Settings")
    user_id, api_key = credentials
    return {"user_id": user_id, "api_key": api_key}


def _safety(rating: str) -> str:
    value = str(rating or "").strip().lower()
    if value in {"e", "explicit"}:
        return "unsafe"
    if value in {"q", "questionable", "s", "sensitive"}:
        return "sketchy"
    return "safe"


async def gelbooru_post_for_import(post_id: int, *, timeout: float | httpx.Timeout = GELBOORU_TIMEOUT) -> dict:
    """Return the exact file URL and source-provided tags for one Gelbooru post."""
    if post_id <= 0:
        raise ValueError("Invalid Gelbooru post ID")
    auth = _auth_params()
    payload = await _fetch_json(
        {
            "page": "dapi",
            "s": "post",
            "q": "index",
            "json": 1,
            "id": post_id,
            **auth,
        },
        timeout,
    )
    posts = _rows(payload, "post")
    if not posts:
        raise LookupError("Gelbooru post was not found")
    post = posts[0]
    file_url = str(post.get("file_url") or "").strip()
    if not file_url.startswith(("http://", "https://")):
        raise LookupError("Gelbooru did not return an original file URL")

    tags = _post_tags(post)
    categories = await _tag_categories(tags, auth, timeout)
    return _import_payload(post, post_id, file_url, tags, categories)


def _decoded(value) -> str:
    # The Gelbooru engine's dapi HTML-escapes text fields (girls&#039;_frontline,
    # &gt;_&lt;); unescaping text that was never escaped leaves it as it is.
    return html.unescape(str(value or ""))


def _post_tags(post: dict) -> list[str]:
    return list(dict.fromkeys(_decoded(post.get("tags")).split()))


# Tag types change rarely, and a search page repeats most of its tags from
# post to post and page to page, so they are remembered for a day.
_TAG_CATEGORY_TTL = 24 * 60 * 60
_tag_category_cache: dict[str, tuple[float, str]] = {}


async def _tag_categories(tags: list[str], auth: dict[str, str], timeout: float | httpx.Timeout) -> dict[str, str]:
    now = time.monotonic()
    categories = {tag: "general" for tag in tags}
    unknown = []
    for tag in categories:
        cached = _tag_category_cache.get(tag)
        if cached and now - cached[0] < _TAG_CATEGORY_TTL:
            categories[tag] = cached[1]
        else:
            unknown.append(tag)
    # Keep each request URL bounded; posts with hundreds of tags still receive
    # every tag even if category enrichment for a later chunk fails.
    for offset in range(0, len(unknown), 80):
        chunk = unknown[offset:offset + 80]
        try:
            tag_payload = await _fetch_json(
                {
                    "page": "dapi",
                    "s": "tag",
                    "q": "index",
                    "json": 1,
                    "limit": len(chunk),
                    "names": " ".join(chunk),
                    **auth,
                },
                timeout,
            )
        except RuntimeError:
            continue
        for row in _rows(tag_payload, "tag"):
            name = _decoded(row.get("name") or row.get("tag")).strip()
            category = TAG_TYPE_TO_CATEGORY.get(int(row.get("type") or 0))
            if name in categories and category:
                categories[name] = category
                _tag_category_cache[name] = (now, category)
    return categories


def _import_payload(post: dict, post_id: int, file_url: str, tags: list[str], categories: dict[str, str]) -> dict:
    tags = list(tags)
    categories = {tag: categories.get(tag, "general") for tag in tags}
    id_tag = f"gelbooru_{post_id}"
    if id_tag not in tags:
        tags.append(id_tag)
    categories[id_tag] = "meta"
    post_url = f"{GELBOORU}/index.php?page=post&s=view&id={post_id}"
    return {
        "kind": "gelbooru",
        "postId": post_id,
        "postUrl": post_url,
        "fileUrl": file_url,
        "referer": f"{GELBOORU}/",
        "tags": tags,
        "tagCategories": categories,
        "tagDisplayNames": {},
        "safety": _safety(post.get("rating")),
        "remoteSource": _decoded(post.get("source")).strip() or None,
        "width": post.get("width"),
        "height": post.get("height"),
    }


GELBOORU_SEARCH_PAGE_SIZE = 42
GELBOORU_SEARCH_MAX_POSTS = 100


async def gelbooru_search_for_import(
    tags: str,
    offset: int,
    ids: list[int],
    *,
    timeout: float | httpx.Timeout = GELBOORU_TIMEOUT,
) -> dict:
    """Original files and tags for the posts one Gelbooru search page shows.

    The page's own query is replayed in one API call - the site's pid is a
    post offset, the API's a page number, at the site's 42 per page - and only
    the posts the reader saw (``ids``, in page order) are returned. One that
    call misses (the page shifted since it loaded) gets a lookup of its own.
    Tag types are fetched once for the whole page.
    """
    wanted = [post_id for post_id in dict.fromkeys(ids) if post_id > 0][:GELBOORU_SEARCH_MAX_POSTS]
    if not wanted:
        raise ValueError("No Gelbooru posts to import")
    auth = _auth_params()
    query = " ".join(str(tags or "").split())[:500]
    payload = await _fetch_json(
        {
            "page": "dapi",
            "s": "post",
            "q": "index",
            "json": 1,
            "tags": query,
            "limit": GELBOORU_SEARCH_PAGE_SIZE,
            "pid": max(0, offset) // GELBOORU_SEARCH_PAGE_SIZE,
            **auth,
        },
        timeout,
    )
    by_id: dict[int, dict] = {}
    for row in _rows(payload, "post"):
        try:
            by_id[int(row.get("id"))] = row
        except (TypeError, ValueError):
            continue
    for post_id in wanted:
        if post_id in by_id:
            continue
        try:
            rows = _rows(
                await _fetch_json(
                    {"page": "dapi", "s": "post", "q": "index", "json": 1, "id": post_id, **auth},
                    timeout,
                ),
                "post",
            )
        except RuntimeError:
            continue
        if rows:
            by_id[post_id] = rows[0]

    found: list[tuple[int, dict, str]] = []
    missing: list[dict] = []
    for post_id in wanted:
        post = by_id.get(post_id)
        file_url = str((post or {}).get("file_url") or "").strip()
        if not post:
            missing.append({"postId": post_id, "reason": "Gelbooru did not return this post"})
        elif not file_url.startswith(("http://", "https://")):
            missing.append({"postId": post_id, "reason": "Gelbooru did not return an original file URL"})
        else:
            found.append((post_id, post, file_url))

    all_tags = list(dict.fromkeys(tag for _, post, _ in found for tag in _post_tags(post)))
    categories = await _tag_categories(all_tags, auth, timeout)
    return {
        "tags": query,
        "posts": [
            _import_payload(post, post_id, file_url, _post_tags(post), categories)
            for post_id, post, file_url in found
        ],
        "missing": missing,
    }
