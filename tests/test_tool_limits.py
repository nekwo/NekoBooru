"""FFmpeg on a file somebody uploaded: for so long, with so much memory, and no more."""
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support


class ToolLimitTests(unittest.TestCase):
    """Python stands in for an FFmpeg that a file makes run wild."""

    @classmethod
    def setUpClass(cls):
        support.add_backend_path()

    def test_a_tool_that_hangs_is_stopped(self):
        from app.media import run_media_tool

        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            run_media_tool([sys.executable, "-c", "import time; time.sleep(60)"], timeout=1)
        self.assertLess(time.monotonic() - started, 20)

    @unittest.skipUnless(sys.platform in ("win32", "linux"), "no memory limit on this system")
    def test_a_tool_gets_no_more_memory_than_allowed(self):
        from app.core import settings
        from app.media import run_media_tool

        eat = [sys.executable, "-c", "import time; time.sleep(1); print(len(bytearray(600 * 1024 * 1024)))"]
        self.assertEqual(run_media_tool(eat, timeout=60).returncode, 0)
        with patch.object(settings, "media_tool_memory_mb", 300):
            stopped = run_media_tool(eat, timeout=60)
        self.assertNotEqual(stopped.returncode, 0)
        self.assertIn(b"MemoryError", stopped.stderr)

    @unittest.skipUnless(sys.platform in ("win32", "linux"), "no memory limit on this system")
    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_the_taggers_hold_ffmpeg_to_the_same_limit(self):
        from app.ai.auto_tagger.taggers import extract_video_frames_at_timestamps
        from app.core import settings

        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", NEKO_CACHE_DIR=folder):
            video = Path(folder) / "clip.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=1", str(video)], check=True, timeout=60
            )
            self.assertEqual(len(extract_video_frames_at_timestamps(video, [0.5], prefix="limit-")), 1)
            with patch.object(settings, "media_tool_memory_mb", 1):
                self.assertEqual(extract_video_frames_at_timestamps(video, [0.5], prefix="limit-"), [])


if __name__ == "__main__":
    unittest.main()
