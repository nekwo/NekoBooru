"""What the library clears out by itself while the app runs."""
from __future__ import annotations

import asyncio

from ..core import watched
from .deleted_posts import remove_old_files
from .files_to_remove import files_due
from .removing import remove_unused_files

_EVERY_SECONDS = 60 * 60


async def keep_tidy() -> None:
    while True:
        await asyncio.sleep(_EVERY_SECONDS)
        await tidy()


async def tidy() -> None:
    await watched("Removing the files of deleted posts", remove_old_files())
    await watched("Removing files that no post has", _remove_files_due())


async def _remove_files_due() -> None:
    await remove_unused_files(await files_due())
