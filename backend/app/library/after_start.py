"""What the app does for a library in the background after a start."""
from __future__ import annotations

from ..core import record_failure
from .bare_thumbnails import bare_old_thumbnails
from .clean_videos import clean_old_videos
from .content_md5 import backfill_md5s
from .leaving import remove_leaving_accounts
from .upright_sizes import correct_turned_posts


async def run_backfill() -> None:
    """Finish removing deleted accounts, and bring posts an older version stored up to date."""
    # The longest last: it copies whole videos.
    for bring_up_to_date in (
        remove_leaving_accounts, correct_turned_posts, bare_old_thumbnails, backfill_md5s, clean_old_videos
    ):
        try:
            await bring_up_to_date()
        except Exception as exc:  # noqa: BLE001 - the next one can still run; retried next start
            record_failure("Bringing older posts up to date", exc)
