"""Making a post of an upload: one post of each, whoever asks how often."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..accounts import Refusal
from ..media import UploadTaken, let_go_of_upload, take_upload


@contextmanager
def upload_for_post(token: str, user_id: int) -> Iterator[Path | None]:
    """The file behind an account's upload token for create_post(), and for nobody else meanwhile or afterwards.

    None when the server has no such file. Raises Refusal when a post is being made of it, or was. A file that
    is still there at the end can be taken again.
    """
    try:
        path = take_upload(token, user_id)
    except UploadTaken as exc:
        raise Refusal(409, "upload_used", str(exc)) from exc
    try:
        yield path
    finally:
        if path is not None:
            let_go_of_upload(token)
