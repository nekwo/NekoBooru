"""Optimized files waiting for whoever had them made to review them."""
from __future__ import annotations

import shutil
import threading
import time
import uuid
from pathlib import Path

from ..core import settings
from ..models import Post

_previews_lock = threading.Lock()
_previews: dict[str, dict] = {}
_TTL_SECONDS = 60 * 60


def _drop_stale_previews():
    now = time.time()
    stale_paths = []
    with _previews_lock:
        for preview_id, preview in list(_previews.items()):
            if preview["expiresAt"] <= now or not preview["path"].exists():
                stale_paths.append(preview["path"])
                _previews.pop(preview_id, None)
    for path in stale_paths:
        path.unlink(missing_ok=True)
    preview_dir = settings.cache_dir / "optimize-previews"
    if preview_dir.exists():
        for path in preview_dir.iterdir():
            try:
                if path.is_file() and path.stat().st_mtime <= now - _TTL_SECONDS:
                    path.unlink(missing_ok=True)
            except OSError:
                continue


def store_preview(
    source: Path,
    output_extension: str,
    *,
    user_id: int,
    post_id: int,
    source_sha256: str,
    source_extension: str,
    output_sha256: str,
    compatibility: str | None = None,
) -> tuple[str, str]:
    _drop_stale_previews()
    preview_id = uuid.uuid4().hex
    preview_dir = settings.cache_dir / "optimize-previews"
    preview_dir.mkdir(parents=True, exist_ok=True)
    preview_path = preview_dir / f"{preview_id}{output_extension.lower()}"
    shutil.move(str(source), str(preview_path))
    with _previews_lock:
        _previews[preview_id] = {
            "path": preview_path,
            "extension": output_extension.lower(),
            "expiresAt": time.time() + _TTL_SECONDS,
            "userId": user_id,
            "postId": post_id,
            "sourceSha256": source_sha256,
            "sourceExtension": source_extension.lower(),
            "outputSha256": output_sha256,
            "compatibility": compatibility,
        }
    return preview_id, f"/api/posts/optimize-previews/{preview_id}"


def claim_preview(
    preview_id: str,
    post: Post,
    required_compatibility: str | None = None,
) -> dict:
    """Atomically claim the exact reviewed artifact for replacement."""
    _drop_stale_previews()
    with _previews_lock:
        preview = _previews.get(preview_id)
        if not preview:
            raise ValueError("reviewed preview expired; generate a new preview")
        if preview["postId"] != post.id:
            raise ValueError("reviewed preview does not belong to this post")
        if preview["sourceSha256"] != post.sha256:
            raise ValueError("post changed after preview; generate a new preview")
        if preview["sourceExtension"] != post.extension.lower():
            raise ValueError("post format changed after preview; generate a new preview")
        if preview.get("compatibility") != required_compatibility:
            raise ValueError("reviewed preview mode no longer matches the requested operation")
        preview_path = Path(preview["path"])
        if not preview_path.exists():
            _previews.pop(preview_id, None)
            raise ValueError("reviewed preview file is missing")
        _previews.pop(preview_id, None)
    return {**preview, "path": preview_path}


def forget_previews(post_ids: set[int]) -> list[Path]:
    """Forget the smaller copies of posts that are gone for good; returns their files, for the caller to remove."""
    with _previews_lock:
        of_these = [preview_id for preview_id, preview in _previews.items() if preview["postId"] in post_ids]
        return [_previews.pop(preview_id)["path"] for preview_id in of_these]


def own_preview(preview_id: str, user_id: int) -> tuple[Path, str] | None:
    """The preview's file and extension, or None if it is gone or another user's."""
    _drop_stale_previews()
    with _previews_lock:
        preview = _previews.get(preview_id)
        if not preview or preview["userId"] != user_id:
            return None
        return preview["path"], preview["extension"]
