"""Taking out of a file what it says about itself: where and with what it was made, by whom, and any other text.

The picture itself is copied as it is, never compressed again. What it takes to
show it stays: which way is up, the colour profile, animation and transparency.
Only what is known to be needed is kept, so data of a kind nobody thought of goes too.
"""
from __future__ import annotations

import mmap
import re
import struct
import subprocess
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .file_types import VIDEO_EXTENSIONS
from .orientation import exif_orientation
from .probe import get_video_info
from .tool_run import encode_seconds, run_media_tool
from .tools import MAIN_PICTURE, media_input
from .upload_check import MediaRefused

# A stretch of the file to copy, or bytes to put in its place.
_Piece = tuple[int, int] | bytes

_COPY_AT_ONCE = 1024 * 1024


def write_without_metadata(source: Path, target: Path, extension: str) -> None:
    """Write ``source``, a file check_media() called ``extension``, to ``target`` without its metadata.

    The same file always gives the same bytes. Blocks, so call it in a worker
    thread. Raises MediaRefused when it cannot be done: the file must then not
    be passed on as if it had been.
    """
    if extension in VIDEO_EXTENSIONS:
        _write_video(source, target)
        return
    try:
        with Image.open(source) as img:
            orientation = exif_orientation(img)
        with open(source, "rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            pieces = list(_PICTURES[extension](data, orientation))
            with open(target, "wb") as out:
                for piece in pieces:
                    if isinstance(piece, bytes):
                        out.write(piece)
                        continue
                    for at in range(*piece, _COPY_AT_ONCE):
                        out.write(data[at:min(at + _COPY_AT_ONCE, piece[1])])
    except (ValueError, IndexError, struct.error, OSError) as exc:
        raise MediaRefused("What this picture says about itself could not be removed. It may be damaged.") from exc


def _orientation_note(orientation: int) -> bytes:
    """An EXIF block that says nothing but which way is up."""
    return b"MM\0*\0\0\0\x08" + struct.pack(">HHHIHHI", 1, 0x0112, 3, 1, orientation, 0, 0)


# A marker that ends the compressed data before it: not a restart, nor an escaped byte.
_JPEG_MARKER = re.compile(rb"\xff[\xc0-\xcf\xd8-\xef\xfe]")
_JPEG_NEEDED = {*range(0xC0, 0xD0), 0xDA, 0xDB, 0xDC, 0xDD, 0xDE, 0xDF}


def _jpeg(data: mmap.mmap, orientation: int) -> Iterator[_Piece]:
    yield b"\xff\xd8"
    turned = b"Exif\0\0" + _orientation_note(orientation) if orientation != 1 else b""
    at, in_scan = 2, False
    while found := _JPEG_MARKER.search(data, at):
        start, marker = found.start(), data[found.start() + 1]
        if in_scan:
            yield at, start
            in_scan = False
        if marker == 0xD9:  # what follows the picture is another file: a preview, a clip, a trailer
            yield b"\xff\xd9"
            return
        if marker == 0xD8:
            at = start + 2
            continue
        length = struct.unpack(">H", data[start + 2:start + 4])[0]
        at = start + 2 + length
        if length < 2 or at > len(data):
            raise ValueError("a segment is longer than the file")
        if turned and marker != 0xE0:
            yield b"\xff\xe1" + struct.pack(">H", len(turned) + 2) + turned
            turned = b""
        if marker in _JPEG_NEEDED:
            yield start, at
            in_scan = marker == 0xDA
        elif marker == 0xE0 and data[start + 4:start + 9] == b"JFIF\0" and length >= 16:
            yield b"\xff\xe0\0\x10" + data[start + 4:start + 16] + b"\0\0"  # without its preview
        elif marker == 0xE2 and data[start + 4:start + 16] == b"ICC_PROFILE\0":
            yield start, at
        elif marker == 0xEE and data[start + 4:start + 9] == b"Adobe" and length >= 14:
            yield b"\xff\xee\0\x0e" + data[start + 4:start + 16]  # how its colours are stored
    if in_scan:  # cut off, but shown as far as it goes
        yield at, len(data)


_PNG_NEEDED = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"acTL", b"fcTL", b"fdAT",
    b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"cICP", b"mDCV", b"cLLI", b"sBIT", b"bKGD", b"pHYs",
}


def _png(data: mmap.mmap, orientation: int) -> Iterator[_Piece]:
    yield 0, 8
    at, kind = 8, b""
    while at + 8 <= len(data) and kind != b"IEND":
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        end = min(at + 12 + length, len(data))
        if kind in _PNG_NEEDED:
            yield at, end
        if kind == b"IHDR" and orientation != 1:
            chunk = b"eXIf" + _orientation_note(orientation)
            yield struct.pack(">I", len(chunk) - 4) + chunk + struct.pack(">I", zlib.crc32(chunk))
        at = end


# How often it repeats, and its colour profile.
_GIF_NEEDED = (b"NETSCAPE2.0", b"ANIMEXTS1.0", b"ICCRGBG1012")


def _gif(data: mmap.mmap, _orientation: int) -> Iterator[_Piece]:
    def color_table(flags: int) -> int:
        return 3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0

    def after_blocks(at: int) -> int:
        while at < len(data) and data[at]:
            at += data[at] + 1
        return min(at + 1, len(data))

    at = 13 + color_table(data[10])
    yield 0, at
    while at < len(data):
        start, kind = at, data[at]
        if kind == 0x2C:
            at = after_blocks(at + 11 + color_table(data[at + 9]))
            yield start, at
        elif kind == 0x21:
            at = after_blocks(at + 2)
            if data[start + 1] == 0xF9 or data[start + 1] == 0xFF and data[start + 3:start + 14] in _GIF_NEEDED:
                yield start, at
        elif kind == 0x3B:
            break
        else:
            at += 1  # filling between blocks, which every reader skips
    yield b"\x3b"


