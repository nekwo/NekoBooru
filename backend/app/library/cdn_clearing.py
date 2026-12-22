"""Having the image CDN drop its copies of files that nobody is to see any more.

What has to go is written down with the change itself and told to the CDN afterwards,
so neither a failure nor a restart forgets it. Only Cloudflare can be told so far. It
finds the copies by the tags they were sent with, whatever their links looked like.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

import httpx
from sqlalchemy import delete, event, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import async_session, record_failure
from ..models import CdnClearing
from .image_cdn import MOST_LINK_HOURS, ImageCdn, current_image_cdn, renew_key, save_image_cdn

logger = logging.getLogger(__name__)

# Every file is sent with this tag besides its own SHA-256.
EVERYTHING = "nekobooru"
_AT_ONCE = 100  # as many as Cloudflare takes
_BETWEEN = 12  # seconds; its free plan allows five requests a minute
_WAITS = (10, 60, 5 * 60, 60 * 60)
_TELL_AFTER = 3  # failures in a row

_test_transport: httpx.AsyncBaseTransport | None = None  # tests swap in an httpx.MockTransport


class ClearingFailed(Exception):
    def __init__(self, message: str, wait: int = 0):
        super().__init__(message)
        self.wait = wait


class _Bell:
    """Wakes the loop from whatever thread or event loop something was deleted in."""

    def __init__(self):
        self._loop, self._event = asyncio.get_running_loop(), asyncio.Event()
        self._patient = False

    def ring(self, *, insist: bool = False) -> None:
        """``insist``: also while it waits for its next try after a failure."""
        if (insist or not self._patient) and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._event.set)

    async def heard(self) -> None:
        await self._event.wait()
        self._event.clear()

    async def heard_or_over(self, seconds: float) -> None:
        self._patient = True
        self._event.clear()  # what rang until now was part of what failed
        try:
            await asyncio.wait_for(self._event.wait(), seconds)
        except asyncio.TimeoutError:
            pass
        finally:
            self._patient = False


_bell: _Bell | None = None


def cache_tags(sha256: str) -> str:
    return f"{EVERYTHING},{sha256}"


def clear_from_cdn(db: AsyncSession, *tags: str) -> None:
    """Have the CDN drop the files with these SHA-256s once this transaction is committed.

    To be called wherever a post goes out of sight. Does nothing when the CDN cannot be told.
    """
    if tags and current_image_cdn().can_clear:
        db.add_all(CdnClearing(tag=tag) for tag in tags)
        event.listen(db.sync_session, "after_commit", lambda _session: _bell and _bell.ring(), once=True)


def change_image_cdn(db: AsyncSession, **chosen) -> ImageCdn:
    """save_image_cdn(). What the CDN has goes when it is no longer to be used. The caller commits."""
    before = current_image_cdn()
    cdn = save_image_cdn(**chosen)
    if before.enabled and (not cdn.enabled or cdn.address != before.address):
        clear_from_cdn(db, EVERYTHING)
    if _bell:  # what failed may work now
        _bell.ring(insist=True)
    return cdn


def renew_cdn_key(db: AsyncSession) -> None:
    """End every link given out, and what the CDN has by them. The caller commits."""
    renew_key()
    clear_from_cdn(db, EVERYTHING)


async def keep_clearing() -> None:
    """Runs as long as the app does."""
    global _bell
    _bell = _Bell()
    failures = 0
    while True:
        try:
            if await _clear_some():
                await asyncio.sleep(_BETWEEN)
            else:
                await _bell.heard()
            failures = 0
        except Exception as exc:  # noqa: BLE001 - whatever it is, it is tried again
            failures += 1
            wait = max(_WAITS[min(failures, len(_WAITS)) - 1], getattr(exc, "wait", 0))
            if failures >= _TELL_AFTER:
                record_failure("Clearing deleted pictures from the image CDN", exc)
            else:
                logger.warning("Clearing the image CDN failed, trying again in %d seconds: %s", wait, exc)
            await _bell.heard_or_over(wait)


async def _clear_some() -> bool:
    """Whether anything was waiting."""
    async with async_session() as db:
        # No link lives longer, so there is nothing left to clear.
        run_out = datetime.utcnow() - timedelta(hours=MOST_LINK_HOURS)
        entries = select(CdnClearing.id, CdnClearing.tag, CdnClearing.at).order_by(CdnClearing.id)
        waiting = (await db.execute(entries.limit(_AT_ONCE))).all()
    if not waiting:
        return False
    cdn = current_image_cdn()
    tags = {entry.tag for entry in waiting if entry.at > run_out}
    if tags and cdn.can_clear:
        await clear_now(cdn, tags)
    async with async_session() as db:
        await db.execute(delete(CdnClearing).where(CdnClearing.id.in_([entry.id for entry in waiting])))
        await db.commit()
    return True


async def clear_now(cdn: ImageCdn, tags: set[str]) -> None:
    """Raises ClearingFailed, saying what Cloudflare answered."""
    address = f"https://api.cloudflare.com/client/v4/zones/{cdn.cloudflare_zone}/purge_cache"
    try:
        async with httpx.AsyncClient(timeout=30, transport=_test_transport) as client:
            answer = await client.post(
                address, json={"tags": sorted(tags)}, headers={"authorization": f"Bearer {cdn.cloudflare_token}"}
            )
    except httpx.HTTPError as exc:
        raise ClearingFailed(f"Cloudflare cannot be reached ({type(exc).__name__})") from exc
    try:
        told = answer.json()
        done, reasons = told["success"] is True, [str(error["message"]) for error in told.get("errors") or ()]
    except (ValueError, KeyError, TypeError):
        done, reasons = False, []
    if not (answer.is_success and done):
        wait = answer.headers.get("retry-after", "")
        raise ClearingFailed(
            f"Cloudflare answered {answer.status_code}{': ' if reasons else ''}{'; '.join(reasons)[:300]}",
            int(wait) if wait.isdecimal() else 0,
        )
