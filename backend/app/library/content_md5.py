"""Fill in the MD5 of posts stored before posts carried one.

Boorus identify an original by its MD5, so a search result on one booru can
only be recognised as a copy imported from another once the library knows its
own files' MD5s. New posts get theirs on upload; this pass reads the older ones
in the background, one file at a time, so a library of thousands of posts does
not hold up startup or starve requests of disk.
"""
from __future__ import annotations

import logging

from ..core import calculate_md5, settings
from ..models import Post
from .backfill import fill_missing
from .upright_sizes import correct_turned_posts

logger = logging.getLogger(__name__)

# Breathing room between files; the pass is background work, not a job.
PAUSE_SECONDS = 0.01


def _file_md5(post: Post) -> str | None:
    try:
        return calculate_md5(settings.posts_dir / post.content_path)
    except OSError:  # missing or unreadable
        return None


async def backfill_md5s() -> int:
    """Hash every live post that has no MD5 yet; returns how many were filled."""
    filled = await fill_missing("md5", _file_md5, pause=PAUSE_SECONDS)
    if filled:
        logger.info("Filled in the MD5 of %d posts", filled)
    return filled


async def run_backfill() -> None:
    """What the app does in the background after a start, for posts an older version stored."""
    for bring_up_to_date in (correct_turned_posts, backfill_md5s):
        try:
            await bring_up_to_date()
        except Exception as exc:  # noqa: BLE001 - background courtesy; retried next start
            logger.warning("Backfill stopped in %s: %s", bring_up_to_date.__name__, exc)
