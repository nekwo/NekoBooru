"""Making a post of an upload: one post of each, whoever asks how often."""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from ..accounts import Refusal
from ..media import UploadTaken, let_go_of_upload, take_upload
from .posts import NewPost

# Starts a job for a large file and returns it, or None for one that is saved at once.
_Save = Callable[[str, NewPost, ExitStack], Awaitable[dict | None]]
_save_large: list[_Save] = []


def save_large_files_with(save: _Save) -> None:
    """Have ``save(token, new, held)`` take over a large file; for the package above this one that has jobs."""
    _save_large.append(save)


async def job_saving(token: str, new: NewPost, held: ExitStack) -> dict | None:
    """The job that saves this upload from now on; None when it is small, and to be saved right here.

    ``held`` has the upload_for_post(), which the job takes over.
    """
    for save in _save_large:
        if job := await save(token, new, held):
            return job
    return None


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
