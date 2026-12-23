"""Which way up a photo is shown: a camera stores it as the sensor lay, with an EXIF note to turn it."""
from __future__ import annotations

import struct
from pathlib import Path

from PIL import ExifTags, Image, ImageOps

_MOST_CHUNKS = 200_000  # in a PNG: more than one of gigabytes has
_MOST_EXIF_BYTES = 1024 * 1024


def exif_orientation(img: Image.Image) -> int:
    """1 is upright; from 5 on, the photo is shown with its width and height swapped."""
    try:
        if img.format == "PNG" and "exif" not in img.info:
            _find_png_exif(img)
        # Not PngImageFile's own, which decodes the whole picture to see whether an EXIF note follows it.
        note = Image.Image.getexif(img).get(ExifTags.Base.Orientation)
    except Exception:  # noqa: BLE001 - damaged EXIF: the photo is shown as it is stored
        return 1
    return note if note in range(1, 9) else 1


def _find_png_exif(img: Image.Image) -> None:
    """Have ``img.info`` hold the EXIF block that stands behind the pixels, where some programs put it."""
    file = img.fp
    if file is None:  # decoded already, and then it was found
        return
    here = file.tell()
    try:
        file.seek(8)
        for _ in range(_MOST_CHUNKS):
            header = file.read(8)
            if len(header) < 8:
                return
            length, kind = struct.unpack(">I4s", header)
            if kind == b"eXIf":
                img.info["exif"] = b"Exif\0\0" + file.read(min(length, _MOST_EXIF_BYTES))
                return
            file.seek(length + 4, 1)
    finally:
        file.seek(here)


def photo_is_turned(path: Path) -> bool:
    """Whether a photo is stored another way up than it is shown."""
    try:
        with Image.open(path) as img:
            return exif_orientation(img) != 1
    except OSError:
        return False


def upright(img: Image.Image) -> Image.Image:
    """The photo as it is shown; the same one when it is not turned, for a copy of a large one takes much memory."""
    if exif_orientation(img) == 1:
        return img
    try:
        return ImageOps.exif_transpose(img)
    except Exception:  # noqa: BLE001 - as above
        return img
