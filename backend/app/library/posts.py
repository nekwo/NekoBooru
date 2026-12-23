"""Creating a post from a file, and giving a post another file: the only ways a file enters a library."""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from dataclasses import dataclass, field, replace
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
    require_storage_for,
    rights_of,
)
from ..core import settings
from ..media import checked_in_turn, files_are_here, name_as_sent
from ..models import Post, User
from ..tags import process_tags_for_post
from .blocked_files import refuse_blocked_file
from .files_to_remove import cross_off, write_down, write_down_upload
from .lookup import post_by_sha256, post_of_file
from .removing import erase_post, remove_unused_file
from .stored_files import (
    FileFacts,
    inspect_in_turn,
    link_or_copy,
    make_thumbnail_in_turn,
    place_file,
    remove_metadata,
    send_ahead,
)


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
    is_a_copy: bool = False  # made for this, and gone afterwards whatever happens; else see create_post()
    library: str | None = None  # "mine", "server", or None when the client did not say
    # A copy of a post goes where that one is; None: as library_for_new_post() decides.
    owner_id: int | None = None
    filename: str | None = None  # None: the source file's own name
    original_name: str | None = None  # what whoever sent the file calls it
    safety: str = "safe"
    source: str | None = None
    tags: list[str] = field(default_factory=list)
    # The category and spelling the caller already knows, keyed by tag name.
    tag_categories: dict[str, str] = field(default_factory=dict)
    tag_display_names: dict[str, str] = field(default_factory=dict)
    auto_tag: bool | None = False  # None: as the tagNewUploads setting says
    auto_tag_profile: str | None = None
    tag_afterwards: bool = False  # save the post first, and have it tagged when its turn comes


@dataclass
class CreatedPost:
    post: Post
    auto_tag_warning: str | None = None
    tagging: str | None = None  # "waiting" when it is tagged afterwards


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
    """Raise if this library has the file, or an admin deleted it there. That another one has it is nobody's business.

    A file an admin blocked is refused for everybody, whatever is here already.
    """
    await refuse_blocked_file(db, facts.sha256, facts.original_sha256)
    post = await post_of_file(db, facts.sha256, facts.original_sha256, to.owner_id)
    if post is not None:
        await _refuse_unless_it_makes_way(db, post, facts, to)


async def _refuse_unless_it_makes_way(db: AsyncSession, post: Post, facts: FileFacts, to: Destination) -> None:
    """A mark does for who might have restored the post, and what a contributor deleted themself for everybody else."""
    may_restore = to.rights.may_restore(post)
    if post.file_removed_at is not None and may_restore:
        return
    if post.deleted_at is None or may_restore:
        raise DuplicatePost(facts.original_sha256 or facts.sha256, post, may_restore)
    by_whoever_added_it = post.deleted_by_id is not None and post.deleted_by_id == post.added_by_id
    if not by_whoever_added_it or await db.scalar(select(User.is_admin).where(User.id == post.deleted_by_id)):
        raise Refusal(
            403, "deleted_by_admin", "This file was deleted from the server library. Ask an admin to restore or add it."
        )


async def ready_for(db: AsyncSession, to: Destination, source: Path, facts: FileFacts) -> FileFacts:
    """The file as this library keeps it; raises when it has it already, as it was sent or as it is kept."""
    await refuse_known_file(db, facts, to)
    await db.commit()  # frees the connection while the file is worked on
    if to.removes_metadata:
        facts = await checked_in_turn(to.rights.user_id, source, remove_metadata, source, facts)
        await refuse_known_file(db, facts, to)
        await db.commit()
    return facts


