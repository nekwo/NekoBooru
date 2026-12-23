"""A post of a saved booru, its file fetched from the server it is on."""
from __future__ import annotations

import uuid

import httpx

from ..boorus import original_of
from ..core import settings
from ..media import MediaRefused, accept_upload, checked_in_turn
from ..models import User
from .remote_files import ImportFailed, save_response


async def import_from_booru(user: User, booru_id: int, post_id: int) -> dict:
    """An upload token for the file. What it says of the post is the caller's to send along with it."""
    token = str(uuid.uuid4())
    try:
        async with original_of(user, booru_id, post_id) as (post, response):
            path = settings.uploads_dir / f"{token}{post['extension']}"
            size = await save_response(response, path)
        path = await checked_in_turn(user.id, path, accept_upload, token, path, user.id)
    except httpx.HTTPError as exc:
        message = "The server of this booru broke off while it sent this file."
        raise ImportFailed(502, {"code": "booru_unreachable", "message": message}) from exc
    except MediaRefused as exc:
        raise ImportFailed(400, str(exc)) from exc
    return {"token": token, "filename": f"{post_id}{path.suffix}", "size": size}
