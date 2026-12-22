"""Creating a post from a file, and giving a post another file: the only ways a file enters a library."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Post
from ..tags import process_tags_for_post
from .lookup import post_by_sha256
from .stored_files import FileFacts, inspect_file, make_thumbnail, place_file, remove_file

logger = logging.getLogger(__name__)


class DuplicatePost(Exception):
    """A library the user can see already has this file. ``post`` is None if it vanished meanwhile."""

    def __init__(self, sha256: str, post: Post | None):
        self.sha256 = sha256
        self.post = post
        if post is None:
            message = "Same post detected, but the existing post could not be loaded. Refresh and try again."
        elif post.deleted_at is not None:
            message = "Same post detected. This content matches a deleted NekoBooru post."
        else:
            message = "Same post detected. This content already exists in NekoBooru."
        super().__init__(message)


class FileInAnotherLibrary(Exception):
    """A library the user cannot see has this file. Says nothing about that post."""

    def __init__(self, sha256: str):
        self.sha256 = sha256
        super().__init__(
            "This exact file already exists in another user's library. Each library "
            "keeps its own content, so it can't be uploaded again here."
        )


@dataclass
class NewPost:
    owner_id: int
    source_file: Path
    filename: str | None = None  # None: the source file's own name
    safety: str = "safe"
    source: str | None = None
    tags: list[str] = field(default_factory=list)
    # The category and spelling the caller already knows, keyed by tag name.
    tag_categories: dict[str, str] = field(default_factory=dict)
    tag_display_names: dict[str, str] = field(default_factory=dict)
    auto_tag: bool | None = False  # None: as the tagNewUploads setting says
    auto_tag_profile: str | None = None


@dataclass
class CreatedPost:
    post: Post
    auto_tag_warning: str | None = None


async def refuse_known_file(db: AsyncSession, sha256: str, visible_owner_ids: list[int]) -> None:
    """Raise if any library has this file; the hash is unique across all of them."""
    post = await post_by_sha256(db, sha256)
    if post is None:
        return
    if post.owner_id in visible_owner_ids:
        raise DuplicatePost(sha256, post)
    raise FileInAnotherLibrary(sha256)


async def create_post(
    db: AsyncSession, new: NewPost, visible_owner_ids: list[int], facts: FileFacts | None = None
) -> CreatedPost:
    """Store the file as a new post and commit it.

    ``source_file`` is used up: whatever happens, it is gone afterwards.
    ``facts`` saves inspecting a file the caller has already inspected.
    """
    try:
        facts = facts or await asyncio.to_thread(inspect_file, new.source_file)
        await refuse_known_file(db, facts.sha256, visible_owner_ids)
        await db.commit()  # frees the connection while the file is worked on
        return await _store_new_post(db, new, facts, visible_owner_ids)
    finally:
        with contextlib.suppress(OSError):
            new.source_file.unlink(missing_ok=True)


async def _store_new_post(
    db: AsyncSession, new: NewPost, facts: FileFacts, visible_owner_ids: list[int]
) -> CreatedPost:
    from ..ai import load_options, merge_with_existing, promote_safety, save_analysis_from_result, tag_media_async

    tags, safety = list(new.tags), new.safety
    categories, display_names, warning, tagged = {}, {}, None, None
    opts = load_options()
    if opts.tagNewUploads if new.auto_tag is None else new.auto_tag:
        tagged = await tag_media_async(new.source_file, opts)
        tags, categories = merge_with_existing(tags, tagged, opts)
        display_names = dict(tagged.display_names)
        safety = promote_safety(safety, tagged.safety, opts)
        # Nothing but an error (e.g. the remote worker is offline): the post is
        # still created, and the caller is told it was not tagged.
        if tagged.error and not tagged.all_tags:
            warning = tagged.error

    async def write_rows(phash: str | None) -> None:
        post = Post(
            owner_id=new.owner_id,
            sha256=facts.sha256,
            filename=new.filename or new.source_file.name,
            extension=facts.extension,
            file_size=facts.file_size,
            width=facts.width,
            height=facts.height,
            duration=facts.duration,
            safety=safety,
            source=new.source,
            phash=phash,
            md5=facts.md5,
        )
        db.add(post)
        await db.flush()
        await process_tags_for_post(
            db,
            post.id,
            tags,
            owner_id=new.owner_id,
            # What the caller knows comes from the source site, so it outranks the models.
            categories={**categories, **new.tag_categories},
            display_names={**display_names, **new.tag_display_names},
        )
        if tagged is not None and opts.saveSemanticAnalysis:
            await save_analysis_from_result(db, post.id, tagged, opts=opts, profile=new.auto_tag_profile or "upload")

    await _store(db, new.source_file, facts, visible_owner_ids, write_rows)
    return CreatedPost(await post_by_sha256(db, facts.sha256), warning)


async def replace_post_file(db: AsyncSession, post: Post, source: Path, facts: FileFacts) -> None:
    """Give a post another file, commit, and remove the old one."""
    old_sha256, old_extension = post.sha256, post.extension

    async def write_rows(phash: str | None) -> None:
        if facts.extension != old_extension.lower():
            post.filename = f"{Path(post.filename).stem}{facts.extension}"
            post.extension = facts.extension
        post.sha256 = facts.sha256
        post.md5 = facts.md5
        post.file_size = facts.file_size
        post.width = facts.width
        post.height = facts.height
        post.duration = facts.duration
        post.phash = phash
        post.updated_at = datetime.utcnow()
        await db.flush()

    await _store(db, source, facts, [post.owner_id], write_rows)
    await _remove_unused_file(db, old_sha256, old_extension)


async def _store(
    db: AsyncSession,
    source: Path,
    facts: FileFacts,
    visible_owner_ids: list[int],
    write_rows: Callable[[str | None], Awaitable[None]],
) -> None:
    """Write the rows, move the file into storage, commit; on failure undo all of it.

    The rows go first. A hash belongs to one post, and SQLite has one writer at
    a time, so from then until the commit no other request can store or remove
    this file, and a file that is already someone's is never touched.
    """
    thumb, phash = await asyncio.to_thread(make_thumbnail, source, facts)
    placing = False
    try:
        await write_rows(phash)
        placing = True
        await asyncio.to_thread(place_file, source, thumb, facts)
        await db.commit()
    except BaseException as exc:
        await db.rollback()
        if placing:
            await _remove_unused_file(db, facts.sha256, facts.extension)
        elif isinstance(exc, IntegrityError) and "posts.sha256" in str(exc):
            # Someone added the same file since the caller's check.
            await refuse_known_file(db, facts.sha256, visible_owner_ids)
            raise DuplicatePost(facts.sha256, None) from exc
        raise
    finally:
        thumb.unlink(missing_ok=True)


async def _remove_unused_file(db: AsyncSession, sha256: str, extension: str) -> None:
    try:
        # An update takes SQLite's write lock even when it matches nothing, so
        # nobody can add a post with this file between the check and the removal.
        await db.execute(Post.__table__.update().where(Post.id < 0).values(sha256=sha256))
        if await post_by_sha256(db, sha256) is None:
            await asyncio.to_thread(remove_file, sha256, extension)
        await db.commit()
    except Exception:
        logger.exception("Could not remove the unused file %s%s", sha256, extension)
        await db.rollback()
