"""Holding a program that was started here to so much memory, and stopping it with all it has started.

Kept free of app imports: the process yt-dlp runs in needs it, and must start quickly.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time

logger = logging.getLogger(__name__)

# How Windows is told what a job object is for.
_LIMITS_MEMORY, _LETS_CHILDREN_OUT, _ENDS_WITH_ITS_HANDLE = 0x100, 0x1000, 0x2000


def limit_memory(process: subprocess.Popen, megabytes: int) -> None:
    """Hold a started process to so much memory, 0: to none. Windows and Linux can; macOS has no such limit."""
    try:
        if sys.platform == "win32" and megabytes > 0:
            _close(_put_in_job(int(process._handle), _LIMITS_MEMORY, megabytes))
        elif sys.platform == "linux":
            _limit_data(process.pid, megabytes, for_good=True)
    except OSError as exc:  # it has ended already, or a container forbids it
        logger.debug("No memory limit for process %s: %s", process.pid, exc)


class ProcessTree:
    """A process that starts others, to be stopped together with them.

    It has to be started with ``own_group()``, and to wait for hold() before it starts anything.
    """

    def __init__(self, process: subprocess.Popen):
        self._process = process
        self._job = None
        self._lock = threading.Lock()  # one thread may stop it while another still sets its limits
        self.stopped = False

    @staticmethod
    def own_group() -> dict:
        """Options for its Popen."""
        return {} if sys.platform == "win32" else {"start_new_session": True}

    def hold(self, pid: int, megabytes: int) -> None:
        """Keep the tree together, and the process itself, not what it starts, to so much memory. 0: to none.

        ``pid`` is its own word: in a virtual environment on Windows another program starts it.
        """
        with self._lock:
            if self.stopped:
                return
            try:
                if sys.platform == "win32":
                    self._hold_on_windows(pid, megabytes)
                elif sys.platform == "linux":
                    _limit_data(pid, megabytes, for_good=False)
            except OSError as exc:
                logger.warning("Process %s runs without its limits: %s", pid, exc)

    def _hold_on_windows(self, pid: int, megabytes: int) -> None:
        handle = _open(pid)
        try:
            # Windows ends all that is in this job when the server ends, however that happens.
            self._job = _put_in_job(handle, _ENDS_WITH_ITS_HANDLE)
            if megabytes > 0:
                _close(_put_in_job(handle, _LIMITS_MEMORY | _LETS_CHILDREN_OUT, megabytes))
        finally:
            _close(handle)

    def kill(self) -> None:
        """Stop all of it, and wait until the process has ended."""
        with self._lock:
            self.stopped = True
            if sys.platform == "win32":
                if self._job:
                    _end_job(self._job)
                    self._job = None
                self._process.kill()
            else:
                try:
                    os.killpg(self._process.pid, signal.SIGKILL)
                except OSError:  # nobody left; macOS says that in another way
                    pass
        self._process.wait()


def _limit_data(pid: int, megabytes: int, *, for_good: bool) -> None:
    """Linux. Not ``for_good``: what the process starts may be allowed more."""
    import resource

    _, most = resource.prlimit(pid, resource.RLIMIT_DATA)
    limit = megabytes * 1024 * 1024 if megabytes > 0 else most
    if most != resource.RLIM_INFINITY:
        limit = min(limit, most)
    # Not the address space: a graphics driver reserves far more of that than it uses.
    resource.prlimit(pid, resource.RLIMIT_DATA, (limit, limit if for_good else most))


def _put_in_job(handle: int, flags: int, megabytes: int = 0) -> int:
    """Windows. Returns the job; the limits stay after its handle is closed, for as long as the process does."""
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

    kernel32 = _kernel32()
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = ExtendedLimits(ProcessMemoryLimit=megabytes * 1024 * 1024)
    limits.Basic.LimitFlags = flags
    # 9: JobObjectExtendedLimitInformation.
    if not (
        kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
        and kernel32.AssignProcessToJobObject(job, handle)
    ):
        error = ctypes.WinError(ctypes.get_last_error())
        _close(job)
        raise error
    return job


def _end_job(job: int) -> None:
    """Windows. Returns once all in it have ended, and with that let go of their files."""
    import ctypes

    kernel32 = _kernel32()
    kernel32.TerminateJobObject(job, 1)
    counts = (ctypes.c_uint32 * 12)()  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION; the 11th is ActiveProcesses
    deadline = time.monotonic() + 5
    while (
        kernel32.QueryInformationJobObject(job, 1, ctypes.byref(counts), ctypes.sizeof(counts), None)
        and counts[10] and time.monotonic() < deadline
    ):
        time.sleep(0.01)
    _close(job)


def _open(pid: int) -> int:
    import ctypes

    handle = _kernel32().OpenProcess(0x0101, False, pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _close(handle: int) -> None:
    _kernel32().CloseHandle(handle)


def _kernel32():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel32
