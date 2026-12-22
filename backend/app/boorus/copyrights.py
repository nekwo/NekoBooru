"""Look up a character's copyright (series) from public booru metadata.

CL Tagger's character head is far stronger than its copyright head: on a sample
image it found ``c.c.`` at 57% while the correct ``code_geass`` scored 44.9% and
fell below the threshold, beaten to the cutoff by an unrelated copyright at
68.9%. No threshold fixes that - the next candidate down was junk 1.2 points
behind - but a character's series is a fact rather than a prediction, so the
reliable head can supply what the weak one misses.

Auto-tagging calls :func:`copyrights_for_characters` live, which also covers
characters no tag implication exists for.

Everything here is best-effort and additive. A slow or unreachable booru must
never fail or delay tagging, so failures are swallowed. Answers are cached for the
life of the process; a site that failed is left alone for a while, then asked again.
"""
from __future__ import annotations

import logging
import threading
import time
import urllib.parse
from collections import Counter

import httpx

from .dapi import read_json, request_sync, rows, tag_types, UpstreamThrottled
from .outbound import _cool_down, _cooling_down, DANBOORU, DEFAULT_COOLDOWN_SECONDS, retry_after

logger = logging.getLogger(__name__)

USER_AGENT = "NekoBooru/1.0 (tag metadata lookup)"
TAG_TYPE_COPYRIGHT = 3
DEFAULT_TIMEOUT = 6.0
# Share of a character's posts that must carry a copyright before it is trusted.
# A missing copyright is a small annoyance; a confidently wrong one is worse and
# would never be noticed.
DEFAULT_MIN_CONFIDENCE = 0.8
# Bound the work a single media item can trigger.
MAX_LOOKUPS_PER_ITEM = 8

_cache: dict[str, str | None] = {}
_cache_lock = threading.Lock()
# Board id -> monotonic deadline after it failed or timed out. Only lookups wait
# for it; a board that says "slow down" goes into the cooldown everyone shares.
_paused_until: dict[str, float] = {}


class LookupFailed(RuntimeError):
    """The site gave no answer, which says nothing about the tag."""


def _check_available(board: str) -> None:
    if _cooling_down(board) or time.monotonic() < _paused_until.get(board, 0.0):
        raise LookupFailed(f"{board} is not being asked right now")


def _failed(board: str, reason: object) -> LookupFailed:
    _paused_until[board] = time.monotonic() + DEFAULT_COOLDOWN_SECONDS
    return LookupFailed(f"{board}: {reason}")


def _throttled(board: str, seconds: float | None) -> LookupFailed:
    _cool_down(board, seconds)
    return LookupFailed(f"{board} is rate limiting requests")


def _get_danbooru(url: str, timeout: float) -> httpx.Response | None:
    """The answer, or None when Danbooru refuses this one name."""
    _check_available("danbooru")
    try:
        response = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise _failed("danbooru", exc) from exc
    status = response.status_code
    if status in (429, 503):
        raise _throttled("danbooru", retry_after(response.headers.get("retry-after")))
    if status >= 500 or status in (401, 403):
        raise _failed("danbooru", f"HTTP {status}")
    return response if status < 400 else None


def apostrophe_variants(tag: str):
    """``lana_s_mother_pokemon`` was ``lana's_mother_(pokemon)`` upstream."""
    parts = tag.split("_")
    for index, part in enumerate(parts):
        if index == 0 or part != "s":
            continue
        rebuilt = list(parts)
        rebuilt[index - 1] = rebuilt[index - 1] + "'s"
        del rebuilt[index]
        yield "_".join(rebuilt)


def paren_variants(tag: str):
    """Rebuild the ``name_(series)`` forms that normalize_tag() flattened.

    Single-bracket forms first because they are overwhelmingly the common case,
    then two-bracket costume variants like ``aris_(maid)_(blue_archive)``. Order
    matters: each candidate costs a request and the caller stops on a match.
    """
    parts = tag.split("_")
    for index in range(1, len(parts)):
        yield "_".join(parts[:index]) + "_(" + "_".join(parts[index:]) + ")"
    for first in range(1, len(parts) - 1):
        for second in range(first + 1, len(parts)):
            yield (
                "_".join(parts[:first])
                + "_(" + "_".join(parts[first:second]) + ")"
                + "_(" + "_".join(parts[second:]) + ")"
            )


