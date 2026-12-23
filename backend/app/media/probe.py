"""The size and length of a media file."""
import json
import subprocess
from pathlib import Path

from PIL import Image

from .orientation import exif_orientation
from .tool_run import run_media_tool
from .tools import media_input


def get_image_dimensions(file_path: Path) -> tuple[int, int]:
    """Width and height of an image as it is shown."""
    with Image.open(file_path) as img:
        width, height = img.size
        return (height, width) if exif_orientation(img) >= 5 else (width, height)


def get_video_info(file_path: Path) -> dict:
    """Get video dimensions and duration using ffprobe."""
    try:
        result = run_media_tool(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries",
                "stream=codec_type,codec_name,profile,width,height,pix_fmt,color_transfer,avg_frame_rate,bit_rate,field_order,channels:stream_side_data=rotation:stream_disposition=attached_pic",
                "-show_entries", "format=duration,bit_rate",
                "-of", "json",
                *media_input(file_path),
            ],
            text=True,
            timeout=30,
        )
        if result.returncode == 0:
            payload = json.loads(result.stdout or "{}")
            streams = payload.get("streams") or []
            pictures = [item for item in streams if item.get("codec_type") == "video"]
            # A cover comes first in some files, and is not what plays.
            stream = min(pictures, key=lambda item: (item.get("disposition") or {}).get("attached_pic", 0), default={})
            audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), {})
            format_info = payload.get("format") or {}
            frame_rate_raw = str(stream.get("avg_frame_rate") or "0/0")
            numerator, _, denominator = frame_rate_raw.partition("/")
            try:
                frame_rate = float(numerator) / float(denominator) if float(denominator) else None
            except (TypeError, ValueError, ZeroDivisionError):
                frame_rate = None
            return {
                "width": int(stream.get("width") or 0) or None,
                "height": int(stream.get("height") or 0) or None,
                "duration": float(format_info["duration"]) if format_info.get("duration") else None,
                "codec": str(stream.get("codec_name") or "").lower() or None,
                "videoBitrateKbps": (
                    round(int(stream["bit_rate"]) / 1000)
                    if stream.get("bit_rate") else None
                ),
                "bitrateKbps": (
                    round(int(format_info["bit_rate"]) / 1000)
                    if format_info.get("bit_rate") else None
                ),
                "profile": str(stream.get("profile") or "") or None,
                "pixelFormat": str(stream.get("pix_fmt") or "").lower() or None,
                "colorTransfer": str(stream.get("color_transfer") or "").lower() or None,
                "fieldOrder": str(stream.get("field_order") or "").lower() or None,
                "frameRate": frame_rate,
                "rotation": next((int(item["rotation"]) for item in stream.get("side_data_list") or [] if item.get("rotation")), 0),
                "audioCodec": str(audio_stream.get("codec_name") or "").lower() or None,
                "audioChannels": int(audio_stream.get("channels") or 0) or None,
                "streams": len(streams),
                "largestPicture": max((int(item.get("width") or 0) * int(item.get("height") or 0) for item in pictures), default=0),
            }
    except (subprocess.TimeoutExpired, FileNotFoundError, ValueError, json.JSONDecodeError):
        pass
    return {
        "width": None,
        "height": None,
        "duration": None,
        "codec": None,
        "videoBitrateKbps": None,
        "bitrateKbps": None,
        "profile": None,
        "pixelFormat": None,
        "colorTransfer": None,
        "fieldOrder": None,
        "frameRate": None,
        "audioCodec": None,
        "audioChannels": None,
        "streams": 0,
    }


def upright_size(info: dict) -> tuple[int | None, int | None]:
    """The size a video is shown at: a phone stores it lying on its side, with a note to turn it."""
    width, height = info.get("width"), info.get("height")
    return (height, width) if abs(info.get("rotation") or 0) % 180 == 90 else (width, height)


def get_media_info(file_path: Path, extension: str) -> dict:
    """Get media dimensions and duration, the size as the media is shown."""
    ext = extension.lower()
    if ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        try:
            width, height = get_image_dimensions(file_path)
            return {"width": width, "height": height, "duration": None}
        except Exception:
            return {"width": None, "height": None, "duration": None}
    elif ext in (".webm", ".mp4"):
        info = get_video_info(file_path)
        width, height = upright_size(info)
        return {**info, "width": width, "height": height}
    return {"width": None, "height": None, "duration": None}
