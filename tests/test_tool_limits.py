"""FFmpeg on a file somebody uploaded: for so long, with so much memory, and no more."""
import subprocess
import sys
import time
import unittest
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


if __name__ == "__main__":
    unittest.main()
