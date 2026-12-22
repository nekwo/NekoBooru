"""Small real files to upload (not a test module itself)."""
import io
from unittest.mock import patch

# How an MP4 begins. Whoever reads more of it needs read_as_a_video().
MP4_START = b"\0\0\0\x18ftypisom\0\0\2\0isomiso2" + b"video"


def picture(color=(1, 2, 3), size=(8, 8), kind="PNG") -> bytes:
    from PIL import Image

    content = io.BytesIO()
    Image.new("RGB", size, color).save(content, kind)
    return content.getvalue()


def read_as_a_video(**info):
    """ffprobe finds a small video in whatever it is given."""
    found = {"width": 64, "height": 48, "duration": 1.0, "streams": 1, "rotation": 0, **info}
    return patch("app.media.upload_check.get_video_info", return_value=found)
