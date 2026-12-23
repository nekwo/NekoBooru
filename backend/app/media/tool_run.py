"""Running FFmpeg on a file somebody gave us: for so long, with so much memory, and no more."""
from __future__ import annotations

import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from ..core import FairSlots, settings
from ..process_limits import limit_memory
from .tools import subprocess_options

# The first CUDA use on a machine compiles its scaling kernels, which takes seconds.
PROBE_TIMEOUT_SECONDS = 30

# For whatever converts a video. FFmpeg uses every core there is, so one at a time for each
# account, and a second so that a long one does not keep everybody else waiting.
transcode_slots = FairSlots(2, each=1)


def encode_seconds(duration: float) -> float:
    """How long encoding a video may take: a slow machine needs many times its length for a 4K one."""
    return max(1800, duration * 30)


@contextmanager
def media_tool(cmd: list[str], *, timeout: float, **options) -> Iterator[subprocess.Popen]:
    """FFmpeg or ffprobe while it runs. Leaving waits for its end; an error or the time limit kills it.

    Raises subprocess.TimeoutExpired once ``timeout`` seconds are over.
    """
    out_of_time = threading.Event()
    with subprocess.Popen(cmd, **subprocess_options(**options)) as process:

        def stop() -> None:
            out_of_time.set()
            process.kill()

        timer = threading.Timer(timeout, stop)
        timer.daemon = True
        timer.start()
        try:
            limit_memory(process, settings.media_tool_memory_mb)
            yield process
            process.wait()
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
    if out_of_time.is_set():
        raise subprocess.TimeoutExpired(cmd, timeout)


def run_media_tool(cmd: list[str], *, timeout: float, **options) -> subprocess.CompletedProcess:
    """Run FFmpeg or ffprobe to its end and return what it printed."""
    with media_tool(cmd, timeout=timeout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as process:
        stdout, stderr = process.communicate()
    return subprocess.CompletedProcess(cmd, process.returncode, stdout, stderr)


def runs_cleanly(cmd: list[str]) -> bool:
    """Whether a short trial run of FFmpeg works: a card, a driver or a build can each rule one out."""
    try:
        return run_media_tool(cmd, timeout=PROBE_TIMEOUT_SECONDS).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
