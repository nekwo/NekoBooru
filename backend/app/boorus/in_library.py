"""Which booru search results a library already has."""
from __future__ import annotations

import re
from collections.abc import Sequence

from sqlalchemy import ColumnElement, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from ..core import normalize_tag
from ..models import Post, PostTag, Tag

# The boorus whose imports carry a tag with the post's id there. A post of any other source is
# known by its file alone.
SOURCES = ("danbooru", "e621", "sankaku", "gelbooru", "safebooru")

MAX_LOOKUP_KEYS = 500
_MD5 = re.compile(r"[0-9a-f]{32}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
LOOKUP_CHUNK = 200

# Sankaku ids are alphanumeric; every other site numbers its posts.
_NUMERIC_ID = re.compile(r"\d{1,20}")
_SANKAKU_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def parse_key(key: str) -> tuple[str, str] | None:
    site, sep, post_id = str(key or "").strip().partition(":")
    site = site.lower()
    if not sep or site not in SOURCES:
        return None
    pattern = _SANKAKU_ID if site == "sankaku" else _NUMERIC_ID
    if not pattern.fullmatch(post_id):
        return None
    return site, post_id


def _id_tag(site: str, post_id: str) -> str:
    return normalize_tag(f"{site}_{post_id}")


async def in_library_lookup(
    db: AsyncSession,
    keys: list[str],
    owner_ids: list[int],
    changeable: ColumnElement[bool],
    *,
    md5s: dict[str, str] | None = None,
    sha256s: dict[str, str] | None = None,
) -> dict:
    """Keys first by their own ``<site>_<id>`` tag, then the rest by the file's hashes:
    a Gelbooru result is in the library when it was imported from Danbooru. With a
    SHA-256 or MD5 a key may be of any source.

    ``owner_ids`` has the library an import would go into first: its post is given when
    several have one. ``shared`` says that only another library has it, so that importing
    makes a post of its own. ``thumbUrl`` is that post's own thumbnail. The MD5 a file came with before its hidden details were
    taken out is told only of ``changeable`` posts, those the user may change."""
    if not keys:
        raise ValueError("No keys to look up")
    if len(keys) > MAX_LOOKUP_KEYS:
        raise ValueError(f"At most {MAX_LOOKUP_KEYS} keys can be looked up at once")
    keys_by_tag: dict[str, list[str]] = {}
    for key in keys:
        parsed = parse_key(key)
        if parsed:
            keys_by_tag.setdefault(_id_tag(*parsed), []).append(key)
    found: dict[str, dict] = {}
    names = list(keys_by_tag)
    for offset in range(0, len(names), LOOKUP_CHUNK):
        chunk = names[offset:offset + LOOKUP_CHUNK]
        result = await db.execute(
            select(Tag.name, Post.owner_id, func.min(Post.id))
            .join(PostTag, PostTag.c.tag_id == Tag.id)
            .join(Post, Post.id == PostTag.c.post_id)
            .where(
                Tag.name.in_(chunk),
                Tag.owner_id.in_(owner_ids),
                Post.owner_id.in_(owner_ids),
                Post.deleted_at.is_(None),
            )
            .group_by(Tag.name, Post.owner_id)
        )
        for name, hit in _nearest(result.all(), owner_ids).items():
            for key in keys_by_tag.get(name, []):
                found[key] = hit

    # What was stored without its metadata is known by the hash it came with as well.
    by_file = (
        (((Post.sha256, true()), (Post.original_sha256, true())), sha256s, _SHA256),
        (((Post.md5, true()), (Post.original_md5, changeable)), md5s, _MD5),
    )
    for columns, hashes, pattern in by_file:
        keys_by_hash: dict[str, list[str]] = {}
        for key in keys:
            digits = str((hashes or {}).get(key) or "").lower()
            if key not in found and pattern.fullmatch(digits):
                keys_by_hash.setdefault(digits, []).append(key)
        wanted = list(keys_by_hash)
        for offset in range(0, len(wanted), LOOKUP_CHUNK):
            rows = []
            for column, allowed in columns:
                result = await db.execute(
                    select(column, Post.owner_id, func.min(Post.id))
                    .where(
                        column.in_(wanted[offset:offset + LOOKUP_CHUNK]),
                        Post.owner_id.in_(owner_ids),
                        Post.deleted_at.is_(None),
                        allowed,
                    )
                    .group_by(column, Post.owner_id)
                )
                rows += result.all()
            for digits, hit in _nearest(rows, owner_ids).items():
                for key in keys_by_hash.get(digits, []):
                    found[key] = hit

    thumbs = await _thumbnails(db, {hit["postId"] for hit in found.values()})
    return {"found": {key: {**hit, "thumbUrl": thumbs.get(hit["postId"])} for key, hit in found.items()}}


async def _thumbnails(db: AsyncSession, post_ids: set[int]) -> dict[int, str]:
    if not post_ids:
        return {}
    posts = await db.scalars(
        select(Post).where(Post.id.in_(post_ids)).options(load_only(Post.sha256, Post.thumb_version))
    )
    return {post.id: post.thumb_url for post in posts}


def _nearest(rows: Sequence[tuple[str, int, int]], owner_ids: list[int]) -> dict[str, dict]:
    """One post for each name among (name, owner, post) rows, by the order of the owners."""
    return {
        name: {"postId": post_id, "shared": owner_id != owner_ids[0]}
        for name, owner_id, post_id in sorted(rows, key=lambda row: owner_ids.index(row[1]), reverse=True)
    }
