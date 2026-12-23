"""Restarting NekoBooru, whichever launcher started it.

The next copy is started first and loads everything while this one keeps
answering. Only when it is ready does this one stop, so the app is away for a
moment instead of a whole start - and stays up if the next copy cannot load.
"""
from __future__ import annotations

import atexit
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from ..core import settings
from ..process_wait import wait_for_exit
from ..runtime_paths import runtime_paths

logger = logging.getLogger(__name__)

# A launcher called with this first is the next copy: it loads, then calls wait_for_previous_copy().
SUCCESSOR_ARG = "--nekobooru-successor"
_LOAD_TIMEOUT_SECONDS = 120
# Changes with every start: the old copy keeps answering for a while, so this is how a client sees the new one.
INSTANCE = uuid.uuid4().hex

_restart_lock = threading.Lock()
_launcher: tuple[Callable[[list[str]], subprocess.Popen], Callable[[], None]] | None = None
_restarting = False
_exit_when_stopped = False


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
            logger.error("The restarted NekoBooru did not load, so this one keeps running")
            if following.poll() is None:
                following.kill()
            with _restart_lock:
                _restarting = False
            return
        time.sleep(0.05)
    stop()


def wait_for_previous_copy(argv: list[str]) -> None:
    """In the next copy, once everything is loaded: let the previous one stop, and wait until it has."""
    if argv[:1] != [SUCCESSOR_ARG]:
        return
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
