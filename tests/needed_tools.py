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
# Of the AI packages, which the base install lacks, these two small ones.
needs_huggingface_hub = _needs(importlib.util.find_spec("huggingface_hub"), "The huggingface_hub package")
needs_numpy = _needs(importlib.util.find_spec("numpy"), "The numpy package")
needs_cryptography = _needs(importlib.util.find_spec("cryptography"), "The cryptography package")