_WEBP_NEEDED = {b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}
_WEBP_EXIF, _WEBP_XMP = 0x08, 0x04


def _webp(data: mmap.mmap, orientation: int) -> Iterator[_Piece]:
    kept: list[_Piece] = []
    extended = False
    at = 12
    while at + 8 <= len(data):
        kind, length = struct.unpack("<4sI", data[at:at + 8])
        end = min(at + 8 + length + length % 2, len(data))
        if kind == b"VP8X":
            extended = True
            flags = data[at + 8] & ~(_WEBP_EXIF | _WEBP_XMP) | (_WEBP_EXIF if orientation != 1 else 0)
            kept.append(data[at:at + 8] + bytes([flags]) + data[at + 9:end])
        elif kind in _WEBP_NEEDED:
            kept.append((at, end))
        at = end
    if extended and orientation != 1:
        note = _orientation_note(orientation)
        kept.append(struct.pack("<4sI", b"EXIF", len(note)) + note)
    size = sum(len(piece) if isinstance(piece, bytes) else piece[1] - piece[0] for piece in kept)
    yield struct.pack("<4sI4s", b"RIFF", size + 4, b"WEBP")
    yield from kept


_PICTURES = {".jpg": _jpeg, ".png": _png, ".gif": _gif, ".webp": _webp}


# Brightness as on every usual screen. For any other, notes in the picture may say how to show it.
_USUAL_BRIGHTNESS = {"bt709", "smpte170m", "bt470bg", "iec61966-2-1"}


def _without_notes(source: Path) -> list[str]:
    """How FFmpeg leaves out the notes (SEI) between the pictures of H.264 and H.265, in which any text can stand.

    Not for an H.265 video that is HDR or does not say, and not for other codecs: theirs stay. So does what
    stands once in the header of an H.265 file, which FFmpeg copies whole: usually how it was encoded.
    """
    info = get_video_info(source)
    if info["codec"] is None:
        raise MediaRefused("What this video says about itself could not be removed: FFmpeg cannot read it.")
    kinds = "6" if info["codec"] == "h264" else "39|40" if info["codec"] == "hevc" else None
    if kinds is None or info["codec"] == "hevc" and info["colorTransfer"] not in _USUAL_BRIGHTNESS:
        return []
    return ["-bsf:v", f"filter_units=remove_types={kinds}"]


# Kinds that do not occur in such a stream.
_NO_NOTES = {"h264": "31", "hevc": "63"}


@dataclass(frozen=True)
class VideoTracks:
    kept: tuple[str, ...]  # a hash of the picture, and of each sound track, as write_without_metadata() keeps them
    say_more: bool  # whether there are notes or tracks that it would leave out


def video_tracks(source: Path) -> VideoTracks:
    """Read a whole video, without writing anything. Two with the same ``kept`` look and sound the same.

    Blocks, so call it in a worker thread. Raises MediaRefused.
    """
    info, without_notes = get_video_info(source), _without_notes(source)
    # Through the same filter, or the two could not be compared.
    with_notes = without_notes and ["-bsf:v", f"filter_units=remove_types={_NO_NOTES[info['codec']]}"]
    # FFmpeg may finish the two in either order. The first names the track before each hash, "0,v,SHA256=...".
    each_track, one_hash = (["-c", "copy", "-f", kind, "-hash", "sha256", "-"] for kind in ("streamhash", "hash"))
    command = [
        "ffmpeg", "-v", "error", *media_input(source),
        *MAIN_PICTURE, "-map", "0:a?", *without_notes, *each_track, *MAIN_PICTURE, *with_notes, *one_hash,
    ]
    try:
        result = run_media_tool(command, timeout=encode_seconds(0))
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise MediaRefused("This video could not be read to its end.") from exc
    lines = result.stdout.decode().split()
    kept, picture = [line for line in lines if "," in line], [line for line in lines if "," not in line]
    if result.returncode != 0 or not kept or len(picture) != 1:
        raise MediaRefused("This video cannot be read. It may be damaged.")
    return VideoTracks(tuple(kept), say_more=not kept[0].endswith(f",{picture[0]}") or info["streams"] > len(kept))


def _write_video(source: Path, target: Path) -> None:
    """Copy the picture and the sound into a new file.

    Other tracks go: drones write where they were into the subtitles, and cameras into a track of their own.
    """
    command = [
        "ffmpeg", "-y", "-v", "error", *media_input(source),
        *MAIN_PICTURE, "-map", "0:a?", "-c", "copy", *_without_notes(source),
        "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
        "-fflags", "+bitexact", "-movflags", "+faststart", str(target),
    ]
    refused = "What this video says about itself, such as where it was made, could not be removed"
    try:
        result = run_media_tool(command, timeout=encode_seconds(0))
    except FileNotFoundError as exc:
        raise MediaRefused(f"{refused}: that needs FFmpeg on the server.") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaRefused(f"{refused}: it took too long.") from exc
    if result.returncode != 0 or not target.is_file() or not target.stat().st_size:
        raise MediaRefused(f"{refused}. It may be damaged.")
