"""Removing the accounts that are leaving, with everything only they own."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import delete, select, update

from ..accounts import leaving_accounts, remove_account
from ..ai import end_jobs_of
from ..core import async_session, record_failure
from ..media import files_are_here, remove_uploads_of
from ..models import Post
from .cdn_clearing import clear_from_cdn
from .files_to_remove import write_down
from .lookup import has_file
from .optimize import stop_optimizing
from .stored_files import remove_file

_PORTION = 50
_PAUSE_SECONDS = 0.05  # between portions, for whoever else waits to write

_one_at_a_time = asyncio.Lock()
# The event loop alone would not keep them alive.
_tasks: set[asyncio.Task] = set()
_ending: list[Callable[[int], Awaitable[None]]] = [end_jobs_of, stop_optimizing]


def before_leaving(end: Callable[[int], Awaitable[None]]) -> None:
    """Have ``end(user_id)`` stop an account's work before its library goes; for the packages above this one."""
    _ending.append(end)


def remove_in_background() -> None:
    task = asyncio.create_task(remove_leaving_accounts())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def remove_leaving_accounts() -> None:
    """Remove every account marked as leaving. What a restart cut off goes on where it was."""
    async with _one_at_a_time:
        for user_id in await leaving_accounts():
            try:
                for end in _ending:
                    await end(user_id)
                await _remove_posts(user_id)
                await asyncio.to_thread(remove_uploads_of, user_id)
                await remove_account(user_id)
            except Exception as exc:  # noqa: BLE001 - tried again with the next one, or the next start
                record_failure("Removing a deleted account", exc)


async def _remove_posts(owner_id: int) -> None:
    """Remove the library's posts, and each file that no other library has."""
    while True:
        async with async_session() as db:
            # Takes SQLite's write lock although it matches nothing: until the commit nobody
            # adds a post with one of these files.
            await db.execute(update(Post).where(Post.id < 0).values(sha256=""))
            own = select(Post.id, Post.sha256, Post.extension).where(Post.owner_id == owner_id)
            going = (await db.execute(own.limit(_PORTION))).all()
            if not going:
                return
            # What hangs on a post (tags, notes, saved analysis and so on) goes with its row.
            await db.execute(delete(Post).where(Post.id.in_([post.id for post in going])))
            hashes = {post.sha256 for post in going}
            others = await db.execute(select(Post.sha256, Post.extension).where(Post.sha256.in_(hashes), has_file()))
            kept = set(others.tuples())
            unused = {(post.sha256, post.extension) for post in going} - kept
            clear_from_cdn(db, *hashes)
            # Before the commit: cut off here, the rows are still there to name the files.
            left = await asyncio.to_thread(_remove_files, unused, {sha256 for sha256, _ in kept})
            await write_down(db, left)
            await db.commit()
        await asyncio.sleep(_PAUSE_SECONDS)


def _remove_files(files: set[tuple[str, str]], still_used: set[str]) -> list[tuple[str, str]]:
    """Returns those that could not be removed yet."""
    # An object storage takes its time for each, and the database is locked meanwhile.
    with ThreadPoolExecutor(1 if files_are_here() else 16) as at_once:
        removed = at_once.map(lambda file: remove_file(*file, keep_previews=file[0] in still_used), files)
        return [file for file, done in zip(files, removed) if not done]
