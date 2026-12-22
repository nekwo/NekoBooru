"""An admin taking a post off the server, and with it, if they say so, the same file in every other library."""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import and_, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import record_admin_action, visible_to
from ..core import settings
from ..models import Post, UploadArtifact, UploadJob, User
from .blocked_files import block_file
from .optimize_previews import forget_previews
from .removing import erase_post, remove_unused_file
from .reports import report_reasons

logger = logging.getLogger(__name__)


async def take_down(db: AsyncSession, admin: User, post_id: int, *, block: bool, everywhere: bool) -> dict | None:
    """``{removed, otherCopies}``, or None for a post that is neither reported nor shown to this admin.

    Unlike a deleted post, which can be restored, nothing of it is kept: the row
    goes, and the file unless another library has it. ``otherCopies`` counts the
    posts of the same file in other libraries, deleted ones too: with
    ``everywhere`` those taken out as well, without it those still there.
    """
    reasons = await report_reasons(db, post_id)
    allowed = or_(visible_to(Post.owner_id, admin), Post.id == post_id if reasons else false())
    post = await db.scalar(select(Post).where(Post.id == post_id, Post.deleted_at.is_(None), allowed))
    if post is None:
        return None
    owner = await db.scalar(select(User.username).where(User.id == post.owner_id))
    record_admin_action(db, admin, "post_removed", f"#{post.id} of {owner}{', and every copy of it' if everywhere else ''}")
    await db.flush()  # from here on nobody else can add the file
    if block:
        await block_file(db, admin, post.sha256, post.original_sha256, "\n".join(reasons) or None)
    copies = list(await db.scalars(_posts_of_the_same_file(post)))
    gone = [post, *(copies if everywhere else ())]
    files = {(each.sha256, each.extension) for each in gone}
    leftovers = [path for each in gone for path in await _upload_leftovers(db, each)]
    for each in gone:
        await erase_post(db, each)
    await db.commit()
    for path in [*leftovers, *forget_previews({each.id for each in gone})]:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:  # being served, on Windows; what is in the cache does not last
            logger.warning("Could not remove %s: %s", path, exc)
    for sha256, extension in files:
        await remove_unused_file(db, sha256, extension)
    return {"removed": len(gone), "otherCopies": len(copies)}


async def _upload_leftovers(db: AsyncSession, post: Post) -> list[Path]:
    """What the upload job that brought the post still keeps of it; its uploader could look at that for a day more."""
    left = select(UploadArtifact).join(UploadJob).where(
        UploadJob.owner_id == (post.added_by_id or post.owner_id),
        or_(
            UploadArtifact.sha256.in_(_hashes(post)),
            and_(UploadJob.result_post_id == post.id, UploadJob.kind == "remote_clip"),
        ),
    )
    artifacts = list(await db.scalars(left))
    for artifact in artifacts:
        await db.delete(artifact)
    return [settings.cache_dir / artifact.relative_path for artifact in artifacts]


def _hashes(post: Post) -> list[str]:
    return [sha256 for sha256 in (post.sha256, post.original_sha256) if sha256]


def _posts_of_the_same_file(post: Post):
    hashes = _hashes(post)
    same = or_(Post.sha256.in_(hashes), Post.original_sha256.in_(hashes))
    return select(Post).where(same, Post.id != post.id)
