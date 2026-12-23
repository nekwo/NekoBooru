"""Finding, running and stopping FFmpeg."""
import logging
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

logger = logging.getLogger(__name__)

# The system's own video decoder, as FFmpeg's -hwaccel names it.
PLATFORM_HWACCEL = {"win32": "d3d11va", "darwin": "videotoolbox"}.get(sys.platform, "vaapi")


def subprocess_options(**kwargs) -> dict:
    """Run media tools without flashing a console window on Windows."""
    options = dict(kwargs)
    if sys.platform == "win32":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return options


def prefer_unshimmed_media_tools() -> Path | None:
    """Put the real ffmpeg ahead of a Chocolatey shim on this process's PATH.

    The shim (chocolatey/bin/ffmpeg.exe) is a launcher: started without a
    console (CREATE_NO_WINDOW, or by yt-dlp), it gives the real console
    ffmpeg a new, visible console window for every call. Calling the real
    binary keeps media tools hidden.
    """
    if sys.platform != "win32":
        return None
    found = shutil.which("ffmpeg")
    if not found:
        return None
    shim_dir = Path(found).resolve().parent
    choco_root = shim_dir.parent
    install = os.environ.get("ChocolateyInstall")
    is_choco = choco_root.name.lower() == "chocolatey" or (install and Path(install).resolve() == choco_root)
    if shim_dir.name.lower() != "bin" or not is_choco:
        return None
    for candidate in sorted((choco_root / "lib").glob("ffmpeg*/tools/**/ffmpeg.exe")):
        real_dir = candidate.parent
        if real_dir != shim_dir and (real_dir / "ffprobe.exe").is_file():
            os.environ["PATH"] = str(real_dir) + os.pathsep + os.environ.get("PATH", "")
            logger.info("Using ffmpeg from %s instead of the Chocolatey shim", real_dir)
            return real_dir
    return None


def _child_processes() -> list[tuple[int, str]]:
    """(pid, program name) of the processes this one started."""
    if sys.platform != "win32":
        try:
            listing = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.TimeoutExpired):
            return []
        rows = [line.split(None, 2) for line in listing.splitlines()]
        return [(int(row[0]), Path(row[2].strip()).name) for row in rows if len(row) == 3 and int(row[1]) == os.getpid()]

    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for function in (kernel32.Process32FirstW, kernel32.Process32NextW):
        function.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    entry = ProcessEntry(dwSize=ctypes.sizeof(ProcessEntry))
    children = []
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        if entry.th32ParentProcessID == os.getpid():
            children.append((entry.th32ProcessID, entry.szExeFile))
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    return children


def stop_media_tools() -> None:
    """Kill every FFmpeg this process started, for when the server stops.

    They are found through the system because only the threads that wait for
    them hold a handle. Left alone they outlive the server and, on Windows, keep
    their files locked. What yt-dlp starts ends with its own process.
    """
    # A killed one may still be listed for a moment, or a thread may be starting its next.
    for _ in range(10):
        tools = [pid for pid, name in _child_processes() if name.lower().removesuffix(".exe") in {"ffmpeg", "ffprobe"}]
        if not tools:
            return
        for pid in tools:
            try:
                os.kill(pid, signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL)
            except OSError:
                pass  # already gone
        time.sleep(0.1)


_FFMPEG_FOUND = False


# Formats that hold everything in the one file. FFmpeg goes by content, not by
# name, so an upload called .mp4 could be a playlist (DASH, HLS, concat) that
# names other files on this machine, such as another account's video.
_SINGLE_FILE_FORMATS = (
    "mov,mp4,matroska,webm,gif,avi,flv,mpegts,mpeg,ogg,asf,wav,mp3,aac,"
    "image2,png_pipe,jpeg_pipe,webp_pipe,gif_pipe,apng"
)


# For an FFmpeg or ffprobe input: refuses a playlist, which could name other files on this machine,
# and any address.
SINGLE_FILE_ONLY = ["-protocol_whitelist", "file", "-format_whitelist", _SINGLE_FILE_FORMATS]
# The same for a list of frames we wrote ourselves, and the frames it names.
OWN_FRAME_LIST_ONLY = [*SINGLE_FILE_ONLY[:-1], f"concat,{_SINGLE_FILE_FORMATS}"]


# The picture get_video_info() describes: the first that is not a cover. Left to itself FFmpeg takes
# another, the one marked as default or the largest, whose size nobody has checked.
MAIN_PICTURE = ["-map", "0:V:0"]


def media_input(source: Path) -> list[str]:
    """The FFmpeg or ffprobe arguments that open a user's file."""
    return [*SINGLE_FILE_ONLY, "-i", str(source)]


def check_ffmpeg_available() -> bool:
    """Check if ffmpeg is available in the system PATH.

    A found ffmpeg is remembered: status pages poll this, and spawning
    ``ffmpeg -version`` each time adds up. A miss is re-checked, so installing
    ffmpeg is noticed without a restart.
    """
    global _FFMPEG_FOUND
    if _FFMPEG_FOUND:
        return True
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            **subprocess_options(capture_output=True, timeout=5),
        )
        _FFMPEG_FOUND = result.returncode == 0
        return _FFMPEG_FOUND
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
