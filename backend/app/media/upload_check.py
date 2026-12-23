"""What a file really is, and whether it keeps to the limits: the one place that decides what may come in."""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from ..core import settings
from .file_types import normalize_upload_extension
from .orientation import exif_orientation
from .probe import get_video_info, upright_size

# Pillow refuses a picture of twice this size by itself, wherever one is opened.
Image.MAX_IMAGE_PIXELS = settings.max_media_pixels

_NAMES = {".jpg": "a JPEG picture", ".png": "a PNG picture", ".gif": "a GIF", ".webp": "a WebP picture",
          ".webm": "a WebM video", ".mp4": "an MP4 video"}
_PICTURE_FORMATS = {".jpg": ("JPEG", "MPO"), ".png": ("PNG",), ".gif": ("GIF",), ".webp": ("WEBP",)}
# HEIC and AVIF pictures come in the same container as MP4.
_PICTURE_BRANDS = (b"avi", b"hei", b"hev", b"mif", b"msf")


class MediaRefused(ValueError):
    """A file that cannot be taken in; the message tells the user why."""


@dataclass(frozen=True)
class MediaFacts:
    extension: str
    width: int | None
    height: int | None
    duration: float | None


def check_media(path: Path) -> MediaFacts:
    """What this file is, going by its content; its name only has to agree.

    A picture named as another kind of picture gets the right extension.
    Raises MediaRefused for everything else that is not what its name says, and
    for what is damaged or past the limits, before anything decodes it.
    """
    named = normalize_upload_extension(path.suffix)
    named = ".jpg" if named == ".jpeg" else named
    with open(path, "rb") as file:
        extension = real_extension(file.read(4096))
    if extension is None or extension not in settings.allowed_extensions:
        raise MediaRefused("This file is not a picture or video that can be stored: JPEG, PNG, GIF, WebP, WebM or MP4.")
    if extension != named and not (extension in _PICTURE_FORMATS and named in _PICTURE_FORMATS):
        raise MediaRefused(f"This file is called {named or 'something else'} but is really {_NAMES[extension]}.")
    if extension in _PICTURE_FORMATS:
        return MediaFacts(extension, *_check_picture(path, extension), None)
    info = check_video(path)
    return MediaFacts(extension, *upright_size(info), info["duration"])


def check_video(path: Path) -> dict:
    """get_video_info() of a video that keeps to the limits. Without ffprobe nothing is known, nor decoded later."""
    info = get_video_info(path)
    if shutil.which("ffprobe") is None:
        return info
    if not info["width"] or not info["height"]:
        raise MediaRefused("This video cannot be read. It may be damaged, or have no picture.")
    # Every track: a program that reads the file later may choose another than FFmpeg is told to here.
    _check_pixels(max(info["width"] * info["height"], info.get("largestPicture", 0)))
    if (info["duration"] or 0) > settings.max_video_seconds:
        raise MediaRefused(f"This video is longer than the limit of {settings.max_video_seconds / 3600:g} hours.")
    if info["streams"] > settings.max_media_streams:
        raise MediaRefused(f"This video has more than {settings.max_media_streams} tracks.")
    return info


def _check_picture(path: Path, extension: str) -> tuple[int, int]:
    """The size it is shown at. Only its header is read until the size is known to be fine."""
    try:
        with Image.open(path, formats=_PICTURE_FORMATS[extension]) as img:
            width, height = img.size
            _check_pixels(width * height)
            return (height, width) if exif_orientation(img) >= 5 else (width, height)
    except MediaRefused:
        raise
    except Image.DecompressionBombError as exc:
        raise MediaRefused(_too_many_pixels()) from exc
    except Exception as exc:  # noqa: BLE001 - Pillow raises many kinds for a broken file
        raise MediaRefused("This picture cannot be read. It may be damaged.") from exc


def _check_pixels(pixels: int) -> None:
    if pixels > settings.max_media_pixels:
        raise MediaRefused(_too_many_pixels())


def _too_many_pixels() -> str:
    return f"This file is larger than the limit of {settings.max_media_pixels / 1_000_000:g} megapixels."


def real_extension(head: bytes) -> str | None:
    """The kind of file that begins with these bytes; None for one no library may hold."""
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head.startswith(b"\x1a\x45\xdf\xa3"):  # Matroska too, which has another document type
        _, _, doctype = head.partition(b"\x42\x82")
        return ".webm" if doctype[1:5] == b"webm" else None
    if head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
        return None if head[4:8] == b"ftyp" and head.startswith(_PICTURE_BRANDS, 8) else ".mp4"
    return None
