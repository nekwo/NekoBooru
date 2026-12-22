"""Perceptual hashing for near-duplicate detection and "find similar".

Uses a 64-bit difference hash (dHash) computed with Pillow only — no numpy/
scipy dependency — stored as a 16-char hex string on each post. dHash is
robust to rescaling and re-encoding, so resized/re-compressed copies of the
same image land on identical or near-identical hashes. Similarity is the
Hamming distance between two hashes (0 = identical, larger = more different).
"""
from __future__ import annotations

import asyncio
import logging
from itertools import groupby
from pathlib import Path

from PIL import Image
from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Libraries
from ..core import async_session
from ..media import EXTENSIONS_BY_TYPE, get_image_dimensions, original, thumbnail, upright
from ..models import Post
from .backfill import fill_missing
from .lookup import post_page_dicts

logger = logging.getLogger(__name__)

HASH_SIZE = 8  # 8x8 adjacent-pixel comparisons -> 64 bits


def compute_dhash(path: Path) -> str | None:
    """Return the dHash of an image file as a 16-char hex string, or None."""
    try:
        with Image.open(path) as img:
            small = upright(img).convert("L").resize(
                (HASH_SIZE + 1, HASH_SIZE), Image.Resampling.LANCZOS
            )
            px = list(small.getdata())
            row_w = HASH_SIZE + 1
            bits = 0
            for row in range(HASH_SIZE):
                for col in range(HASH_SIZE):
                    left = px[row * row_w + col]
                    right = px[row * row_w + col + 1]
                    bits = (bits << 1) | (1 if left > right else 0)
            return f"{bits:016x}"
    except Exception as exc:  # noqa: BLE001 - hashing is best-effort
        logger.debug("dhash failed for %s: %s", path, exc)
        return None


def image_size(path: Path) -> tuple[int, int] | None:
    try:
        return get_image_dimensions(path)
    except Exception:  # noqa: BLE001 - not an image Pillow reads
        return None


def phash_for_media(content_path: Path, thumb_path: Path | None, extension: str) -> str | None:
    """Hash the original for images/gifs; for videos hash the generated thumb."""
    target = content_path if _hashed_itself(extension) else thumb_path
    if target and Path(target).exists():
        return compute_dhash(Path(target))
    return None


def _hashed_itself(extension: str) -> bool:
    return (extension or "").lower() in (*EXTENSIONS_BY_TYPE["image"], *EXTENSIONS_BY_TYPE["gif"])


def _distance_to(target: str):
    """How far a stored hash is from this one."""
    bits = int(target, 16)

    def distance(phash: str | None) -> int | None:
        # SQLite may ask about an unhashed post before it applies the other filters.
        return (int(phash, 16) ^ bits).bit_count() if phash else None

    return distance


async def find_similar(
    session: AsyncSession,
    post_id: int,
    limit: int = 24,
    max_distance: int = 12,
    *,
    libraries: Libraries,
    current_user_id: int,
) -> list[dict]:
    """Posts most visually similar to ``post_id`` (excluding it), nearest first.

    Each result is ``{"post": <dict>, "distance": <int>}``. Comparison is a
    linear scan over stored hashes — fine for a personal library. The scan runs
    inside SQLite, on the connection's own thread, so other requests go on.

    The same file in another library is left out: it is this picture, not one like it.

    ``libraries`` are those the caller may see: both the post itself and its
    matches are from them. ``current_user_id`` fills in each result's per-user
    ``isFavorited``.
    """
    target_stmt = select(Post.phash, Post.sha256).where(Post.id == post_id, Post.owner_id.in_(libraries))
    target, sha256 = (await session.execute(target_stmt)).first() or (None, None)
    if not target:
        return []

    connection = await (await session.connection()).get_raw_connection()
    await connection.driver_connection.create_function("phash_distance", 1, _distance_to(target), deterministic=True)
    distance = func.phash_distance(Post.phash)
    nearest = select(Post.id, distance.label("distance")).where(
        Post.phash != "",
        Post.deleted_at.is_(None),
        Post.id != post_id,
        Post.owner_id.in_(libraries),
        distance <= max_distance,
        # The hash is read from an index; the file's name would take every post's row.
        or_(distance > 0, Post.sha256 != sha256),
    )
    scored = (await session.execute(nearest.order_by("distance", Post.id).limit(limit))).all()
    if not scored:
        return []

    posts = (await session.execute(select(Post).where(Post.id.in_([pid for pid, _ in scored])))).scalars().all()
    by_id = {post["id"]: post for post in await post_page_dicts(session, posts, current_user_id, libraries)}
    return [{"post": by_id[pid], "distance": dist} for pid, dist in scored if pid in by_id]


