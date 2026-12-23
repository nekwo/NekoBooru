"""What every call to a booru needs: its address, the Gelbooru account, and restraint.

A board that answers "slow down" is left alone until its cooldown ends, and the
API key never reaches a log.
"""
from __future__ import annotations

import logging
import math
import os
import re
import time
import urllib.parse
from email.utils import parsedate_to_datetime

import httpx

from ..core import settings, SettingsManager

logger = logging.getLogger(__name__)

DANBOORU = "https://danbooru.donmai.us"
GELBOORU = "https://gelbooru.com"
E621 = "https://e621.net"
SAFEBOORU = "https://safebooru.org"
# Classic Sankaku Channel and sankaku.app are front-ends over this one API.
SANKAKU_API = "https://sankakuapi.com"
# Applied per board when it answers 429/503 without saying how long to wait.
DEFAULT_COOLDOWN_SECONDS = 60.0
MAX_COOLDOWN_SECONDS = 900.0

# Board id -> monotonic deadline before which we will not call it again.
_cooldowns: dict[str, float] = {}


def gelbooru_credentials() -> tuple[str, str] | None:
    """Configured ``(user_id, api_key)`` without exposing either via settings JSON."""
    saved_user_id, saved_api_key = SettingsManager(settings.config_file).get_gelbooru_credentials()
    user_id = saved_user_id or os.environ.get("GELBOORU_USER_ID")
    api_key = saved_api_key or os.environ.get("GELBOORU_API_KEY")
    if not user_id or not api_key:
        return None
    return str(user_id).strip(), str(api_key).strip()


def _redact_url(url: str) -> str:
    """Hide credentials before a request URL reaches application logs."""
    try:
        parts = urllib.parse.urlsplit(str(url))
        query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        clean = [(key, "[redacted]" if key == "api_key" else value) for key, value in query]
        return urllib.parse.urlunsplit((*parts[:3], urllib.parse.urlencode(clean), parts.fragment))
    except Exception:  # noqa: BLE001 - logging must never break a request path
        return re.sub(r"([?&]api_key=)[^&\s]+", r"\1[redacted]", str(url))


class _HttpxCredentialFilter(logging.Filter):
    """Redact credential-bearing request URLs from httpx's INFO access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _redact_url(str(arg)) if "api_key=" in str(arg) else arg
                for arg in record.args
            )
        return True


_httpx_logger = logging.getLogger("httpx")
if not any(isinstance(item, _HttpxCredentialFilter) for item in _httpx_logger.filters):
    _httpx_logger.addFilter(_HttpxCredentialFilter())


def cooling_down(board: str) -> bool:
    return seconds_left(board) > 0


def seconds_left(board: str) -> float:
    """How long the board is still to be left alone; 0 when it may be asked."""
    left = _cooldowns.get(board, 0.0) - time.monotonic()
    if left <= 0:
        _cooldowns.pop(board, None)
    return max(0.0, left)


def cool_down(board: str, seconds: float | None, why: str = "is rate limiting requests") -> None:
    seconds = max(1.0, min(float(seconds or DEFAULT_COOLDOWN_SECONDS), MAX_COOLDOWN_SECONDS))
    now = time.monotonic()
    for over in [name for name, until in _cooldowns.items() if until <= now]:
        del _cooldowns[over]
    _cooldowns[board] = max(_cooldowns.get(board, 0.0), now + seconds)
    logger.warning("%s %s; backing off for %.0fs", board, why, seconds)


def retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header, in either of its forms; None when unusable."""
    value = str(value or "").strip()
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
    if math.isnan(seconds) or math.isinf(seconds):
        return None
    return max(0.0, seconds)


def clear_cooldowns() -> None:
    _cooldowns.clear()


async def get_json(client: httpx.AsyncClient, url: str, board: str):
    if cooling_down(board):
        return None
    try:
        response = await client.get(url)
    except httpx.HTTPError as exc:
        logger.debug("tag suggestion request failed for %s: %s", _redact_url(url), exc)
        return None
    # 429 is the explicit answer and 503 the one an overloaded board gives
    # instead; both mean stop asking, not retry on the next keystroke.
    if response.status_code in (429, 503):
        cool_down(board, retry_after(response.headers.get("retry-after")))
        return None
    if response.status_code >= 400:
        logger.debug(
            "tag suggestion request returned HTTP %s for %s",
            response.status_code,
            _redact_url(url),
        )
        return None
    try:
        return response.json()
    except ValueError:
        return None
