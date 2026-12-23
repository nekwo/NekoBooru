"""Starting yt-dlp in a process of its own, and talking to it.

A page yt-dlp reads can keep it busy for a long time and make it take much memory. In the server that would
be everybody's time and memory; here it has so much of both, and is stopped. ytdlp/child.py is the other end.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from ..core import SettingsManager, async_session, settings
from ..media import SINGLE_FILE_ONLY, subprocess_options
from ..models import User
from ..process_limits import ProcessTree
from ..runtime_paths import is_frozen
from ..ytdlp import CHILD_ARGUMENT
from .ytdlp_copy import updated_copy

logger = logging.getLogger(__name__)

# Until it knows what is on the page, and from then on: a long broadcast downloads slowly.
READ_SECONDS = 5 * 60
DOWNLOAD_SECONDS = 6 * 3600
_LOOK_EVERY = 0.25
# Longer than any answer it gives.
_LONGEST_ANSWER = 16 * 1024 * 1024


class YtdlpFailed(Exception):
    """``kind``: not_installed, too_large, too_slow, stopped, no_javascript, or failed, when the text is yt-dlp's own."""

    def __init__(self, kind: str, message: str = "", version: str = "unknown"):
        super().__init__(message)
        self.kind = kind
        self.version = version


def run_ytdlp(
    do: str,
    *,
    url: str = "",
    options: dict | None = None,
    cookies: str | None = None,
    most_bytes: int = 0,
    section: tuple[float, float] | None = None,
    copy: Path | None = None,
    check: Callable[[], None] = lambda: None,
    on_found: Callable[[dict], None] = lambda _found: None,
    on_progress: Callable[[dict], None] = lambda _progress: None,
) -> dict:
    """``read`` what is on a page, ``download`` it, or tell ``about`` yt-dlp itself. Blocks until that is done.

    Returns what is on the page. ``check`` is called several times a second, also while nothing happens:
    what it raises, or on_found or on_progress, stops yt-dlp and everything it started.
    ``section``: only from one second to another. Raises YtdlpFailed.
    """
    copy = copy or updated_copy()
    task = {
        "do": do, "url": url, "options": options or {}, "cookies": cookies, "mostBytes": most_bytes, "section": section,
        "copy": str(copy) if copy else None, "path": [folder for folder in sys.path if folder],
        "allowPrivateFetch": settings.allow_private_fetch, "managed": settings.managed,
        "toolMemoryMb": settings.media_tool_memory_mb, "singleFileOnly": SINGLE_FILE_ONLY,
    }
    found: dict = {}
    deadline = time.monotonic() + READ_SECONDS
    with _child(task) as answers:
        while True:
            check()
            if time.monotonic() > deadline:
                raise YtdlpFailed("too_slow", "the site took too long to answer" if not found else "it took too long")
            try:
                answer = answers.get(timeout=_LOOK_EVERY)
            except queue.Empty:
                continue
            if answer is None:
                raise YtdlpFailed("stopped", "yt-dlp stopped unexpectedly. It may have needed more memory than it may use.")
            if "found" in answer:
                found = answer["found"]
                deadline = time.monotonic() + DOWNLOAD_SECONDS
                on_found(found)
            elif "progress" in answer:
                on_progress(answer["progress"])
            elif "failed" in answer:
                raise YtdlpFailed(answer["failed"], answer.get("message", ""), answer.get("version", "unknown"))
            elif "done" in answer:
                return answer["done"] or found


async def run_ytdlp_for_request(do: str, *, check: Callable[[], None], **task) -> dict:
    """run_ytdlp() in a thread. When the request is given up it has ended before its turn goes to somebody else."""
    given_up = threading.Event()

    def check_both() -> None:
        if given_up.is_set():
            raise YtdlpFailed("stopped", "given up")
        check()

    running = asyncio.ensure_future(asyncio.to_thread(run_ytdlp, do, check=check_both, **task))
    try:
        return await asyncio.shield(running)
    except asyncio.CancelledError:
        given_up.set()
        await asyncio.wait({running})
        running.exception()
        raise


@contextmanager
def _child(task: dict) -> Iterator[queue.SimpleQueue]:
    """The answers of a new process that was given this task; None is the last. It ends with the block."""
    try:
        process = subprocess.Popen(
            [sys.executable, CHILD_ARGUMENT] if is_frozen() else [sys.executable, "-m", "app.ytdlp"],
            cwd=None if is_frozen() else Path(__file__).resolve().parents[2],
            # The settings are the server's own business, its keys above all.
            env={name: value for name, value in os.environ.items() if not name.upper().startswith("NEKO_")},
            **subprocess_options(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL),
            **ProcessTree.own_group(),
        )
    except OSError as exc:
        raise YtdlpFailed("stopped", "yt-dlp could not be started.") from exc
    tree = ProcessTree(process)
    answers: queue.SimpleQueue = queue.SimpleQueue()
    listening = threading.Thread(target=_listen, args=(process, tree, task, answers), daemon=True)
    listening.start()
    try:
        yield answers
    finally:
        tree.kill()
        listening.join(timeout=10)
        process.stdout.close()
        try:
            process.stdin.close()
        except OSError:  # what it did not read any more
            pass


def _listen(process: subprocess.Popen, tree: ProcessTree, task: dict, answers: queue.SimpleQueue) -> None:
    try:
        while (line := process.stdout.readline(_LONGEST_ANSWER)).endswith(b"\n"):
            answer = json.loads(line)
            if "pid" in answer:  # it waits, and has started nothing yet
                tree.hold(answer["pid"], settings.ytdlp_memory_mb)
                process.stdin.write(json.dumps(task).encode() + b"\n")
                process.stdin.flush()
            else:
                answers.put(answer)
    except (OSError, ValueError):  # it ended while it was given its task, or was stopped
        pass
    finally:
        if not tree.stopped and process.poll():
            logger.warning("yt-dlp ended with code %s", process.returncode)
        answers.put(None)


# What a browser lent to one job, by its id. In memory alone: it is somebody's whole login to a site.
_lent: dict[str, str] = {}
_LENT_SECONDS = 60 * 60


def lend_cookies(job_id: str, cookies: str) -> None:
    """Have this job download with these, for an hour at most. Until forget_cookies()."""
    _lent[job_id] = cookies
    # A later loan starts its own hour.
    asyncio.get_running_loop().call_later(_LENT_SECONDS, lambda: _lent.get(job_id) is cookies and forget_cookies(job_id))


def forget_cookies(job_id: str) -> None:
    _lent.pop(job_id, None)


async def cookies_for_job(job_id: str, owner_id: int) -> str | None:
    """What was lent to it, or else what is saved."""
    return _lent.get(job_id) or await saved_cookies(owner_id)


async def saved_cookies(owner_id: int) -> str | None:
    """The cookies saved in Settings, when there are any and this account's downloads may use them.

    They are somebody's login: with them an account sees what that login does.
    """
    path = settings.ytdlp_cookies_file
    if not path.exists():
        return None
    if not SettingsManager(settings.config_file).ytdlp_cookies_for_everyone():
        async with async_session() as db:
            user = await db.get(User, owner_id)
        if user is None or not user.is_admin:
            return None
    return path.read_text(encoding="utf-8", errors="replace")
