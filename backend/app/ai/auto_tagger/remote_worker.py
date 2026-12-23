"""Tagging on another NekoBooru: asking it for its status, sending it files, and the JSON a result travels as."""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from .core import AutoTagOptions, AutoTagResult
from .options import tagger_worker_token

logger = logging.getLogger(__package__)

# The address of a worker the app starts itself, and whether that is over.
_own_worker: tuple[str, threading.Event] = ("", threading.Event())


def wait_for_own_worker(url: str) -> Callable[[], None]:
    """Have files for the worker at this address wait until it answers. Call what is returned then, or when it cannot."""
    global _own_worker
    over = threading.Event()
    _own_worker = url, over
    return over.set


def remote_worker_status(opts: AutoTagOptions) -> dict:
    """Report remote-worker config and live reachability (used by the UI)."""
    info = {
        "enabled": bool(opts.remoteEnabled),
        "url": opts.remoteUrl,
        "tokenConfigured": bool(tagger_worker_token()),
        "reachable": False,
        "worker": None,
        "error": None,
    }
    if not (opts.remoteEnabled and opts.remoteUrl):
        return info
    address, over = _own_worker
    if opts.remoteUrl == address and not over.is_set():
        return {**info, "error": "worker_starting"}
    import httpx  # base dependency

    try:
        headers = {}
        token = tagger_worker_token()
        if token:
            headers["X-Tagger-Token"] = token
        response = httpx.get(
            f"{opts.remoteUrl.rstrip('/')}/api/auto-tags/worker-status",
            headers=headers,
            # Pages wait for this answer, and a computer that is off never sends one.
            timeout=httpx.Timeout(10.0, connect=2.0),
        )
        if response.status_code == 200:
            worker = response.json()
            info["reachable"] = True
            info["worker"] = {
                "torch": worker.get("torch"),
                "onnx": worker.get("onnx"),
                "torchDevice": worker.get("torchDevice"),
                "models": worker.get("models"),
                "ffmpeg": worker.get("ffmpeg"),
            }
        else:
            info["error"] = f"worker_error_{response.status_code}"
    except Exception as exc:  # noqa: BLE001
        info["error"] = f"worker_unreachable: {exc}"
    return info


def tag_media_remote(path: Path, opts: AutoTagOptions) -> AutoTagResult:
    """Forward inference to a remote GPU worker. Never raises: an unreachable
    worker returns a soft error so the caller (e.g. upload) still succeeds."""
    import httpx  # base dependency

    address, over = _own_worker
    if opts.remoteUrl == address:
        over.wait(opts.remoteTimeoutSeconds)
    url = f"{opts.remoteUrl.rstrip('/')}/api/auto-tags/infer"
    # The worker must run models locally; never let it bounce the request onward.
    payload = asdict(opts)
    payload["remoteEnabled"] = False
    payload["remoteUrl"] = ""
    headers = {}
    token = tagger_worker_token()
    if token:
        headers["X-Tagger-Token"] = token
    try:
        with open(path, "rb") as fh:
            files = {"file": (path.name, fh)}
            data = {"options": json.dumps(payload)}
            response = httpx.post(
                url,
                files=files,
                data=data,
                headers=headers,
                timeout=float(opts.remoteTimeoutSeconds),
            )
        if response.status_code != 200:
            logger.warning("remote tagger worker answered %s: %s", response.status_code, response.text[:200])
            return AutoTagResult(enabled=True, model="remote", error=f"worker_error_{response.status_code}")
        body = response.json()
        return AutoTagResult(
            tags=list(body.get("tags") or []),
            character_tags=list(body.get("characterTags") or []),
            copyright_tags=list(body.get("copyrightTags") or []),
            rating=dict(body.get("rating") or {}),
            safety=body.get("safety"),
            unsafe_seen=bool(body.get("unsafeSeen")),
            categories=dict(body.get("categories") or {}),
            display_names=dict(body.get("displayNames") or {}),
            evidence=dict(body.get("evidence") or {}),
            model=body.get("model") or "remote",
            enabled=bool(body.get("enabled", True)),
            error=body.get("error"),
        )
    except Exception as exc:  # noqa: BLE001 - connection/timeout/parse all degrade softly
        # Not said in the answer: where the worker runs is for admins to know.
        logger.warning("remote tagger worker unreachable at %s: %s", url, exc)
        return AutoTagResult(enabled=True, model="remote", error="worker_unreachable")


def result_to_json(result: AutoTagResult) -> str:
    return json.dumps({
        "tags": result.tags,
        "characterTags": result.character_tags,
        "copyrightTags": result.copyright_tags,
        "rating": result.rating,
        "safety": result.safety,
        "unsafeSeen": result.unsafe_seen,
        "categories": result.categories,
        "displayNames": result.display_names,
        "evidence": result.evidence,
        "model": result.model,
        "enabled": result.enabled,
        "error": result.error,
        "durationMs": result.duration_ms,
    })
