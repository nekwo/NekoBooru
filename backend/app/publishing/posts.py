"""What a visitor gets of a booru: its posts, its tags and what it says about itself.

Every answer is built from the fields named here, never from Post.to_dict(): what is
added to a post for its owner stays with the owner.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Sequence
from time import monotonic

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..library import search_for_visitor, tag_details_of
from ..models import Post, PublishedBooru
from ..tags import suggest_tags_of
from .copies import sent_as_stored
from .visibility import visible_posts

API_VERSION = 1
# A visitor who wants more searches for something.
MOST_PAGES = 1000

_WEB_ADDRESS = re.compile(r"https?://\S+", re.IGNORECASE)
_FILE = re.compile(r"([0-9a-f]{64})(\.[A-Za-z0-9]{1,5})")

# For each booru, how many posts it had, whether adult ones, and the latest; and until when that will do.
# By whose it is too: the id of a booru that is deleted is given to the next one.
_numbers: dict[tuple, tuple[float, tuple]] = {}

# The addresses of a post's file and of its thumbnail.
Addresses = Callable[[Post], tuple[str, str]]


def public_addresses(booru: PublishedBooru) -> Addresses:
    # A library shown for an invite has no name, and whoever asks for it says which it is.
    media = f"/api/public/v{API_VERSION}/{f'boorus/{booru.name}' if booru.name else 'shared'}/media"

    def addresses(post: Post) -> tuple[str, str]:
        version = f"?v={post.thumb_version}" if post.thumb_version else ""
        return f"{media}/posts/{post.sha256}{post.extension}", f"{media}/thumbs/{post.sha256}.jpg{version}"

    return addresses


def own_addresses(post: Post) -> tuple[str, str]:
    """For the owner's preview: the booru may not be open yet, and then its own addresses answer nothing."""
    return f"/api/media/posts/{post.content_path}", post.thumb_url


async def posts_page(
    db: AsyncSession, booru: PublishedBooru, addresses: Addresses,
    query: str = "", page: int = 1, limit: int = 42, sort: str = "date", order: str = "desc",
) -> dict:
    """Raises NotForVisitors for a search that visitors cannot make."""
    posts, total = await search_for_visitor(
        db, visible_posts(booru), booru.owner_id, query, page, limit, sort, order
    )
    return {
        "posts": await _as_visitors_see(db, booru, posts, addresses),
        "total": total,
        "page": page,
        "pages": min((total + limit - 1) // limit, MOST_PAGES),
    }


async def one_post(db: AsyncSession, booru: PublishedBooru, post_id: int) -> dict | None:
    post = await db.scalar(select(Post).where(Post.id == post_id, visible_posts(booru)))
    return (await _as_visitors_see(db, booru, [post], public_addresses(booru)))[0] if post else None


async def suggestions(db: AsyncSession, booru: PublishedBooru, typed: str) -> list[dict]:
    found = await suggest_tags_of(db, booru.owner_id, visible_posts(booru), typed, limit=10)
    return [{**_tag(tag_details), "count": count} for tag_details, count in found]


async def about(db: AsyncSession, booru: PublishedBooru, *, may_be_old: bool = False) -> dict:
    """``may_be_old``: the numbers may be from a minute ago, for a list that would count every booru here."""
    this = (booru.id, booru.owner_id, booru.name)
    until, numbers = _numbers.get(this, (0.0, None))
    if numbers is None or not may_be_old or until < monotonic():
        numbers = tuple((await db.execute(
            select(func.count(Post.id), func.max(Post.safety == "unsafe"), func.max(Post.created_at))
            .where(visible_posts(booru))
        )).one())
        _numbers[this] = monotonic() + 60, numbers
    count, adult, latest = numbers
    return {
        "apiVersion": API_VERSION,
        "name": booru.name,
        "title": booru.title or booru.name,
        "description": booru.description,
        "contact": booru.contact,
        "posts": count,
        "adult": bool(adult),
        "updatedAt": latest.isoformat() if latest else None,
    }


def find_post_of_file(db: DbSession, booru: PublishedBooru, kind: str, file: str) -> Post | None:
    """The post whose file or thumbnail this name is, if a visitor may see it."""
    named = _FILE.fullmatch(file)
    if named is None:
        return None
    sha256, extension = named.groups()
    post = db.scalar(select(Post).where(Post.sha256 == sha256, visible_posts(booru)))
    if post is None or extension != (post.extension if kind == "posts" else ".jpg"):
        return None
    return post


async def _as_visitors_see(
    db: AsyncSession, booru: PublishedBooru, posts: Sequence[Post], addresses: Addresses
) -> list[dict]:
    tags = await tag_details_of(db, [post.id for post in posts])
    unchanged = await asyncio.to_thread(sent_as_stored, posts, booru.keep_metadata)
    answer = []
    for post in posts:
        file_url, thumb_url = addresses(post)
        source = (post.source or "").strip()
        answer.append({
            "id": post.id,
            "sha256": post.sha256,
            "md5": post.md5 or None,
            "extension": post.extension,
            "fileSize": post.file_size,
            "width": post.width,
            "height": post.height,
            "duration": post.duration,
            "rating": post.safety,
            "tags": [_tag(details) for details in tags[post.id]],
            "createdAt": post.created_at.isoformat() if post.created_at else None,
            # Whatever else an owner noted there is no link, and theirs.
            "source": source if booru.show_sources and _WEB_ADDRESS.fullmatch(source) else None,
            "fileUrl": file_url,
            "thumbUrl": thumb_url,
            # The file sent may not be the one the size and hashes are of.
            "fileChanged": post.sha256 not in unchanged,
        })
    return answer


def _tag(details: dict) -> dict:
    return {
        "name": details["name"],
        "displayName": details["displayName"],
        "category": details["category"],
        "color": details["categoryColor"],
    }
