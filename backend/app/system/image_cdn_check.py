"""Trying the image CDN out: asking it for a picture through its own address, as a visitor's browser does."""
from __future__ import annotations

import hashlib
import re

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import public_client, settings
from ..library import ClearingFailed, ImageCdn, clear_now, trial_link
from ..media import thumbnail
from ..models import Post, User

_MOST_BYTES = 1024 * 1024  # a thumbnail is far smaller


class CdnTrouble(Exception):
    """What does not work, in words for the admin."""


async def try_image_cdn(db: AsyncSession, cdn: ImageCdn) -> str:
    """What works. Raises CdnTrouble with what does not, in plain words."""
    if not cdn.address:
        raise CdnTrouble("Enter the address of the CDN and save it first.")
    in_use = Post.owner_id.in_(select(User.id).where(User.is_active.is_(True)))
    newest = select(Post.sha256).where(Post.deleted_at.is_(None), in_use).order_by(Post.id.desc()).limit(1)
    sha256 = await db.scalar(newest)
    if sha256 is None:
        raise CdnTrouble("There is no picture on this server yet to try it with. Add one first.")
    await db.commit()  # frees the connection while the CDN is asked
    try:
        async with thumbnail(sha256).local_async() as path:
            expected = path.read_bytes()
    except FileNotFoundError as exc:
        raise CdnTrouble("The thumbnail of the newest post is missing, so there is nothing to try it with.") from exc
    answer, content = await _ask(trial_link(cdn, sha256))
    _judge(answer, content, expected)
    if not cdn.can_clear:
        return "The CDN works. It keeps a deleted picture until its link runs out."
    try:
        await clear_now(cdn, {sha256})
    except ClearingFailed as exc:
        raise CdnTrouble(
            f"Pictures arrive, but deleted ones are not cleared: {exc}. "
            "Check the zone ID, and that the token may purge the cache of that zone."
        ) from exc
    return "The CDN works, and deleted pictures are cleared from it."


async def _ask(link: str) -> tuple[httpx.Response, bytes]:
    try:
        async with public_client(20) as client:
            client.follow_redirects = False
            async with client.stream("GET", link, headers={"origin": "https://nekobooru.invalid"}) as answer:
                content = b""
                async for chunk in answer.aiter_bytes():
                    content += chunk
                    if len(content) > _MOST_BYTES:
                        break
                return answer, content
    except httpx.TimeoutException as exc:
        raise CdnTrouble("The CDN did not answer in time.") from exc
    except httpx.HTTPError as exc:
        reason = str(exc) or type(exc).__name__
        raise CdnTrouble(f"The CDN cannot be reached at this address: {reason}") from exc


def _judge(answer: httpx.Response, content: bytes, expected: bytes) -> None:
    status = answer.status_code
    if answer.is_redirect:
        raise CdnTrouble("The address sends visitors on to another one. Enter the address that answers itself.")
    if status == 403 and settings.origin_secret.get_secret_value():
        raise CdnTrouble(
            "Refused (403). NEKO_ORIGIN_SECRET is set, so the CDN has to send it in X-Origin-Secret to this server."
        )
    if status in (401, 403):
        raise CdnTrouble(f"Refused ({status}), by the CDN or by something between it and this server.")
    if status == 404:
        raise CdnTrouble(
            "Something answers at this address, but it does not know the picture (404). "
            "The CDN has to fetch from this server and pass on the whole path as it is."
        )
    if status >= 500:
        raise CdnTrouble(f"The CDN could not fetch the picture from this server ({status}). Check the origin it is set to.")
    if status != 200 or hashlib.sha256(content).digest() != hashlib.sha256(expected).digest():
        raise CdnTrouble(
            "Something other than the picture came back. The CDN must not change files, "
            "so turn off image optimisation there, and check that it fetches from this server."
        )
    if answer.headers.get("access-control-allow-origin") != "*":
        raise CdnTrouble("The CDN drops the header Access-Control-Allow-Origin. It has to pass on this server's headers.")
    kept = re.search(r"max-age=(\d+)", answer.headers.get("cache-control", ""))
    if kept is None or int(kept[1]) > 10 * 60:
        raise CdnTrouble(
            "The CDN changes how long browsers keep a picture. Have it respect the Cache-Control header of this server, "
            "or pictures outlive their links."
        )
