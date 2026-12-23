"""Updating the yt-dlp of a packaged app, which has no pip: its files from PyPI, in a folder of their own."""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from ..uploads import YtdlpFailed, new_ytdlp_copy, run_ytdlp, use_ytdlp_copy

_PYPI, _FILES = "https://pypi.org/pypi", "https://files.pythonhosted.org/"
_MOST_BYTES, _MOST_UNPACKED = 64 * 1024**2, 256 * 1024**2
_PARTS = ("yt_dlp", "yt_dlp_ejs")
# How yt-dlp names the version of its part for YouTube that fits it.
_FITTING_PART = re.compile(r"^yt-dlp-ejs\s*==\s*([\w.]+)", re.MULTILINE)


def install_beside_app(target: str) -> str:
    """Install this version, or the ``latest``, and have downloads use it once it has shown that it runs.

    Returns what was installed. Raises when anything goes wrong, and then the one before stays in use.
    """
    release = _release("yt-dlp", target)
    releases = [release]
    # A version from before it needed that part names none.
    if fitting := _FITTING_PART.search("\n".join(release["info"].get("requires_dist") or [])):
        releases.append(_release("yt-dlp-ejs", fitting[1]))
    copy = new_ytdlp_copy()
    try:
        for each in releases:
            _unpack(_wheel(each), copy)
        try:
            about = run_ytdlp("about", copy=copy)
        except YtdlpFailed as exc:
            raise RuntimeError(f"This version does not run in this app: {exc}") from exc
        if Path(about["path"]).parent.parent != copy:  # it fell back on the one it has
            raise RuntimeError("This version does not run in this app. A newer NekoBooru may be able to use it.")
        use_ytdlp_copy(copy)
    except BaseException:
        shutil.rmtree(copy, ignore_errors=True)
        raise
    return "Installed " + " and ".join(f"{each['info']['name']} {each['info']['version']}" for each in releases)


def _release(name: str, version: str) -> dict:
    address = f"{_PYPI}/{name}/json" if version == "latest" else f"{_PYPI}/{name}/{quote(version, safe='')}/json"
    try:
        return json.loads(_get(address))
    except HTTPError as exc:
        if exc.code == 404:
            raise RuntimeError(f"There is no {name} {version}") from exc
        raise


def _wheel(release: dict) -> bytes:
    file = next((file for file in release["urls"] if file["packagetype"] == "bdist_wheel"), None)
    if file is None or not file["url"].startswith(_FILES):
        raise RuntimeError(f"{release['info']['name']} {release['info']['version']} has no file to install")
    content = _get(file["url"])
    if hashlib.sha256(content).hexdigest() != file["digests"]["sha256"]:
        raise RuntimeError(f"{file['filename']} arrived damaged")
    return content


def _get(address: str) -> bytes:
    with urlopen(Request(address, headers={"User-Agent": "NekoBooru-update-checker"}), timeout=30) as response:
        content = response.read(_MOST_BYTES + 1)
    if len(content) > _MOST_BYTES:
        raise RuntimeError("The answer is too large")
    return content


def _unpack(wheel: bytes, folder: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        # extract() keeps to the folder, whatever a name says.
        files = [file for file in archive.infolist() if file.filename.split("/")[0] in _PARTS]
        if sum(file.file_size for file in files) > _MOST_UNPACKED:
            raise RuntimeError("The files are too large")
        for file in files:
            archive.extract(file, folder)
