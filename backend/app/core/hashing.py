import hashlib
from pathlib import Path


def calculate_sha256(file_path: Path) -> str:
    """Calculate SHA256 hash of a file."""
    return _hashes(file_path, "sha256")[0]


def calculate_md5(file_path: Path) -> str:
    """MD5 of a file: the id boorus publish for a post's original."""
    return _hashes(file_path, "md5")[0]


def sha256_and_md5(file_path: Path) -> tuple[str, str]:
    """Both, reading the file once: from a disk, that is what takes long with a large one."""
    return _hashes(file_path, "sha256", "md5")


def _hashes(file_path: Path, *names: str) -> tuple[str, ...]:
    hashes = [hashlib.new(name, usedforsecurity=False) for name in names]
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(1 << 20), b""):
            for each in hashes:
                each.update(byte_block)
    return tuple(each.hexdigest() for each in hashes)
