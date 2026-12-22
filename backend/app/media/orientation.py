"""Which way up a photo is shown: a camera stores it as the sensor lay, with an EXIF note to turn it."""
from __future__ import annotations

from PIL import ExifTags, Image, ImageOps


def exif_orientation(img: Image.Image) -> int:
    """1 is upright; from 5 on, the photo is shown with its width and height swapped."""
    try:
        note = img.getexif().get(ExifTags.Base.Orientation)
    except Exception:  # noqa: BLE001 - damaged EXIF: the photo is shown as it is stored
        return 1
    return note if note in range(1, 9) else 1


def upright(img: Image.Image) -> Image.Image:
    """The photo as it is shown."""
    try:
        return ImageOps.exif_transpose(img)
    except Exception:  # noqa: BLE001 - as above
        return img
