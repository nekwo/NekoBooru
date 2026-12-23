"""Tag autocomplete from public boorus, for tags this library does not have yet.

Local autocomplete can only offer tags already in the database, which is
precisely wrong for the case that matters: typing a character or series for the
first time. The upstream boards have the correct spelling *and* the category, so
a remote suggestion arrives knowing it is a character rather than becoming one
more general tag to fix later.

Both endpoints used here answer without credentials, including Gelbooru's -
unlike its dapi, which is why :mod:`.copyrights` cannot use it.

Best-effort throughout: a slow or unreachable board degrades to local-only
suggestions, never to an error or a stalled keystroke.

Typing is a request amplifier - one tag can be a dozen keystrokes, and these are
other people's servers - so three things stand between the keyboard and an
upstream request, in the order they are checked:

1. the response cache, which also caches misses;
2. single-flight, so two clients typing the same word make one request;
3. a token bucket, which answers local-only rather than queueing once the burst
   is spent, plus a per-board cooldown that honours ``Retry-After`` when a board
   does push back.

A shorter prefix that found nothing says nothing about the longer term: Danbooru
corrects spelling, so "hatsunw_mi" finds nothing and "hatsunw_miku" finds
hatsune_miku.
"""
from __future__ import annotations

import asyncio
import logging
import time
import urllib.parse
from typing import NamedTuple

import httpx

from ..core import NO_MATCH, match_rank, normalize_tag, settings, SettingsManager
from .outbound import DANBOORU, GELBOORU, clear_cooldowns, gelbooru_credentials, get_json

logger = logging.getLogger(__name__)

USER_AGENT = "NekoBooru/1.0 (tag autocomplete)"
# Short: an autocomplete request the user is waiting on must not outlive the
# next keystroke by much.
DEFAULT_TIMEOUT = 2.5
CACHE_TTL_SECONDS = 900
# When a board did not answer, what the other one knew is soon asked for again.
INCOMPLETE_TTL_SECONDS = 60
CACHE_MAX_ENTRIES = 512
MIN_QUERY_LENGTH = 2

# Outbound budget, shared by every client of this instance. A burst covers
# finishing the word you are on; the refill rate is what a sustained typing
# session is allowed to cost. Overrunning it costs suggestions, never an error.
RATE_LIMIT_BURST = 8
RATE_LIMIT_PER_SECOND = 2.0
# Danbooru's numeric tag categories, shared by every board that copied its
# schema. 2 is deprecated upstream and 6+ have no local equivalent.
DANBOORU_CATEGORY_NAMES = {
    0: "general",
    1: "artist",
    3: "copyright",
    4: "character",
    5: "meta",
}

# Gelbooru answers with words instead, and spells two of them differently.
GELBOORU_CATEGORY_NAMES = {
    "tag": "general",
    "general": "general",
    "artist": "artist",
    "copyright": "copyright",
    "character": "character",
    "metadata": "meta",
    "meta": "meta",
    "deprecated": None,
}


class BooruTags(NamedTuple):
    """What the boards suggest, and which of them were asked and did not answer."""

    tags: list[dict]
    unanswered: tuple[str, ...] = ()


# Until when an answer is good.
_cache: dict[tuple[str, int], tuple[float, BooruTags]] = {}
# Requests this process has already sent and is still waiting on, so N clients
# typing the same word cost one upstream request rather than N.
_inflight: dict[tuple[str, int], "asyncio.Future[BooruTags]"] = {}


class _RequestBudget:
    """Token bucket over outbound suggestion requests.

    Deliberately not a queue: a keystroke's request is worthless by the time a
    queue would release it, so an exhausted bucket declines and the caller falls
    back to local suggestions.
    """

    def __init__(self, burst: int, per_second: float) -> None:
        self.capacity = float(burst)
        self.per_second = per_second
        self.tokens = float(burst)
        self.updated = time.monotonic()

    def take(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.per_second)
        self.updated = now
        if self.tokens < 1.0:
            return False
        self.tokens -= 1.0
        return True

    def reset(self) -> None:
        self.tokens = self.capacity
        self.updated = time.monotonic()


_budget = _RequestBudget(RATE_LIMIT_BURST, RATE_LIMIT_PER_SECOND)


def booru_suggest_enabled() -> bool:
    """Whether autocomplete may ask the boorus; the AI tagging settings hold the switch."""
    return bool(SettingsManager(settings.config_file).get_auto_tag_settings().get("booruSuggestEnabled", False))


def _gelbooru_query(term: str, limit: int) -> dict[str, str | int]:
    """Autocomplete query parameters, including account auth when configured."""
    params: dict[str, str | int] = {
        "page": "autocomplete2",
        "term": term,
        "type": "tag_query",
        "limit": limit,
    }
    credentials = gelbooru_credentials()
    if credentials:
        params["user_id"], params["api_key"] = credentials
    return params


def _cache_get(key: tuple[str, int]) -> BooruTags | None:
    entry = _cache.get(key)
    if not entry:
        return None
    good_until, value = entry
    if time.time() > good_until:
        _cache.pop(key, None)
        return None
    return value


