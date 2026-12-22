"""What another NekoBooru calls when this one is its tagging worker. A token lets it in, not an account."""
import asyncio
import hmac
import json
import tempfile
from ipaddress import ip_address
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from starlette.datastructures import FormData, UploadFile

from ...accounts import hide_server_paths
from ...core import settings
from ...models import User
from ..auto_tagger import (
    infer_local,
    load_options,
    result_to_json,
    tagger_worker_token,
    validate_options,
    worker_status,
)

# auto_tags includes this router under its own prefix.
router = APIRouter()


# A proxy on this machine connects from loopback on behalf of anyone; these are how it says so.
_FORWARDING_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip", "cf-connecting-ip")


def _require_worker_token(request: Request, x_tagger_token: Optional[str] = Header(None)) -> None:
    """Authenticate inbound worker calls.

    Without a configured token (NEKO_TAGGER_WORKER_TOKEN or the saved one) only
    this machine itself may call, and only while the server is bound to loopback.
    """
    expected = tagger_worker_token()
    if not expected:
        if not (_host_is_loopback(settings.host) and _called_from_this_machine(request)):
            raise HTTPException(
                status_code=403,
                detail="This tagger worker needs a worker token before it accepts calls from other machines",
            )
    elif not hmac.compare_digest((x_tagger_token or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid or missing tagger worker token")


def _called_from_this_machine(request: Request) -> bool:
    if any(header in request.headers for header in _FORWARDING_HEADERS):
        return False
    return request.client is not None and _host_is_loopback(request.client.host)


def _host_is_loopback(host: str) -> bool:
    normalized = str(host or "").strip().lower()
    if normalized in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ip_address(normalized).is_loopback
    except ValueError:
        return False


@router.get("/worker-status", dependencies=[Depends(_require_worker_token)])
async def get_worker_status():
    # The token names no account, so the answer is cut down as for a regular one.
    return hide_server_paths(await asyncio.to_thread(worker_status), User(is_admin=False))


# Room beside the file for the options and the form's own framing.
_INFER_FORM_OVERHEAD = 2 * 1024 * 1024


async def _read_infer_form(request: Request) -> FormData:
    """The uploaded form, given up on as soon as it is larger than an upload may be."""
    too_large = HTTPException(status_code=413, detail="The file exceeds this worker's upload limit")
    received = 0

    async def receive():
        nonlocal received
        message = await request.receive()
        received += len(message.get("body") or b"")
        if received > settings.max_direct_upload_size + _INFER_FORM_OVERHEAD:
            raise too_large
        return message

    form = await Request(request.scope, receive).form()
    file = form.get("file")
    if not isinstance(file, UploadFile):
        raise HTTPException(status_code=422, detail="file is required")
    if (file.size or 0) > settings.max_direct_upload_size:
        await form.close()
        raise too_large
    return form


# The form is read in the handler, not declared as parameters: FastAPI would
# store the whole body before it checked the token.
@router.post("/infer", dependencies=[Depends(_require_worker_token)])
async def infer_media(request: Request):
    """Stateless inference endpoint served by a GPU worker instance.

    Accepts a form with a media ``file`` plus JSON ``options``, runs the model
    pipeline locally in this process, and returns the tag result. Used by another
    NekoBooru instance that has remote inference enabled.
    """
    form = await _read_infer_form(request)
    file = form["file"]
    try:
        parsed = json.loads(form.get("options") or "{}")
        if not isinstance(parsed, dict):
            parsed = {}
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=400, detail="options must be valid JSON")

    # Force local inference so a misconfigured worker can't bounce the request on.
    opts = validate_options({**load_options().__dict__, **parsed, "remoteEnabled": False, "enabled": True})

    suffix = Path(file.filename or "").suffix or ".bin"
    infer_dir = settings.cache_dir / "infer"
    infer_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(suffix=suffix, dir=infer_dir)
    tmp_path = Path(tmp_name)
    try:
        with open(fd, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        # Workers get hit by several callers at once; keep inference off the
        # event loop so queued requests are served instead of stalling the API.
        result = await asyncio.to_thread(infer_local, tmp_path, opts)
        return json.loads(result_to_json(result))
    finally:
        await form.close()
        tmp_path.unlink(missing_ok=True)
