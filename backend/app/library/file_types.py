"""The kinds of file a library holds, by extension."""
from __future__ import annotations

EXTENSIONS_BY_TYPE = {
    "image": (".jpg", ".jpeg", ".png", ".webp"),
    "gif": (".gif",),
    "video": (".webm", ".mp4"),
}
VIDEO_EXTENSIONS = EXTENSIONS_BY_TYPE["video"]

_CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".webm": "video/webm",
    ".mp4": "video/mp4",
}


def content_type(extension: str) -> str:
    return _CONTENT_TYPES.get(extension, "application/octet-stream")
