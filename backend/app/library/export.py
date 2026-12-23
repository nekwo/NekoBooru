"""An account's files with what it wrote about them, as one ZIP that is made while it is sent.

Nothing is compressed, written to the disk or held in memory as a whole, and the database
is only asked in short trips between the files: sending a large library takes hours.
"""
from __future__ import annotations

import asyncio
import io
import json
import re
from collections.abc import AsyncIterator, Iterable, Iterator
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..accounts import rights_now, who_added
from ..core import async_session
from ..media import StoredFile, original
from ..models import Comment, Note, Pool, Post, PoolPost, Tag
from .lookup import among
from .written import names_of_authors

_CHUNK = 1024 * 1024
_PORTION = 200
_LONGEST_NAME = 100
_NOT_IN_WINDOWS_NAMES = re.compile(r'[<>:"/\\|?*]')


async def export_library(user_id: int) -> AsyncIterator[bytes]:
    """The ZIP, piece by piece: ``files/`` and, last, ``library.json``.

    What the account added to somebody else's library is in it as long as it may change that.
    """
    async with async_session() as db:
        may_change = (await rights_now(db, user_id)).posts
        rows = await db.execute(
            select(Post.id, Post.sha256, Post.extension, Post.filename, Post.original_name, Post.created_at)
            .where(who_added() == user_id, Post.deleted_at.is_(None), may_change)
            .order_by(Post.id)
        )
        posts = rows.all()
    names: dict[int, str] = {}  # the posts whose file is in the ZIP
    sent = _Pieces()
    # Not a "with": when the download is broken off, the file being sent has to be let go of first.
    archive = ZipFile(sent, "w", ZIP_STORED)
    for post in posts:
        stored = original(post.sha256, post.extension)
        name = f"files/{post.id} {_safe_stem(post.original_name or post.filename)}{post.extension}"
        pieces = _add_file(archive, name, stored, post.created_at)
        try:
            while await asyncio.to_thread(next, pieces, None) is not None:
                yield sent.take()
        except FileNotFoundError:  # deleted or replaced since the list was read
            continue
        names[post.id] = name
    with archive.open(_entry("library.json", datetime.utcnow()), "w", force_zip64=True) as about:
        async for text in _library_json(user_id, names):
            about.write(text.encode("utf-8"))
            yield sent.take()
    archive.close()
    yield sent.take()


class _Pieces(io.RawIOBase):
    """What a ZipFile writes to: keeps it until it is taken."""

    def __init__(self):
        self._pieces: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self._pieces.append(bytes(data))
        return len(data)

    def take(self) -> bytes:
        pieces, self._pieces = self._pieces, []
        return b"".join(pieces)


def _add_file(archive: ZipFile, name: str, stored: StoredFile, created_at: datetime | None) -> Iterator[bool]:
    """Write the file into the archive, stopping after every chunk so that it can be sent."""
    with stored.local() as path, path.open("rb") as source:
        # Room for sizes over 4 GB is only made when asked for beforehand.
        with archive.open(_entry(name, created_at), "w", force_zip64=path.stat().st_size >= 2**31) as target:
            while chunk := source.read(_CHUNK):
                target.write(chunk)
                yield True


def _entry(name: str, at: datetime | None) -> ZipInfo:
    # A ZIP knows no year before 1980.
    return ZipInfo(name, (at if at and at.year >= 1980 else datetime(1980, 1, 1)).timetuple()[:6])


def _safe_stem(filename: str) -> str:
    """The name without its extension, as every system can store it; the post's id goes before it."""
    stem = _NOT_IN_WINDOWS_NAMES.sub("_", Path(filename).stem)
    stem = "".join(character for character in stem if character.isprintable())
    return stem[:_LONGEST_NAME].strip(" .") or "file"


