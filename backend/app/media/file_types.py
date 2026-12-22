"""The kinds of file a library holds, and what each is called."""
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

# What a site says it sends -> the extension it is stored under.
MIME_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/jfif": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "video/webm": ".webm",
    "video/mp4": ".mp4",
}


def content_type(extension: str) -> str:
    return _CONTENT_TYPES.get(extension.lower(), "application/octet-stream")


def normalize_upload_extension(extension: str) -> str:
    """Map browser/OS JPEG variants to the app's canonical stored extension."""
    ext = (extension or "").lower()
    if ext == ".jfif":
        return ".jpg"
    return ext