async def create_post(db: AsyncSession, new: NewPost, facts: FileFacts | None = None) -> CreatedPost:
    """Store the file as a new post and commit it.

    ``source_file`` is gone once there is a post of it, or the library refuses it for good. After any other
    failure it is there as it was sent, so that this can be tried again.
    ``facts`` saves inspecting a file the caller has already inspected.
    """
    if new.is_a_copy:
        return await _create_from_copy(db, new, facts)
    sent = new.source_file
    # On its way into the library a file is moved, and written anew without its hidden details.
    # Named like any upload, so that one left by a crash is cleared away with those.
    copy = settings.uploads_dir / f"{uuid.uuid4()}{sent.suffix.lower()}"
    try:
        await asyncio.to_thread(link_or_copy, sent, copy)
        new = replace(new, source_file=copy, filename=new.filename or sent.name)
        created = await _create_from_copy(db, new, facts)
    except Exception as exc:
        if _is_final(exc):
            _remove(sent)
        raise
    finally:
        _remove(copy)
    _remove(sent)
    return created


def _is_final(exc: Exception) -> bool:
    """Whether trying the same file again would end the same. One an admin deleted may still go into another library."""
    return (isinstance(exc, DuplicatePost) and exc.post is not None) or (
        isinstance(exc, Refusal) and exc.detail["code"] == "file_blocked"
    )


def _remove(path: Path) -> None:
    with contextlib.suppress(OSError):  # being looked at, on Windows; it goes with the abandoned uploads
        path.unlink(missing_ok=True)


async def _create_from_copy(db: AsyncSession, new: NewPost, facts: FileFacts | None) -> CreatedPost:
    try:
        to = await _destination(db, new)
        facts = facts or await inspect_in_turn(new.added_by_id, new.source_file)
        facts = await ready_for(db, to, new.source_file, facts)
        await require_storage(db, new.added_by_id, facts.file_size)
        await db.commit()  # frees the connection while the file is worked on
        return await _store_new_post(db, new, to, facts)
    finally:
        _remove(new.source_file)


