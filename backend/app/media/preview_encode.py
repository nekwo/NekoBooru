"""FFmpeg commands for the clip editor's 480p preview, decoded on the GPU when it helps.

Many FFmpeg builds decode AV1 in software at about real time for 4K, so the preview
of a long original-quality clip took as long as watching it.
"""
from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from .probe import get_video_info
from .tools import media_input, subprocess_options

logger = logging.getLogger(__name__)

# Up to this size a software decode is already quick; skip the probe.
HARDWARE_MIN_PIXELS = 1280 * 720
# The first CUDA use on a machine compiles its scaling kernels, which takes seconds.
PROBE_TIMEOUT_SECONDS = 30

# A decoder is (FFmpeg input options, the video filter that goes with them).
_FIT = "854:480:force_original_aspect_ratio=decrease:force_divisible_by=2"
SOFTWARE_DECODE: tuple[list[str], str] = ([], f"scale={_FIT},fps=30,setsar=1")
_CUDA_DECODE: tuple[list[str], str] = (
    ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"],
    f"fps=30,scale_cuda={_FIT}:format=yuv420p,hwdownload,format=yuv420p,setsar=1",
)


def _hardware_decodes() -> list[tuple[list[str], str]]:
    platform_api = {"win32": "d3d11va", "darwin": "videotoolbox"}.get(sys.platform, "vaapi")
    return [_CUDA_DECODE, (["-hwaccel", platform_api], SOFTWARE_DECODE[1])]


def _decode_works(source: Path, decode: tuple[list[str], str]) -> bool:
    # Run the real filter chain on one frame: the driver, the codec, the FFmpeg build
    # and a rotated source can each rule a decoder out.
    args, video_filter = decode
    cmd = ["ffmpeg", "-v", "error", *args, *media_input(source), "-map", "0:v:0", "-vf", video_filter, "-frames:v", "1", "-f", "null", "-"]
    try:
        return subprocess.run(cmd, **subprocess_options(capture_output=True, timeout=PROBE_TIMEOUT_SECONDS)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def preview_decodes(source: Path) -> list[tuple[list[str], str]]:
    """Decoders to try in order; the last one is always software."""
    info = get_video_info(source)
    if (info.get("width") or 0) * (info.get("height") or 0) > HARDWARE_MIN_PIXELS:
        for decode in _hardware_decodes():
            if _decode_works(source, decode):
                logger.info("Decoding the clip preview with %s", decode[0][1])
                return [decode, SOFTWARE_DECODE]
    return [SOFTWARE_DECODE]


def preview_command(source: Path, dest: Path, decode: tuple[list[str], str]) -> list[str]:
    args, video_filter = decode
    return [
        "ffmpeg", "-y", "-hide_banner", "-nostats", *args, *media_input(source),
        "-map", "0:v:0", "-map", "0:a:0?", "-vf", video_filter,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-movflags", "+faststart", "-progress", "pipe:1", str(dest),
    ]
