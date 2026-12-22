"""Running FFmpeg on a file somebody gave us: for so long, with so much memory, and no more."""
from __future__ import annotations

import logging
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from ..core import FairSlots, settings
from .tools import subprocess_options

logger = logging.getLogger(__name__)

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
            limit_memory(process)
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


def limit_memory(process: subprocess.Popen) -> None:
    """Hold a started process to settings.media_tool_memory_mb. Windows and Linux can; macOS has no such limit."""
    limit = settings.media_tool_memory_mb * 1024 * 1024
    if limit <= 0:
        return
    try:
        if sys.platform == "win32":
            _limit_in_job(process, limit)
        elif sys.platform == "linux":
            import resource

            # Not the address space: a graphics driver reserves far more of that than it uses.
            resource.prlimit(process.pid, resource.RLIMIT_DATA, (limit, limit))
    except OSError as exc:  # it has ended already, or a container forbids it
        logger.debug("No memory limit for process %s: %s", process.pid, exc)


def _limit_in_job(process: subprocess.Popen, limit: int) -> None:
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER), ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("Basic", BasicLimits), ("IoInfo", ctypes.c_ulonglong * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = ExtendedLimits(ProcessMemoryLimit=limit)
        limits.Basic.LimitFlags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
        # 9: JobObjectExtendedLimitInformation. The job stays for as long as the process does.
        if not (
            kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and kernel32.AssignProcessToJobObject(job, int(process._handle))
        ):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel32.CloseHandle(job)
