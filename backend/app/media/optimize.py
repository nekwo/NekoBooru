"""Smaller copies of images, GIFs and videos."""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from .probe import get_video_info
from .tools import check_ffmpeg_available, media_input, subprocess_options
from .video_encode import VideoEncode, run_encode


def optimize_media_to_temp(
    source: Path,
    extension: str,
    image_max_dimension: int | None = None,
    image_quality: int = 85,
    video_max_dimension: int | None = None,
    video_bitrate_kbps: int | None = None,
    social_compatible: bool = False,
    progress=None,
) -> dict:
    """Write an optimized copy of a post media file and return its temp path.

    The caller owns the returned temp file and decides whether to replace the
    stored original after hashing, duplicate checks, and thumbnail generation.
    """
    ext = extension.lower()
    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        return _optimize_image_to_temp(source, ext, image_max_dimension, image_quality)
    if ext == ".gif":
        return _optimize_gif_to_temp(source, ext, image_max_dimension, progress=progress)
    if ext in (".mp4", ".webm"):
        return _optimize_video_to_temp(
            source,
            ext,
            video_max_dimension,
            video_bitrate_kbps,
            social_compatible=social_compatible,
            progress=progress,
        )
    return {"changed": False, "reason": f"{ext or 'file'} is not supported"}


def _temp_output_for(source: Path, extension: str) -> Path:
    handle = tempfile.NamedTemporaryFile(
        prefix=f"{source.stem}.optimized.",
        suffix=extension,
        dir=source.parent,
        delete=False,
    )
    handle.close()
    return Path(handle.name)


def _clamped_dimension(value: int | None) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 64 else None


def _optimize_image_to_temp(source: Path, extension: str, max_dimension: int | None, quality: int) -> dict:
    max_dimension = _clamped_dimension(max_dimension)
    quality = max(1, min(100, int(quality or 85)))
    dest = _temp_output_for(source, extension)
    try:
        with Image.open(source) as img:
            original_size = img.size
            working = img.copy()
            if max_dimension and max(original_size) > max_dimension:
                working.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
            changed_dimensions = working.size != original_size
            if not changed_dimensions and quality >= 100 and extension not in (".png",):
                dest.unlink(missing_ok=True)
                return {"changed": False, "reason": "already within requested limits"}
            save_kwargs = {}
            if extension in (".jpg", ".jpeg"):
                if working.mode in ("RGBA", "P"):
                    working = working.convert("RGB")
                save_kwargs = {"quality": quality, "optimize": True, "progressive": True}
                fmt = "JPEG"
            elif extension == ".webp":
                save_kwargs = {"quality": quality, "method": 6}
                fmt = "WEBP"
            else:
                save_kwargs = {"optimize": True}
                fmt = "PNG"
            working.save(dest, fmt, **save_kwargs)
        if not dest.exists() or dest.stat().st_size <= 0:
            dest.unlink(missing_ok=True)
            return {"changed": False, "reason": "optimizer did not create output"}
        if not max_dimension and dest.stat().st_size >= source.stat().st_size:
            dest.unlink(missing_ok=True)
            return {"changed": False, "reason": "optimized copy was not smaller"}
        return {"changed": True, "path": dest}
    except Exception as exc:
        dest.unlink(missing_ok=True)
        return {"changed": False, "reason": str(exc)}


def _optimize_gif_to_temp(source: Path, extension: str, max_dimension: int | None, progress=None) -> dict:
    max_dimension = _clamped_dimension(max_dimension)
    if not max_dimension:
        return {"changed": False, "reason": "GIF optimization needs a max dimension"}
    if not check_ffmpeg_available():
        return {"changed": False, "reason": "ffmpeg is not available"}
    dest = _temp_output_for(source, extension)
    vf = (
        f"scale=w='if(gt(iw,ih),min({max_dimension},iw),-2)':"
        f"h='if(gt(iw,ih),-2,min({max_dimension},ih))':flags=lanczos"
    )
    cmd = ["ffmpeg", "-y", *media_input(source), "-vf", vf, "-loop", "0", str(dest)]
    try:
        if progress:
            progress(8, "Optimizing GIF")
        result = subprocess.run(cmd, **subprocess_options(capture_output=True, timeout=180))
        if progress:
            progress(96, "Finalizing GIF")
        if result.returncode != 0 or not dest.exists() or dest.stat().st_size <= 0:
            dest.unlink(missing_ok=True)
            return {"changed": False, "reason": "ffmpeg could not optimize GIF"}
        return {"changed": True, "path": dest}
    except Exception as exc:
        dest.unlink(missing_ok=True)
        return {"changed": False, "reason": str(exc)}


