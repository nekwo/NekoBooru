"""Moving one's own posts into the server library, where everybody sees them."""
from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Refusal, require_storage_for
from ..core import settings
from ..media import MediaRefused
from ..models import PoolPost, Post, PostTag, Tag, TagCategory, User
from ..tags import replace_tags_for_post
from .posts import Destination, DuplicatePost, destination_of, ready_for, record_file, store_file
from .removing import remove_unused_file
from .stored_files import inspect_file

logger = logging.getLogger(__name__)


async def move_to_server_library(db: AsyncSession, user: User, post_ids: list[int]) -> dict:
    """``{moved, skipped: [{postId, reason}]}``. Raises Refusal when this user may not add to it at all."""
    await destination_of(db, user.id, "server")
    moved, skipped = 0, []
    for post_id in dict.fromkeys(post_ids):
        reason = await _move_or_say_why_not(db, user.id, post_id)
        if reason:
            skipped.append({"postId": post_id, "reason": reason})
        else:
            moved += 1
    return {"moved": moved, "skipped": skipped}


async def _move_or_say_why_not(db: AsyncSession, user_id: int, post_id: int) -> str | None:
    try:
        to = await destination_of(db, user_id, "server")
        post = await db.scalar(
            select(Post).where(Post.id == post_id, Post.owner_id == user_id, Post.deleted_at.is_(None))
        )
        if post is None:
            return "not_found"
        if to.owner_id == user_id:
            return "already_there"
        await _move(db, post, user_id, to)
        return None
    except DuplicatePost:
        return "already_there"
    except Refusal as exc:
        return exc.detail["code"]
    except (MediaRefused, FileNotFoundError):
        return "file_refused"
    except Exception:
        logger.exception("Could not move post %s to the server library", post_id)
        await db.rollback()
        return "failed"


async def _move(db: AsyncSession, post: Post, user_id: int, to: Destination) -> None:
    old_sha256, old_extension = post.sha256, post.extension
    counted = (post.added_by_id or post.owner_id, post.file_size)
    # The library may keep the file differently, and another one may have it too: work on a copy.
    copy = settings.uploads_dir / f"{uuid.uuid4()}{old_extension}"
    try:
        await asyncio.to_thread(_copy, settings.posts_dir / post.content_path, copy)
        facts = await ready_for(db, to, copy, await asyncio.to_thread(inspect_file, copy))

        async def write_rows(phash: str | None) -> None:
            tags = await _tags_by_name(db, post.id)
            pooled = select(PoolPost).where(PoolPost.post_id == post.id)
            for entry in (await db.scalars(pooled)).all():
                await db.delete(entry)  # a pool holds posts of its own library only
            post.owner_id, post.added_by_id = to.owner_id, user_id
            record_file(post, facts, phash)
            await db.flush()
            # As in create_post(): what holds from here on is what counts.
            if await destination_of(db, user_id, "server") != to:
                raise Refusal(403, "server_library_closed", "The server library was changed meanwhile.")
            if counted[0] != user_id or post.file_size > counted[1]:  # else no more room is taken than before
                await require_storage_for(db, post)
            await replace_tags_for_post(
                db,
                post,
                list(tags),
                categories={name: category for name, (_, category) in tags.items() if category},
                display_names={name: spelling for name, (spelling, _) in tags.items() if spelling},
            )

        await store_file(db, copy, facts, to, write_rows)
    finally:
        copy.unlink(missing_ok=True)
    if (post.sha256, post.extension) != (old_sha256, old_extension):
        await remove_unused_file(db, old_sha256, old_extension)


def _copy(source: Path, copy: Path) -> None:
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, copy)


async def _tags_by_name(db: AsyncSession, post_id: int) -> dict[str, tuple[str | None, str | None]]:
    """Each tag's spelling and category: the server library finds or makes its own under the same name."""
    rows = await db.execute(
        select(Tag.name, Tag.display_name, TagCategory.name)
        .join(PostTag, PostTag.c.tag_id == Tag.id)
        .outerjoin(TagCategory, TagCategory.id == Tag.category_id)
        .where(PostTag.c.post_id == post_id)
        .order_by(Tag.id)
    )
    return {name: (spelling, category) for name, spelling, category in rows}
