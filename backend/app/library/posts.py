"""Creating a post from a file, and giving a post another file: the only ways a file enters a library."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import (
    USE_AI,
    Refusal,
    Rights,
    find_server_library,
    library_for_new_post,
    may_still,
    require_storage,
    rights_of,
)
from ..models import Post, User
from ..tags import process_tags_for_post
from .lookup import post_by_sha256, post_of_file
from .removing import erase_post
from .stored_files import FileFacts, inspect_file, make_thumbnail, place_file, remove_file, remove_metadata

logger = logging.getLogger(__name__)


class DuplicatePost(Exception):
    """The library already has the file. ``post`` is None if it vanished meanwhile.

    ``may_change`` says whether whoever tried to add it may change that post instead.
    """

    def __init__(self, sha256: str, post: Post | None, may_change: bool = False):
        self.sha256 = sha256
        self.post = post
        self.may_change = may_change
        if post is None:
            message = "Same post detected, but the existing post could not be loaded. Refresh and try again."
        elif post.deleted_at is not None:
            message = "Same post detected. This content matches a deleted NekoBooru post."
        else:
            message = "Same post detected. This content already exists in NekoBooru."
        super().__init__(message)


@dataclass
class NewPost:
    added_by_id: int
    source_file: Path
    library: str | None = None  # "mine", "server", or None when the client did not say
    # A copy of a post goes where that one is; None: as library_for_new_post() decides.
    owner_id: int | None = None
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


@dataclass(frozen=True)
class Destination:
    """The library a new post goes into, and what whoever adds it may change there."""

    owner_id: int
    rights: Rights = field(compare=False)
    removes_metadata: bool


async def destination_of(db: AsyncSession, user_id: int, library: str | None) -> Destination:
    """Where a post this account adds goes, as things are now. Raises Refusal."""
    # Read again: a job may run long after its request was let in.
    user = await db.get(User, user_id, populate_existing=True)
    owner_id = library_for_new_post(user, await find_server_library(db), library)
    return await destination_in(db, owner_id, await rights_of(db, user))


async def destination_in(db: AsyncSession, owner_id: int, rights: Rights) -> Destination:
    """This library, for a file of a post that is there already."""
    server = await find_server_library(db)
    return Destination(owner_id, rights, server is not None and server.owner_id == owner_id and server.remove_metadata)


async def _destination(db: AsyncSession, new: NewPost) -> Destination:
    if new.owner_id is None:
        return await destination_of(db, new.added_by_id, new.library)
    user = await db.get(User, new.added_by_id, populate_existing=True)
    return await destination_in(db, new.owner_id, await rights_of(db, user))


async def refuse_known_file(db: AsyncSession, facts: FileFacts, to: Destination) -> None:
    """Raise if this library has the file. That another one has it is nobody's business.

    Nor is it that somebody deleted it from the server library: who may not
    restore that post may add the file, which then takes its place.
    """
    post = await post_of_file(db, facts.sha256, facts.original_sha256, to.owner_id)
    if post is not None and (post.deleted_at is None or to.rights.may_change(post)):
        raise DuplicatePost(facts.original_sha256 or facts.sha256, post, to.rights.may_change(post))


async def _ready_for(db: AsyncSession, to: Destination, source: Path, facts: FileFacts) -> FileFacts:
    """The file as this library keeps it; raises when it has it already, as it was sent or as it is kept."""
    await refuse_known_file(db, facts, to)
    await db.commit()  # frees the connection while the file is worked on
    if to.removes_metadata:
        facts = await asyncio.to_thread(remove_metadata, source, facts)
        await refuse_known_file(db, facts, to)
        await db.commit()
    return facts


async def create_post(db: AsyncSession, new: NewPost, facts: FileFacts | None = None) -> CreatedPost:
    """Store the file as a new post and commit it.

    ``source_file`` is used up: whatever happens, it is gone afterwards.
    ``facts`` saves inspecting a file the caller has already inspected.
    """
    try:
        to = await _destination(db, new)
        facts = facts or await asyncio.to_thread(inspect_file, new.source_file)
        facts = await _ready_for(db, to, new.source_file, facts)
        await require_storage(db, new.added_by_id, facts.file_size)
        await db.commit()  # frees the connection while the file is worked on
        return await _store_new_post(db, new, to, facts)
    finally:
        with contextlib.suppress(OSError):
            new.source_file.unlink(missing_ok=True)


async def _store_new_post(db: AsyncSession, new: NewPost, to: Destination, facts: FileFacts) -> CreatedPost:
    from ..ai import load_options, merge_with_existing, promote_safety, save_analysis_from_result, tag_media_async

    tags, safety = list(new.tags), new.safety
    categories, display_names, warning, tagged = {}, {}, None, None
    opts = load_options()
    wants_tags = opts.tagNewUploads if new.auto_tag is None else new.auto_tag
    if wants_tags and not await may_still(new.added_by_id, USE_AI):
        # The post is still created; who asked for tags is told, who only has the setting is not.
        warning = "Not tagged: an admin has not allowed this account to use the AI." if new.auto_tag else None
    elif wants_tags:
        tagged = await tag_media_async(new.source_file, opts)
        tags, categories = merge_with_existing(tags, tagged, opts)
        display_names = dict(tagged.display_names)
        safety = promote_safety(safety, tagged.safety, opts)
        # Nothing but an error (e.g. the remote worker is offline): the post is
        # still created, and the caller is told it was not tagged.
        if tagged.error and not tagged.all_tags:
            warning = tagged.error

    async def write_rows(phash: str | None) -> None:
        deleted = await post_of_file(db, facts.sha256, facts.original_sha256, to.owner_id)
        if deleted is not None and deleted.deleted_at is not None:
            await erase_post(db, deleted)
        post = Post(
            owner_id=to.owner_id,
            added_by_id=new.added_by_id,
            sha256=facts.sha256,
            original_sha256=facts.original_sha256,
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
        # Nothing else can write from here on, so what holds now holds for the post: tagging may
        # have taken minutes, and an admin may have changed who can add, or the library itself.
        if await _destination(db, new) != to:
            raise Refusal(403, "server_library_closed", "Who can add to the server library was changed meanwhile. Try again.")
        await require_storage(db, new.added_by_id)
        await process_tags_for_post(
            db,
            post.id,
            tags,
            owner_id=to.owner_id,
            # What the caller knows comes from the source site, so it outranks the models.
            categories={**categories, **new.tag_categories},
            display_names={**display_names, **new.tag_display_names},
        )
        if tagged is not None and opts.saveSemanticAnalysis:
            await save_analysis_from_result(db, post.id, tagged, opts=opts, profile=new.auto_tag_profile or "upload")

    await _store(db, new.source_file, facts, to, write_rows)
    return CreatedPost(await post_by_sha256(db, facts.sha256, to.owner_id), warning)


async def replace_post_file(db: AsyncSession, post: Post, source: Path, facts: FileFacts, rights: Rights) -> None:
    """Give a post another file, commit, and remove the old one unless another library has it too."""
    to = await destination_in(db, post.owner_id, rights)
    facts = await _ready_for(db, to, source, facts)
    old_sha256, old_extension, old_size = post.sha256, post.extension, post.file_size

    async def write_rows(phash: str | None) -> None:
        if facts.extension != old_extension.lower():
            post.filename = f"{Path(post.filename).stem}{facts.extension}"
            post.extension = facts.extension
        post.sha256 = facts.sha256
        post.original_sha256 = facts.original_sha256
        post.md5 = facts.md5
        post.file_size = facts.file_size
        post.width = facts.width
        post.height = facts.height
        post.duration = facts.duration
        post.phash = phash
        post.updated_at = datetime.utcnow()
        await db.flush()
        if facts.file_size > old_size:  # a smaller file is welcome over the limit too
            await require_storage(db, post.owner_id)

    await _store(db, source, facts, to, write_rows)
    await _remove_unused_file(db, old_sha256, old_extension)


async def _store(
    db: AsyncSession,
    source: Path,
    facts: FileFacts,
    to: Destination,
    write_rows: Callable[[str | None], Awaitable[None]],
) -> None:
    """Write the rows, move the file into storage, commit; on failure undo all of it.

    The rows go first. SQLite has one writer at a time, so from then until the
    commit no other request can store or remove this file, and a file that some
    library already has is left as it is.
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
            await refuse_known_file(db, facts, to)
            raise DuplicatePost(facts.sha256, None) from exc
        raise
    finally:
        thumb.unlink(missing_ok=True)


async def _remove_unused_file(db: AsyncSession, sha256: str, extension: str) -> None:
    """Remove a file from storage unless a post in any library, deleted ones included, still has it."""
    try:
        # An update takes SQLite's write lock even when it matches nothing, so
        # nobody can add a post with this file between the check and the removal.
        await db.execute(Post.__table__.update().where(Post.id < 0).values(sha256=sha256))
        still_used = set((await db.execute(select(Post.extension).where(Post.sha256 == sha256))).scalars())
        if extension not in still_used:
            await asyncio.to_thread(remove_file, sha256, extension, keep_previews=bool(still_used))
        await db.commit()
    except Exception:
        logger.exception("Could not remove the unused file %s%s", sha256, extension)
        await db.rollback()