def candidate_names(tag: str, display_name: str | None = None):
    """Upstream spellings worth trying for a locally stored tag name.

    When the tagger recorded its own spelling ("miyu (blue archive)") the
    upstream name is a plain space-to-underscore swap, so try that first and
    skip the guesswork entirely.
    """
    seen: set[str] = set()

    def offer(value: str):
        if value and value not in seen:
            seen.add(value)
            return True
        return False

    if display_name:
        exact = display_name.strip().lower().replace(" ", "_")
        if offer(exact):
            yield exact
    if offer(tag):
        yield tag
    for candidate in paren_variants(tag):
        if offer(candidate):
            yield candidate
    for base in apostrophe_variants(tag):
        for candidate in (base, *paren_variants(base)):
            if offer(candidate):
                yield candidate


def _danbooru_related(tag: str, timeout: float) -> tuple[str, float, int] | None:
    url = f"{DANBOORU}/related_tag.json?" + urllib.parse.urlencode(
        {"query": tag, "category": "copyright", "limit": 5}
    )
    response = _get_danbooru(url, timeout)
    if response is None:
        return None
    try:
        data = response.json() or {}
    except ValueError as exc:
        raise _failed("danbooru", "invalid response") from exc
    post_count = int(data.get("post_count") or 0)
    best = None
    for entry in data.get("related_tags") or []:
        name = ((entry.get("tag") or {}).get("name") or "").strip()
        score = float(entry.get("frequency") or entry.get("overlap_coefficient") or 0.0)
        if name and (best is None or score > best[1]):
            best = (name, score)
    if not best:
        return None
    return best[0], best[1], post_count


def _safebooru_modal_copyright(tag: str, timeout: float) -> tuple[str, float] | None:
    _check_available("safebooru")
    query = {"page": "dapi", "q": "index", "json": 1}
    try:
        answer = request_sync({**query, "s": "post", "limit": 20, "tags": tag}, timeout, "safebooru")
        posts = rows(read_json(answer, "safebooru", empty_ok=True), "post")
        # A post lists its tags without their types, so those take a second request.
        counts = Counter(name for post in posts for name in str(post.get("tags") or "").split())
        if not counts:
            return None
        candidates = [name for name, _ in counts.most_common(40)]
        types = tag_types(
            request_sync({**query, "s": "tag", "names": " ".join(candidates)}, timeout, "safebooru"), "safebooru"
        )
    except UpstreamThrottled as exc:
        raise _throttled("safebooru", exc.retry_after) from exc
    except RuntimeError as exc:
        raise _failed("safebooru", exc) from exc
    # Most common first, so the first copyright is the one most posts carry.
    for name in candidates:
        if types.get(name) == TAG_TYPE_COPYRIGHT:
            return name, counts[name] / len(posts)
    return None


def copyright_for_character(
    tag: str,
    *,
    display_name: str | None = None,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    timeout: float = DEFAULT_TIMEOUT,
    use_cache: bool = True,
) -> str | None:
    """Best-effort copyright for one character tag, or None when unsure."""
    if not tag:
        return None
    if use_cache:
        with _cache_lock:
            if tag in _cache:
                return _cache[tag]

    found: str | None = None
    answered = True
    try:
        for candidate in candidate_names(tag, display_name):
            attempt = _danbooru_related(candidate, timeout)
            if attempt and attempt[2] > 0:
                # A name that exists upstream with an ambiguous series also ends
                # the search: reconstructions would only match worse.
                if attempt[1] >= min_confidence:
                    found = attempt[0]
                break
    except LookupFailed as exc:
        logger.debug("booru lookup failed for %s: %s", tag, exc)
        answered = False

    if not found:
        try:
            fallback = _safebooru_modal_copyright(tag, timeout)
            if fallback and fallback[1] >= min_confidence:
                found = fallback[0]
        except LookupFailed as exc:
            logger.debug("booru lookup failed for %s: %s", tag, exc)
            answered = False

    # "No series" is only known when every site answered.
    if use_cache and (found or answered):
        with _cache_lock:
            _cache[tag] = found
    return found


def copyrights_for_characters(
    characters: list[str],
    *,
    display_names: dict[str, str] | None = None,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    timeout: float = DEFAULT_TIMEOUT,
    limit: int = MAX_LOOKUPS_PER_ITEM,
) -> dict[str, str]:
    """Map character tags to their copyright, skipping anything uncertain."""
    display_names = display_names or {}
    found: dict[str, str] = {}
    for tag in list(characters or [])[:limit]:
        try:
            copyright_name = copyright_for_character(
                tag,
                display_name=display_names.get(tag),
                min_confidence=min_confidence,
                timeout=timeout,
            )
        except Exception as exc:  # noqa: BLE001 - enrichment must never break tagging
            logger.debug("booru lookup failed for %s: %s", tag, exc)
            continue
        if copyright_name:
            found[tag] = copyright_name
    return found