def _optimizer_codec(source_codec: str, extension: str, bitrate_kbps: int) -> tuple[list[str], list[str]]:
    """CPU video options that keep the source's codec family, and the matching audio/container options."""
    budget = ["-b:v", f"{bitrate_kbps}k", "-maxrate", f"{bitrate_kbps * 2}k", "-bufsize", f"{bitrate_kbps * 4}k"]
    opus = ["-c:a", "libopus", "-b:a", "96k"]
    aac = ["-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]
    if source_codec == "av1":
        codec = ["-c:v", "libaom-av1", "-usage", "good", "-cpu-used", "5", "-row-mt", "1", "-crf", "24"]
        return codec + (budget if bitrate_kbps > 0 else ["-b:v", "0"]), opus if extension == ".webm" else aac
    if extension == ".mp4" and source_codec in {"hevc", "h265"}:
        codec = ["-c:v", "libx265", "-preset", "slow", "-tag:v", "hvc1"]
        return codec + (budget if bitrate_kbps > 0 else ["-crf", "20"]), aac
    if extension == ".webm":
        codec = ["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", "2", "-row-mt", "1", "-crf", "24"]
        return codec + (budget if bitrate_kbps > 0 else ["-b:v", "0"]), opus
    # The selected value is an average budget. Complex motion may briefly use up to 2x
    # that budget, avoiding a CBR-like quality collapse while still producing
    # predictable storage savings.
    codec = ["-c:v", "libx264", "-preset", "slow", "-x264-params", "aq-mode=3:aq-strength=1.0"]
    return codec + (budget if bitrate_kbps > 0 else ["-crf", "19"]), aac


def _optimize_video_to_temp(
    source: Path,
    extension: str,
    max_dimension: int | None,
    bitrate_kbps: int | None,
    social_compatible: bool = False,
    progress=None,
) -> dict:
    max_dimension = _clamped_dimension(max_dimension)
    bitrate_kbps = int(bitrate_kbps or 0)
    if not social_compatible and not max_dimension and bitrate_kbps <= 0:
        return {"changed": False, "reason": "no video resize or bitrate limit requested"}
    if not check_ffmpeg_available():
        return {"changed": False, "reason": "ffmpeg is not available"}

    source_info = get_video_info(source)
    duration = source_info.get("duration") or 0
    source_codec = str(source_info.get("codec") or "").lower()
    source_width = int(source_info.get("width") or 0)
    source_height = int(source_info.get("height") or 0)
    if abs(int(source_info.get("rotation") or 0)) % 180 == 90:
        # The stored picture lies on its side; FFmpeg turns it upright before the filters.
        source_width, source_height = source_height, source_width
    source_max_dimension = max(
        source_width,
        source_height,
    )
    source_video_bitrate = int(source_info.get("videoBitrateKbps") or 0)
    output_extension = ".mp4" if social_compatible else extension
    dest = _temp_output_for(source, output_extension)

    if social_compatible:
        frame_rate = float(source_info.get("frameRate") or 0)
        audio_codec = str(source_info.get("audioCodec") or "").lower()
        audio_channels = int(source_info.get("audioChannels") or 0)
        pixel_format = str(source_info.get("pixelFormat") or "").lower()
        field_order = str(source_info.get("fieldOrder") or "").lower()
        if source_width >= source_height:
            max_width, max_height = 1920, 1200
        else:
            max_width, max_height = 1200, 1900
        within_dimensions = (
            source_width > 0
            and source_height > 0
            and source_width <= max_width
            and source_height <= max_height
        )
        already_compatible = (
            extension == ".mp4"
            and source_codec == "h264"
            and pixel_format == "yuv420p"
            and within_dimensions
            and (not frame_rate or frame_rate <= 40.01)
            and field_order in {"", "unknown", "progressive"}
            and (not audio_codec or (audio_codec == "aac" and (not audio_channels or audio_channels <= 2)))
        )
        if already_compatible:
            dest.unlink(missing_ok=True)
            return {
                "changed": False,
                "reason": "video is already an X-compatible H.264/AAC MP4",
                "extension": ".mp4",
                "compatibility": "social",
            }

        target_width = source_width
        target_height = source_height
        if source_width > 0 and source_height > 0:
            scale_ratio = min(1.0, max_width / source_width, max_height / source_height)
            target_width = max(2, int(source_width * scale_ratio) // 2 * 2)
            target_height = max(2, int(source_height * scale_ratio) // 2 * 2)
        filters = []
        if target_width != source_width or target_height != source_height:
            filters.append(f"scale={target_width}:{target_height}:flags=lanczos")
        if frame_rate > 40.01:
            filters.append("fps=40")

        output_frame_rate = min(frame_rate, 40.0) if frame_rate > 0 else 30.0
        gop_size = max(24, round(output_frame_rate * 3))
        # Modern codecs are substantially more storage-efficient than H.264.
        # CRF 18 can make a compatibility copy several times larger without a
        # meaningful visual benefit, so use a codec-aware quality target.
        social_crf = 23 if source_codec == "av1" else 22 if source_codec in {"vp9", "hevc", "h265"} else 20
        job = VideoEncode(
            source, dest,
            cpu_codec=[
                "-c:v", "libx264",
                "-preset", "slow",
                "-crf", str(social_crf),
                "-maxrate", "25M",
                "-bufsize", "50M",
                "-keyint_min", str(max(12, gop_size // 2)),
                "-x264-params", "open-gop=0:scenecut=40:aq-mode=3:aq-strength=1.0",
            ],
            # NVENC needs a slightly higher number for a similar size.
            nvenc_rate=["-cq", str(social_crf + 3), "-b:v", "0", "-maxrate", "25M", "-bufsize", "50M"],
            filters=filters,
            downscale=source_width / target_width if target_width else 1.0,
            maps=["-map", "0:v:0", "-map", "0:a:0?"],
            shared=[
                "-profile:v", "high",
                "-level:v", "4.2",
                "-pix_fmt", "yuv420p",
                "-g", str(gop_size),
                "-flags", "+cgop",
                "-fps_mode", "cfr",
            ],
            output=["-c:a", "aac", "-profile:a", "aac_low", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart"],
        )

    will_resize = bool(max_dimension and source_max_dimension > max_dimension)
    if (
        not social_compatible
        and not will_resize
        and bitrate_kbps > 0
        and source_video_bitrate > 0
        and bitrate_kbps >= round(source_video_bitrate * 0.94)
    ):
        dest.unlink(missing_ok=True)
        return {
            "changed": False,
            "reason": (
                f"source {source_codec.upper() or 'video'} is already efficiently encoded; "
                "keeping the original avoids generational quality loss"
            ),
        }

    if not social_compatible:
        codec, audio = _optimizer_codec(source_codec, extension, bitrate_kbps)
        job = VideoEncode(source, dest, cpu_codec=codec, bitrate_kbps=bitrate_kbps, output=audio)
        if max_dimension:
            job.filters = [
                f"scale=w='if(gt(iw,ih),min({max_dimension},iw),-2)':"
                f"h='if(gt(iw,ih),-2,min({max_dimension},ih))':flags=lanczos"
            ]
            job.downscale = max(1.0, source_max_dimension / max_dimension)
    job.ten_bit = "10" in str(source_info.get("pixelFormat") or "")
    job.rotated = bool(source_info.get("rotation"))

    try:
        result = run_encode(job, lambda cmd: _run_ffmpeg_with_progress(cmd, duration=float(duration or 0), timeout=900, progress=progress))
        if result != 0 or not dest.exists() or dest.stat().st_size <= 0:
            dest.unlink(missing_ok=True)
            return {"changed": False, "reason": "ffmpeg could not optimize video"}
        if not social_compatible and dest.stat().st_size >= source.stat().st_size:
            dest.unlink(missing_ok=True)
            return {
                "changed": False,
                "reason": "quality-preserving encode would not reduce the file size",
            }
        return {
            "changed": True,
            "path": dest,
            "extension": output_extension,
            **(
                {
                    "compatibility": "social",
                    "sourceCodec": source_codec or None,
                    "sourceBitrateKbps": source_video_bitrate or None,
                    "qualityCrf": social_crf,
                }
                if social_compatible else {}
            ),
        }
    except Exception as exc:
        dest.unlink(missing_ok=True)
        return {"changed": False, "reason": str(exc)}


def _run_ffmpeg_with_progress(cmd: list[str], duration: float, timeout: int, progress=None) -> int:
    proc = subprocess.Popen(
        cmd,
        **subprocess_options(
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        ),
    )
    try:
        last_percent = 0
        assert proc.stdout is not None
        for line in proc.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_ms" and duration > 0:
                try:
                    seconds = int(value) / 1_000_000
                    percent = max(0, min(99, int((seconds / duration) * 100)))
                except ValueError:
                    continue
                if progress and percent > last_percent:
                    last_percent = percent
                    progress(percent, f"Transcoding video {percent}%")
            elif key == "progress" and value == "end" and progress:
                progress(99, "Finalizing video")
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise
