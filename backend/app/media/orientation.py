"""Which way up a photo is shown: a camera stores it as the sensor lay, with an EXIF note to turn it."""
from __future__ import annotations

from pathlib import Path

from PIL import ExifTags, Image, ImageOps


def exif_orientation(img: Image.Image) -> int:
    """1 is upright; from 5 on, the photo is shown with its width and height swapped."""
    try:
        note = img.getexif().get(ExifTags.Base.Orientation)
    except Exception:  # noqa: BLE001 - damaged EXIF: the photo is shown as it is stored
        return 1
    return note if note in range(1, 9) else 1


def photo_is_turned(path: Path) -> bool:
    """Whether a photo is stored another way up than it is shown."""
    try:
        with Image.open(path) as img:
            return exif_orientation(img) != 1
    except OSError:
        return False


def upright(img: Image.Image) -> Image.Image:
    """The photo as it is shown."""
    try:
        return ImageOps.exif_transpose(img)
    except Exception:  # noqa: BLE001 - as above
        return img