async def _store_new_post(db: AsyncSession, new: NewPost, to: Destination, facts: FileFacts) -> CreatedPost:
    from ..ai import (
        load_options,
        merge_with_existing,
        promote_safety,
        save_analysis_from_result,
        tag_afterwards,
        tag_media_async,
    )

    tags, safety = list(new.tags), new.safety
    categories, display_names, warning, tagged = {}, {}, None, None
    opts = load_options()
    wants_tags = opts.tagNewUploads if new.auto_tag is None else new.auto_tag
    if wants_tags and not await may_still(new.added_by_id, USE_AI):
        # The post is still created; who asked for tags is told, who only has the setting is not.
        warning = "Not tagged: an admin has not allowed this account to use the AI." if new.auto_tag else None
        wants_tags = False
    elif wants_tags and not new.tag_afterwards:
        tagged = await tag_media_async(new.source_file, opts)
        tags, categories = merge_with_existing(tags, tagged, opts)
        display_names = dict(tagged.display_names)
        safety = promote_safety(safety, tagged.safety, opts, tagged.unsafe_seen)
        # Nothing but an error (e.g. the remote worker is offline): the post is
        # still created, and the caller is told it was not tagged.
        if tagged.error and not tagged.all_tags:
            warning = tagged.error

    async def write_rows(phash: str | None) -> None:
        post = Post(
            owner_id=to.owner_id,
            added_by_id=new.added_by_id,
            sha256=facts.sha256,
            original_sha256=facts.original_sha256,
            original_md5=facts.original_md5,
            filename=new.filename or new.source_file.name,
            original_name=name_as_sent(new.original_name),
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
        now = await _destination(db, new)
        if now != to:
            raise Refusal(403, "server_library_closed", "Who can add to the server library was changed meanwhile. Try again.")
        await require_storage(db, new.added_by_id)
        await process_tags_for_post(
            db,
            post.id,
            tags,
            owner_id=to.owner_id,
            rights=now.rights,
            # What the caller knows comes from the source site, so it outranks the models.
            categories={**categories, **new.tag_categories},
            display_names={**display_names, **new.tag_display_names},
        )
        if tagged is not None and opts.saveSemanticAnalysis:
            await save_analysis_from_result(db, post.id, tagged, opts=opts, profile=new.auto_tag_profile or "upload")
        if wants_tags and tagged is None:
            await tag_afterwards(db, post, new.added_by_id, new.auto_tag_profile)

    await store_file(db, new.source_file, facts, to, write_rows)
    return CreatedPost(
        await post_by_sha256(db, facts.sha256, to.owner_id), warning, "waiting" if wants_tags and tagged is None else None
    )


async def replace_post_file(db: AsyncSession, post: Post, source: Path, facts: FileFacts, rights: Rights) -> None:
    """Give a post another file, commit, and remove the old one unless another library has it too."""
    to = await destination_in(db, post.owner_id, rights)
    facts = await ready_for(db, to, source, facts)
    old_sha256, old_extension, old_size = post.sha256, post.extension, post.file_size

    async def write_rows(phash: str | None) -> None:
        await record_file(db, post, facts, phash)
        if facts.file_size > old_size:  # a smaller file is welcome over the limit too
            await require_storage_for(db, post)

    await store_file(db, source, facts, to, write_rows)
    await remove_unused_file(db, old_sha256, old_extension)


async def record_file(db: AsyncSession, post: Post, facts: FileFacts, phash: str | None) -> None:
    """Make this the post's file, and write down that the one it had may have to go."""
    old = post.sha256, post.extension
    if facts.extension != post.extension.lower():
        post.filename = f"{Path(post.filename).stem}{facts.extension}"
        post.extension = facts.extension
    post.sha256 = facts.sha256
    post.original_sha256 = facts.original_sha256
    post.original_md5 = facts.original_md5
    post.md5 = facts.md5
    post.file_size = facts.file_size
    post.width = facts.width
    post.height = facts.height
    post.duration = facts.duration
    post.phash = phash
    post.updated_at = datetime.utcnow()
    await db.flush()  # first, so that it is told when another post has the file
    await write_down(db, [old])


async def store_file(
    db: AsyncSession,
    source: Path,
    facts: FileFacts,
    to: Destination,
    write_rows: Callable[[str | None], Awaitable[None]],
) -> None:
    """Write the rows, move the file into storage, commit; on failure undo all of it.

    A mark, or a deleted post that may go, makes room; one that was deleted since
    refuse_known_file() asked, and may not go, is refused here.

    The rows go first. SQLite has one writer at a time, so from then until the
    commit no other request can store or remove this file, and a file that some
    library already has is left as it is. The file is written down before all that,
    so that it goes one day when the app is killed in the middle.
    """
    thumb, phash = await make_thumbnail_in_turn(to.rights.user_id, source, facts)
    written_down, freed = False, []
    try:
        await write_down_upload(facts.sha256, facts.extension)
        written_down = True
        if not files_are_here():
            await asyncio.to_thread(send_ahead, source, thumb, facts)
        # A deleted post, a mark, or both.
        while in_the_way := await post_of_file(db, facts.sha256, facts.original_sha256, to.owner_id):
            if in_the_way.deleted_at is None:  # the post this file is for, or the database refuses the second one
                break
            await _refuse_unless_it_makes_way(db, in_the_way, facts, to)
            freed.append((in_the_way.sha256, in_the_way.extension))
            await erase_post(db, in_the_way)
        await write_rows(phash)
        await refuse_blocked_file(db, facts.sha256, facts.original_sha256)  # blocked since the first check
        await asyncio.to_thread(place_file, source, thumb, facts)
        await cross_off(db, facts.sha256, facts.extension)
        await db.commit()
    except BaseException as exc:
        await db.rollback()
        if written_down:
            await remove_unused_file(db, facts.sha256, facts.extension)
        if isinstance(exc, IntegrityError) and "posts.sha256" in str(exc):
            # Someone added the same file since the caller's check.
            await refuse_known_file(db, facts, to)
            raise DuplicatePost(facts.sha256, None) from exc
        raise
    finally:
        thumb.unlink(missing_ok=True)
    for sha256, extension in freed:
        await remove_unused_file(db, sha256, extension)
