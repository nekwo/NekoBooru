"""Restarting NekoBooru, whichever launcher started it.

The next copy is started first and loads everything while this one keeps
answering. Only when it is ready does this one stop, so the app is away for a
moment instead of a whole start - and stays up if the next copy cannot load.
"""
from __future__ import annotations

import asyncio
import atexit
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Awaitable
from pathlib import Path
from typing import Any, Callable

from ..core import settings
from ..next_copy import SUCCESSOR_ARG, nobody_to_tell, why_it_failed
from ..process_wait import wait_for_exit
from ..runtime_paths import runtime_paths

logger = logging.getLogger(__name__)

_LOAD_TIMEOUT_SECONDS = 120
# uvicorn looks every 0.1 s whether it should stop, and from then on it takes no new request.
_CLOSED_AFTER_SECONDS = 0.5
_QUIET_SECONDS = 1
# Changes with every start: the old copy keeps answering for a while, so this is how a client sees the new one.
INSTANCE = uuid.uuid4().hex

_restart_lock = threading.Lock()
_launcher: tuple[Callable[[list[str]], subprocess.Popen], Callable[[], None]] | None = None
_restarting = False
_exit_when_stopped = False
_prepare: Callable[[], None] | None = None
_on_stopping: Callable[[], object] | None = None
_open_requests: set[_OpenRequest] = set()


def register_restart_handler(
    start_next: Callable[[list[str]], subprocess.Popen], stop: Callable[[], None]
) -> None:
    """How this launcher starts itself again with extra arguments, and how it stops.

    Some launchers, such as Uvicorn reload mode, intentionally do not register
    a handler because they are controlled by an external supervisor.
    """
    global _launcher, _restarting
    with _restart_lock:
        _launcher, _restarting = (start_next, stop), False


def clear_restart_handler() -> None:
    global _launcher
    with _restart_lock:
        _launcher = None


def restart_status() -> dict[str, Any]:
    with _restart_lock:
        available = _launcher is not None and not settings.managed
    return {
        "available": available,
        "mode": "packaged" if runtime_paths.packaged else "source",
        "message": (
            "NekoBooru can restart itself."
            if available
            else "Whoever runs this server restarts it."
            if settings.managed
            else "Restart is unavailable for this launcher. Restart this NekoBooru process from the terminal."
        ),
    }


def restart_under_way() -> bool:
    with _restart_lock:
        return _restarting


def request_restart(*, at_once: bool = False) -> dict[str, Any]:
    """Restart. ``at_once`` stops this copy without waiting for the next one to load."""
    global _restarting
    unavailable = restart_status()["message"]
    with _restart_lock:
        if _launcher is None:
            raise RuntimeError(unavailable)
        if _restarting:
            return {"status": "restarting", "message": "Restart is already in progress.", "instance": INSTANCE}
        start_next, stop = _launcher
        ready = Path(tempfile.gettempdir()) / f"nekobooru-ready-{uuid.uuid4().hex}"
        following = start_next([SUCCESSOR_ARG, str(os.getpid()), str(ready)])
        _restarting = True
    if at_once:
        stop()
    else:
        threading.Thread(target=_stop_when_ready, args=(following, ready, stop), daemon=True).start()
    return {
        "status": "restarting",
        "message": "NekoBooru is restarting. This page will reconnect shortly.",
        "instance": INSTANCE,
    }


def _stop_when_ready(following: subprocess.Popen, ready: Path, stop: Callable[[], None]) -> None:
    global _restarting
    deadline = time.monotonic() + _LOAD_TIMEOUT_SECONDS
    while not ready.exists():
        if following.poll() is not None or time.monotonic() > deadline:
            why = why_it_failed(ready)
            if following.poll() is None:
                why = why or f"it was not ready after {_LOAD_TIMEOUT_SECONDS} seconds"
                following.kill()
            why = why or f"it ended with code {following.returncode}"
            logger.error("The restarted NekoBooru did not load, so this one keeps running: %s", why)
            with _restart_lock:
                _restarting = False
            return
        time.sleep(0.05)
    stop()