def shared_hashes(owner_ids: list[int]):
    """The statement for the owner and hash of what one of these libraries has more than one live post of.

    Copies in two libraries are no duplicates: neither owner can do without theirs.
    """
    return (
        select(Post.owner_id, Post.phash)
        .where(Post.phash.is_not(None), Post.phash != "", Post.deleted_at.is_(None), Post.owner_id.in_(owner_ids))
        .group_by(Post.owner_id, Post.phash)
        .having(func.count(Post.id) > 1)
    )


async def duplicate_groups(session: AsyncSession, libraries: Libraries, current_user_id: int) -> list[dict]:
    """The posts of one library that share a hash, likely copies of one image: ``{"phash", "posts"}`` each."""
    rows = (
        await session.execute(
            select(Post)
            .where(
                tuple_(Post.owner_id, Post.phash).in_(shared_hashes(list(libraries))),
                Post.deleted_at.is_(None),
                Post.owner_id.in_(libraries),
            )
            .order_by(Post.phash, Post.owner_id, Post.id)
        )
    ).scalars().all()
    dicts = await post_page_dicts(session, rows, current_user_id, libraries)
    pairs = groupby(zip(rows, dicts), key=lambda pair: (pair[0].phash, pair[0].owner_id))
    return [{"phash": phash, "posts": [post for _, post in group]} for (phash, _), group in pairs]


# --- One-time backfill of hashes for posts uploaded before this feature -------

# Each user's last pass, over the libraries they can see.
_backfills: dict[int, dict] = {}
# The running passes; the event loop alone would not keep them alive.
_backfill_tasks: set[asyncio.Task] = set()


def backfill_status(user_id: int) -> dict | None:
    job = _backfills.get(user_id)
    return dict(job) if job else None


async def count_missing(session: AsyncSession, owner_ids: list[int]) -> int:
    stmt = select(func.count(Post.id)).where(
        Post.phash.is_(None), Post.deleted_at.is_(None), Post.owner_id.in_(owner_ids)
    )
    return (await session.execute(stmt)).scalar() or 0


def start_backfill(user_id: int, owner_ids: list[int]) -> dict:
    """Kick off a background pass that hashes these libraries' posts missing a phash."""
    job = _backfills.get(user_id)
    if not job or job["status"] != "running":
        job = _backfills[user_id] = {"status": "running", "processed": 0, "updated": 0, "total": 0, "error": None}
        task = asyncio.create_task(_run_backfill(job, owner_ids))
        _backfill_tasks.add(task)
        task.add_done_callback(_backfill_tasks.discard)
    return dict(job)


def _stored_phash(post: Post) -> str | None:
    stored = original(post.sha256, post.extension) if _hashed_itself(post.extension) else thumbnail(post.sha256)
    try:
        with stored.local() as path:
            return compute_dhash(path)
    except FileNotFoundError:
        return None


async def _run_backfill(job: dict, owner_ids: list[int]) -> None:
    def progress(hashed: bool) -> None:
        job["processed"] += 1
        job["updated"] += hashed

    try:
        async with async_session() as session:
            job["total"] = await count_missing(session, owner_ids)
        await fill_missing("phash", _stored_phash, owner_ids=owner_ids, progress=progress)
        job["status"] = "completed"
    except Exception as exc:  # noqa: BLE001
        logger.warning("phash backfill failed: %s", exc)
        job.update(status="failed", error=str(exc))
