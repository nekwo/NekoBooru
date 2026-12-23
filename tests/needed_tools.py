"""For tests of what not every computer has (not a test module itself): they are skipped where it is missing.

With NEKOBOORU_TESTS_NEED_ALL set, as on GitHub, it must be there: a run that left something out would look
like one that tried it.
"""
import importlib.util
import os
import shutil
import unittest


def _needs(there, name: str):
    if there:
        return lambda test: test
    if os.environ.get("NEKOBOORU_TESTS_NEED_ALL"):
        raise RuntimeError(f"{name} is not installed, and NEKOBOORU_TESTS_NEED_ALL asks for every test")
    return unittest.skip(f"{name} is not installed")


needs_ffmpeg = _needs(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg")
needs_cryptography = _needs(importlib.util.find_spec("cryptography"), "The cryptography package")