def prepare_next_copy_with(work: Callable[[], None]) -> None:
    """What the next copy does before it lets the previous one stop. When it raises, the previous one goes on."""
    global _prepare
    _prepare = work


def wait_for_previous_copy(argv: list[str]) -> None:
    """In the next copy, once everything is loaded: let the previous one stop, and wait until it has."""
    if argv[:1] != [SUCCESSOR_ARG]:
        return
    if _prepare is not None:
        _prepare()
    nobody_to_tell()
    ready = Path(argv[2])
    ready.touch()
    try:
        # A lingering one still holds the port and the instance lock.
        wait_for_exit(int(argv[1]), timeout=30)
    finally:
        ready.unlink(missing_ok=True)


def exit_when_server_stops() -> None:
    """A launcher's stop calls this before stopping for a restart.

    Left to itself the old process lingers after uvicorn stops: asyncio waits up
    to five minutes for running thread jobs (tagging, ffmpeg, downloads) and the
    interpreter then frees every loaded model. The next copy gives up waiting
    after 30 s, so each restart took that long. exit_if_restarting() ends it instead.
    """
    global _exit_when_stopped
    _exit_when_stopped = True
    if _on_stopping is not None:
        _on_stopping()


class _OpenRequest:
    """One that is not answered to its end yet."""

    def __init__(self, scope: dict) -> None:
        self._reads = scope["method"] in ("GET", "HEAD")
        self._endless = False
        self._last_sent: float | None = None

    async def passed_on(self, message: dict, send: Callable[[dict], Awaitable[None]]) -> None:
        if message["type"] == "http.response.start":
            self._endless = any(
                name.lower() == b"content-type" and value.startswith(b"text/event-stream")
                for name, value in message.get("headers", ())
            )
        self._last_sent = time.monotonic()
        await send(message)  # does not return while the other end takes nothing, as for a paused video
        self._last_sent = time.monotonic()

    def only_held_open(self) -> bool:
        """Whether waiting for it is no use: progress somebody watches, or a file nobody goes on reading."""
        if not self._reads or self._last_sent is None:
            return False
        return self._endless or time.monotonic() - self._last_sent > _QUIET_SECONDS


class WatchOpenRequests:
    """The outermost layer of the app: knows which requests a restart would wait for."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = _OpenRequest(scope)
        _open_requests.add(request)
        try:
            await self.app(scope, receive, lambda message: request.passed_on(message, send))
        finally:
            _open_requests.discard(request)


def stop_early_for_restart(finish: Callable[[], Awaitable[None]]) -> None:
    """Have a restart run ``finish``, the lifespan's end, as soon as every open request is only held open.

    uvicorn waits up to five seconds for all of them, and no answer that only waits ends by itself:
    each restart with such a page open took that long. Uploads and unanswered requests get their time.
    Call it from the event loop.
    """
    global _on_stopping
    loop, ending = asyncio.get_running_loop(), []

    async def finish_early() -> None:
        await asyncio.sleep(_CLOSED_AFTER_SECONDS)
        while not all(request.only_held_open() for request in _open_requests):
            await asyncio.sleep(0.05)
        await finish()

    # Kept, as a task nobody holds may be collected before it is done.
    _on_stopping = lambda: ending.append(asyncio.run_coroutine_threadsafe(finish_early(), loop))  # noqa: E731


def restart_pending() -> bool:
    return _exit_when_stopped


def exit_if_restarting() -> None:
    """End the process now if a restart is pending; the lifespan's last step."""
    if not _exit_when_stopped:
        return
    # The launchers' own cleanup (instance lock, AI worker) is registered here.
    run_exitfuncs = getattr(atexit, "_run_exitfuncs", None)
    if run_exitfuncs is not None:
        run_exitfuncs()
    logging.shutdown()
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()
        except (OSError, ValueError):
            pass
    os._exit(0)
