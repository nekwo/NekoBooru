"""Copies the database of a running server into its backups folder and prints where the copy is.

The same copy the app makes before an upgrade: complete and safe to take while people use the
server, unlike a copy of nekobooru.db itself. The ten newest are kept.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.core import create_backup  # noqa: E402

print(asyncio.run(create_backup("by-hand")))
