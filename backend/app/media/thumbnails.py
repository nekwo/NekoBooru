"""Still and animated previews of a post."""
import logging
import subprocess
from collections.abc import Callable
from pathlib import Path

from PIL import Image

from ..core import settings
from .orientation import upright
from .tool_run import run_media_tool
from .tools import MAIN_PICTURE, check_ffmpeg_available, media_input

logger = logging.getLogger(__name__)

# What is converted at once of a picture.
_STRIP_PIXELS = 4_000_000


def create_image_thumbnail(source: Path, dest: Path) -> bool:
    """Create thumbnail for an image."""
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(source) as img:
            # Convert to RGB if necessary (for PNG with transparency, etc.)
            if img.mode in ("RGBA", "LA", "P"):
                img = _much_smaller(img, lambda part: part.convert("RGB"))
            # Calculate thumbnail size preserving aspect ratio
            img.thumbnail((settings.thumb_size, settings.thumb_size), Image.Resampling.LANCZOS)
            _save(upright(img), dest)
        return True
    except Exception:
        return False


def create_gif_thumbnail(source: Path, dest: Path) -> bool:
    """Create thumbnail from first frame of GIF."""
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(source) as img:
            img.seek(0)
            bg = _much_smaller(img, _on_white)
            bg.thumbnail((settings.thumb_size, settings.thumb_size), Image.Resampling.LANCZOS)
            _save(bg, dest)
        return True
    except Exception:
        return False


def _save(thumb: Image.Image, dest: Path) -> None:
    thumb.info.clear()  # or the comment of the picture is written into it
    thumb.save(dest, "JPEG", quality=settings.thumb_quality)


def _on_white(frame: Image.Image) -> Image.Image:
    """Handles palette and transparency."""
    bg = Image.new("RGB", frame.size, (255, 255, 255))
    if frame.mode in ("RGBA", "LA"):
        bg.paste(frame, mask=frame.split()[-1])
    elif frame.mode == "P":
        rgba = frame.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[-1])
    else:
        bg.paste(frame.convert("RGB"))
    return bg


def _much_smaller(img: Image.Image, converted: Callable[[Image.Image], Image.Image]) -> Image.Image:
    """The picture converted, and if it is far larger than a thumbnail made smaller strip by strip.

    Converted as a whole, a huge one would take its memory two or three times.
    """
    factor = max(img.size) // (2 * settings.thumb_size)
    if factor < 2 or img.width * img.height <= _STRIP_PIXELS:
        return converted(img)
    small = Image.new("RGB", tuple(-(-side // factor) for side in img.size))
    rows = max(1, _STRIP_PIXELS // img.width // factor) * factor
    for top in range(0, img.height, rows):
        strip = img.crop((0, top, img.width, min(top + rows, img.height)))
        small.paste(converted(strip).reduce(factor), (0, top // factor))
    return small


def create_video_thumbnail(source: Path, dest: Path) -> bool:
    """Create thumbnail from video using ffmpeg."""
    # Check if ffmpeg is available first
    if not check_ffmpeg_available():
        logger.error(
            "ffmpeg is not installed or not in PATH. "
            "Please install ffmpeg to generate video thumbnails. "
            "Download from: https://ffmpeg.org/download.html"
        )
        return False
    
    def _run_ffmpeg(seek: str | None, picture: list[str] = MAIN_PICTURE) -> bool:
        # -ss must come BEFORE -i (input seeking) so the demuxer seeks the
        # container rather than making the decoder walk every frame.  Output
        # seeking (-ss after -i) leaves some H.264 files with "No filtered
        # frames" because the keyframe structure isn't aligned with the seek
        # point.  When seek is None we omit -ss entirely to guarantee frame 0.
        cmd = ["ffmpeg", "-y"]
        if seek is not None:
            cmd += ["-ss", seek]
        cmd += [
            "-threads", "2",  # each one more keeps a frame in memory
            *media_input(source),
            *picture,
            "-vframes", "1",
            "-vf", (
                f"scale={settings.thumb_size}:{settings.thumb_size}"
                f":force_original_aspect_ratio=decrease"
                f",format=yuvj420p"
            ),
            "-strict", "unofficial",
            "-f", "image2",
            str(dest),
        ]
        result = run_media_tool(cmd, timeout=30)
        return result.returncode == 0 and dest.exists()

    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Try input-seek to 1 s first; for short clips (<1 s) fall back to
        # no seek at all so we always land on a real decoded frame.
        # Music may have nothing but its cover to show.
        if not _run_ffmpeg("1") and not _run_ffmpeg(None) and not _run_ffmpeg(None, ["-map", "0:v:0"]):
            logger.error(f"ffmpeg could not extract a frame from {source}")
            return False
        logger.info(f"Successfully created video thumbnail: {dest}")
        return True
    except subprocess.TimeoutExpired:
        logger.error(f"ffmpeg timed out while creating thumbnail for {source}")
        return False
    except FileNotFoundError:
        logger.error("ffmpeg not found. Please install ffmpeg and ensure it's in your PATH.")
        return False
    except Exception as e:
        logger.error(f"Unexpected error creating video thumbnail: {e}")
        return False


def convert_video_to_gif(source: Path, dest: Path, fps: int = 15, max_width: int = 480) -> bool:
    """Transcode a video (mp4/webm) into an animated GIF using ffmpeg.

    Uses a single-pass palettegen/paletteuse filter graph for good colour
    quality. Output is capped at ``max_width`` px wide and ``fps`` frames per
    second to keep the resulting GIF a sane size.
    """
    if not check_ffmpeg_available():
        logger.error(
            "ffmpeg is not installed or not in PATH. "
            "Please install ffmpeg to convert videos to GIF. "
            "Download from: https://ffmpeg.org/download.html"
        )
        return False

    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        vf = (
            f"fps={fps},scale={max_width}:-1:flags=lanczos,"
            f"split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
        )
        cmd = ["ffmpeg", "-y", *media_input(source), *MAIN_PICTURE, "-vf", vf, "-loop", "0", str(dest)]
        result = run_media_tool(cmd, timeout=120)
        if result.returncode != 0 or not dest.exists():
            logger.error(f"ffmpeg could not convert {source} to GIF")
            dest.unlink(missing_ok=True)
            return False
        logger.info(f"Successfully converted video to GIF: {dest}")
        return True
    except subprocess.TimeoutExpired:
        logger.error(f"ffmpeg timed out while converting {source} to GIF")
        dest.unlink(missing_ok=True)
        return False
    except FileNotFoundError:
        logger.error("ffmpeg not found. Please install ffmpeg and ensure it's in your PATH.")
        return False
    except Exception as e:
        logger.error(f"Unexpected error converting video to GIF: {e}")
        dest.unlink(missing_ok=True)
        return False


def create_thumbnail(source: Path, dest: Path, extension: str) -> bool:
    """Create appropriate thumbnail based on file type."""
    ext = extension.lower()
    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        return create_image_thumbnail(source, dest)
    elif ext == ".gif":
        return create_gif_thumbnail(source, dest)
    elif ext in (".webm", ".mp4"):
        return create_video_thumbnail(source, dest)
    return False
