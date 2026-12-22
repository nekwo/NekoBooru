"""FFmpeg commands for the media optimizer: on the GPU when one works, else on the CPU."""
from __future__ import annotations

import logging
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .tools import media_input, subprocess_options

logger = logging.getLogger(__name__)

# The first CUDA use on a machine compiles its scaling kernels, which takes seconds.
PROBE_TIMEOUT_SECONDS = 30

# libx264 etc. -> (NVENC encoder, the -cq that matches our CPU quality target). The
# values were measured with VMAF: slightly lower quality at a similar size.
_NVENC = {
    "libaom-av1": ("av1_nvenc", 28),
    "libx265": ("hevc_nvenc", 23),
    "libx264": ("h264_nvenc", 22),
}
_NVENC_QUALITY = [
    "-preset", "p7", "-tune", "hq", "-rc", "vbr", "-multipass", "fullres",
    "-rc-lookahead", "32", "-spatial-aq", "1", "-temporal-aq", "1",
]


@dataclass
class VideoEncode:
    """One optimizer encode, described so it can be built for either processor."""

    source: Path
    dest: Path
    cpu_codec: list[str]  # starts with "-c:v", <encoder>
    bitrate_kbps: int = 0  # 0: encode to a quality target
    filters: list[str] = field(default_factory=list)
    downscale: float = 1.0  # source size / output size
    ten_bit: bool = False
    rotated: bool = False  # the source carries a rotation tag, as phone videos do
    maps: list[str] = field(default_factory=list)
    # Options for either encoder (profile, GOP, ...), then audio and container options.
    shared: list[str] = field(default_factory=list)
    output: list[str] = field(default_factory=list)
    nvenc_rate: list[str] | None = None  # overrides the rate control derived from bitrate_kbps


@dataclass
class Attempt:
    label: str
    decode: list[str]
    filters: list[str]
    codec: list[str]


def _nvenc_codec(job: VideoEncode) -> list[str] | None:
    encoder, quality = _NVENC.get(job.cpu_codec[1], (None, 0))
    if encoder is None:
        return None
    budget = job.bitrate_kbps
    if job.nvenc_rate is not None:
        rate = job.nvenc_rate
    elif budget <= 0:
        rate = ["-cq", str(quality), "-b:v", "0"]
    elif encoder == "av1_nvenc":
        # Like libaom's constrained quality: easy footage stays below the budget.
        rate = ["-cq", str(quality), "-b:v", "0", "-maxrate", f"{budget}k", "-bufsize", f"{budget * 4}k"]
    else:
        rate = ["-b:v", f"{budget}k", "-maxrate", f"{budget * 2}k", "-bufsize", f"{budget * 4}k"]
    tag = ["-tag:v", "hvc1"] if encoder == "hevc_nvenc" else []
    return ["-c:v", encoder, *_NVENC_QUALITY, *rate, *tag]


def _cuda_decode(job: VideoEncode) -> tuple[list[str], list[str]]:
    if job.rotated:
        # FFmpeg only turns the picture upright when the frames are in system memory.
        return ["-hwaccel", "cuda"], job.filters
    # Halve on the GPU, then let swscale do the final resize: scale_cuda skips pixels on a
    # large reduction and the aliasing costs more quality than the encoder does.
    halve = ["scale_cuda=w=trunc(iw/4)*2:h=trunc(ih/4)*2:interp_algo=bilinear"] if job.downscale >= 2 else []
    download = ["hwdownload", "format=p010le" if job.ten_bit else "format=nv12"]
    return ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"], [*halve, *download, *job.filters]


def _gpu_attempts(job: VideoEncode) -> list[Attempt]:
    cuda, filters = _cuda_decode(job)
    attempts = []
    nvenc = _nvenc_codec(job)
    if nvenc:
        # H.264 has no 10-bit NVENC encoder on most cards.
        pixels = "p010le" if job.ten_bit and nvenc[1] != "h264_nvenc" else "yuv420p"
        attempts.append(Attempt("NVIDIA GPU", cuda, [*filters, f"format={pixels}"], nvenc))
        # A source the GPU cannot decode can still be encoded on it.
        attempts.append(Attempt("NVIDIA GPU (encode only)", [], [*job.filters, f"format={pixels}"], nvenc))
    # No GPU encoder for this format (VP9) or this card: at least decode on the GPU.
    pixels = "yuv420p10le" if job.ten_bit else "yuv420p"
    attempts.append(Attempt("NVIDIA GPU (decode only)", cuda, [*filters, f"format={pixels}"], job.cpu_codec))
    platform_api = {"win32": "d3d11va", "darwin": "videotoolbox"}.get(sys.platform, "vaapi")
    attempts.append(Attempt(f"{platform_api} (decode only)", ["-hwaccel", platform_api], [*job.filters, f"format={pixels}"], job.cpu_codec))
    return attempts


def _works(job: VideoEncode, attempt: Attempt) -> bool:
    # Encode a few real frames: the card, the driver, the FFmpeg build, and the source
    # format can each rule an attempt out.
    cmd = [
        "ffmpeg", "-v", "error", *attempt.decode, *media_input(job.source), "-map", "0:v:0", "-vf", ",".join(attempt.filters),
        *attempt.codec, *job.shared, "-frames:v", "3", "-f", "null", "-",
    ]
    try:
        return subprocess.run(cmd, **subprocess_options(capture_output=True, timeout=PROBE_TIMEOUT_SECONDS)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def encode_attempts(job: VideoEncode) -> list[Attempt]:
    """The encodes to try in order; the last one is always the CPU."""
    cpu = Attempt("CPU", [], job.filters, job.cpu_codec)
    for attempt in _gpu_attempts(job):
        if _works(job, attempt):
            return [attempt, cpu]
    return [cpu]


def encode_command(job: VideoEncode, attempt: Attempt) -> list[str]:
    return [
        "ffmpeg", "-y", "-hide_banner", "-nostats", *attempt.decode, *media_input(job.source), *job.maps,
        *(["-vf", ",".join(attempt.filters)] if attempt.filters else []),
        *attempt.codec, *job.shared, *job.output, "-progress", "pipe:1", str(job.dest),
    ]


def run_encode(job: VideoEncode, run) -> int:
    """Run the attempts through ``run(cmd)`` until one exits cleanly; returns the last exit code."""
    code = 1
    for attempt in encode_attempts(job):
        logger.info("Optimizing %s on %s", job.source.name, attempt.label)
        code = run(encode_command(job, attempt))
        if code == 0 and job.dest.exists() and job.dest.stat().st_size > 0:
            return 0
        logger.warning("Optimizing %s on %s failed (exit %s)", job.source.name, attempt.label, code)
    return code
