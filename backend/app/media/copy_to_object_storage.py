"""Copy the pictures and thumbnails of the data folder to the object storage of NEKO_S3_*.

    cd backend && python -m app.media.copy_to_object_storage

Only what is not there in its full size is sent, so it can be stopped and run again.
Nothing is deleted, here or there. To change a running server over: run this, stop the
server, run it again for what was added meanwhile, then start the server with NEKO_S3_* set.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..core import settings
from .object_storage import ObjectStorage, StorageUnavailable

_AT_ONCE = 8
# Anything else in these folders is what a crash left of a file being made.
_STORED = re.compile(r"[0-9a-f]{64}\.[a-z0-9]+")


def copy_all(progress=print) -> Counter:
    """How many files were ``copied``, were ``there`` already and ``failed``."""
    storage, done = ObjectStorage(), Counter()

    def copy(file: tuple[str, Path]) -> tuple[str, str]:
        key, path = file
        try:
            size = path.stat().st_size
            if storage.size(key) == size:
                return "there", ""
            storage.copy_from(key, path)
            if storage.size(key) != size:
                return "failed", f"{key}: it has another size there"
            return "copied", ""
        except (OSError, StorageUnavailable) as exc:
            return "failed", f"{key}: {exc}"

    with ThreadPoolExecutor(_AT_ONCE) as pool:
        for outcome, problem in pool.map(copy, _stored_files()):
            done[outcome] += 1
            if problem:
                progress(problem)
            if sum(done.values()) % 500 == 0:
                progress(_summary(done))
    return done


def _stored_files() -> Iterator[tuple[str, Path]]:
    for folder, root in (("posts", settings.posts_dir), ("thumbs", settings.thumbs_dir)):
        for path in sorted(root.glob("??/*")):
            if _STORED.fullmatch(path.name) and path.parent.name == path.name[:2]:
                yield f"{folder}/{path.parent.name}/{path.name}", path


def _summary(done: Counter) -> str:
    return f"{done['copied']} copied, {done['there']} already there, {done['failed']} failed"


def main() -> int:
    if not settings.s3_endpoint:
        print("Set NEKO_S3_ENDPOINT, NEKO_S3_BUCKET, NEKO_S3_KEY_ID and NEKO_S3_SECRET first.")
        return 2
    done = copy_all()
    print(_summary(done))
    return 1 if done["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