def _cache_put(key: tuple[str, int], value: BooruTags) -> None:
    if len(_cache) >= CACHE_MAX_ENTRIES:
        # Cheap eviction: this is a typing aid, not a hot path worth an LRU.
        oldest = min(_cache, key=lambda k: _cache[k][0])
        _cache.pop(oldest, None)
    _cache[key] = (time.time() + (INCOMPLETE_TTL_SECONDS if value.unanswered else CACHE_TTL_SECONDS), value)


def clear_cache() -> None:
    """Forget everything this module remembers, including the rate-limit state."""
    _cache.clear()
    clear_cooldowns()
    _budget.reset()


def _suggestion(name: str, category: str | None, post_count, source: str) -> dict | None:
    tag = normalize_tag(name)
    if not tag or not category:
        return None
    try:
        count = int(post_count or 0)
    except (TypeError, ValueError):
        count = 0
    return {
        "name": tag,
        # The upstream spelling, so "miyu_(blue_archive)" still reads as
        # "miyu (blue archive)" after normalize_tag() flattens the name.
        "displayName": str(name).replace("_", " ").strip(),
        "category": category,
        # You have none of these locally - that is the whole point of the row -
        # so usageCount stays 0 and the board's own figure lives in its own
        # field. Putting it in usageCount would read as your post count.
        "usageCount": 0,
        "remoteCount": count,
        "remote": True,
        "source": source,
    }


def parse_danbooru_suggestions(payload) -> list[dict]:
    rows = payload if isinstance(payload, list) else []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        category = DANBOORU_CATEGORY_NAMES.get(row.get("category"))
        suggestion = _suggestion(row.get("value") or "", category, row.get("post_count"), "danbooru")
        if suggestion:
            out.append(suggestion)
    return out


def parse_gelbooru_suggestions(payload) -> list[dict]:
    rows = payload if isinstance(payload, list) else []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        category = GELBOORU_CATEGORY_NAMES.get(str(row.get("category") or "").lower())
        suggestion = _suggestion(row.get("value") or "", category, row.get("post_count"), "gelbooru")
        if suggestion:
            out.append(suggestion)
    return out


async def suggest_tags(query: str, *, limit: int = 10, timeout: float = DEFAULT_TIMEOUT) -> BooruTags:
    """Remote tag suggestions for a partial name. Never raises.

    Answers from cache, or from a request that has to get past the shared budget
    first - see the module docstring. A spent budget is no tags and nobody unanswered:
    nobody was asked, and the next keystroke asks again.
    """
    term = normalize_tag(query)
    if len(term) < MIN_QUERY_LENGTH:
        return BooruTags([])
    key = (term, limit)
    cached = _cache_get(key)
    if cached is not None:
        return cached

    pending = _inflight.get(key)
    if pending is not None:
        try:
            # shield() so this waiter's own cancellation cannot cancel the
            # request the other waiters are still on.
            return await asyncio.shield(pending)
        except Exception:  # noqa: BLE001 - the owner logs; a waiter just misses out
            return BooruTags([])

    if not _budget.take():
        logger.debug("tag suggestion budget spent, skipping upstream lookup for %s", term)
        return BooruTags([])

    future: asyncio.Future[BooruTags] = asyncio.get_running_loop().create_future()
    _inflight[key] = future
    answer = BooruTags([])
    try:
        answer = await _fetch_suggestions(term, limit=limit, timeout=timeout)
    finally:
        _inflight.pop(key, None)
        if not future.done():
            # Resolved even on failure, so a waiter never hangs on a dead request.
            future.set_result(answer)

    # "Nothing found" is only remembered when both said so: the silent board may know the tag.
    if answer.tags or not answer.unanswered:
        _cache_put(key, answer)
    return answer


async def _fetch_suggestions(term: str, *, limit: int, timeout: float) -> BooruTags:
    """The actual upstream calls, past every guard. Never raises.

    Danbooru answers first because its categories are the most reliable. Gelbooru is
    asked when Danbooru did not answer, came back short, or has nothing that fits what
    was typed, so the common case costs one request rather than two.
    """
    found: dict[str, dict] = {}
    unanswered: list[str] = []

    async def ask(client: httpx.AsyncClient, board: str, url: str, params: dict, parse) -> None:
        payload = await get_json(client, f"{url}?{urllib.parse.urlencode(params)}", board)
        if payload is None:
            unanswered.append(board)
            return
        for row in parse(payload):
            found.setdefault(row["name"], row)

    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True
        ) as client:
            query = {"search[query]": term, "search[type]": "tag_query", "limit": limit}
            await ask(client, "danbooru", f"{DANBOORU}/autocomplete.json", query, parse_danbooru_suggestions)
            if len(found) < limit or all(match_rank(name, term) == NO_MATCH for name in found):
                await ask(
                    client, "gelbooru", f"{GELBOORU}/index.php", _gelbooru_query(term, limit), parse_gelbooru_suggestions
                )
    except Exception as exc:  # noqa: BLE001 - a typing aid must never break typing
        logger.debug("tag suggestions failed for %s: %s", term, exc)
        return BooruTags([], ("danbooru", "gelbooru"))

    best_first = sorted(found.values(), key=lambda row: match_rank(row["name"], term))
    return BooruTags(best_first[:limit], tuple(unanswered))