async def _library_json(user_id: int, names: dict[int, str]) -> AsyncIterator[str]:
    yield f'{{"exportedAt": "{datetime.utcnow().isoformat()}Z",\n"posts": ['
    separator = "\n"
    ids_in_order = list(names)
    for start in range(0, len(ids_in_order), _PORTION):
        ids = ids_in_order[start:start + _PORTION]
        async with async_session() as db:
            found = await db.execute(
                select(Post)
                .options(
                    selectinload(Post.tags).selectinload(Tag.category),
                    selectinload(Post.notes), selectinload(Post.comments), selectinload(Post.favorites),
                )
                .where(Post.id.in_(among(ids)))
                .order_by(Post.id)
            )
            posts = found.scalars().all()
            written = [each for post in posts for each in (*post.notes, *post.comments)]
            authors = await db.run_sync(names_of_authors, written)
            described = [_describe(post, names[post.id], user_id, authors) for post in posts]
        for text in _as_items(described, separator):
            yield text
            separator = ",\n"
    yield '\n],\n"pools": ['
    async with async_session() as db:
        found = await db.execute(select(Pool).where(Pool.owner_id == user_id).order_by(Pool.id))
        pools = found.scalars().all()
        entries = await db.execute(
            select(PoolPost.pool_id, PoolPost.post_id)
            .where(PoolPost.pool_id.in_(select(Pool.id).where(Pool.owner_id == user_id)))
            .order_by(PoolPost.order, PoolPost.id)
        )
        members: dict[int, list[str]] = {pool.id: [] for pool in pools}
        for pool_id, post_id in entries:
            if post_id in names and pool_id in members:
                members[pool_id].append(names[post_id])
    for text in _as_items(
        [{"name": pool.name, "description": pool.description, "files": members[pool.id]} for pool in pools], "\n"
    ):
        yield text
    yield '\n],\n"writtenElsewhere": '
    yield json.dumps(await _written_elsewhere(user_id, names), ensure_ascii=False)
    yield "}\n"


async def _written_elsewhere(user_id: int, names: dict[int, str]) -> dict:
    """What the account wrote on posts of others that are not in the ZIP; ``sha256`` is the post's file."""

    async def of(kind) -> list[tuple]:
        own = select(kind, Post.sha256).join(Post, Post.id == kind.post_id)
        rows = (await db.execute(own.where(kind.author_id == user_id, Post.owner_id != user_id).order_by(kind.id))).tuples()
        return [(written, sha256) for written, sha256 in rows if written.post_id not in names]

    async with async_session() as db:
        return {
            "comments": [
                {"sha256": sha256, "text": comment.text, "at": _utc(comment.created_at)} for comment, sha256 in await of(Comment)
            ],
            "notes": [{"sha256": sha256, **_place(note), "text": note.text} for note, sha256 in await of(Note)],
        }


def _as_items(items: Iterable[dict], separator: str) -> Iterator[str]:
    for item in items:
        yield separator + json.dumps(item, ensure_ascii=False)
        separator = ",\n"


def _describe(post: Post, name: str, user_id: int, authors: dict[int, str]) -> dict:
    return {
        "file": name,
        "originalName": post.original_name or post.filename,
        "sha256": post.sha256,
        "rating": post.safety,
        "source": post.source,
        "addedAt": _utc(post.created_at),
        "changedAt": _utc(post.updated_at),
        "favorite": any(favorite.user_id == user_id for favorite in post.favorites),
        "tags": [{"name": tag.name, "category": tag.category.name if tag.category else "general"} for tag in post.tags],
        "notes": [{**_place(note), "text": note.text, "author": authors.get(note.author_id)} for note in post.notes],
        # In somebody else's library, what others wrote is not this account's to take.
        "comments": [
            {"text": comment.text, "at": _utc(comment.created_at), "author": authors.get(comment.author_id)}
            for comment in post.comments if user_id in (post.owner_id, comment.author_id)
        ],
    }


def _place(note: Note) -> dict:
    return {"x": note.x, "y": note.y, "width": note.width, "height": note.height}


def _utc(at: datetime | None) -> str | None:
    return f"{at.isoformat()}Z" if at else None
