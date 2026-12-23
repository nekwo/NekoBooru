import asyncio
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from needed_tools import needs_numpy


class PerformancePathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)

    @needs_numpy
    def test_vocabulary_handles_more_scores_than_tags(self):
        from app.ai.auto_tagger.taggers.onnx_inputs import _TagVocabulary

        vocab = _TagVocabulary(["a", "b"], ["general", "general"])
        self.assertEqual(vocab.passing([0.9, 0.9, 0.9, 0.9], lambda _category: 0.5), [0, 1])

    def test_source_image_is_shrunk_once_and_shared(self):
        from PIL import Image
        from app.ai import auto_tagger

        with tempfile.TemporaryDirectory() as tmp:
            panorama = Path(tmp) / "panorama.png"
            Image.new("RGB", (9000, 2400), (10, 120, 200)).save(panorama)
            first = auto_tagger.taggers.onnx_inputs._source_rgb(panorama)
            second = auto_tagger.taggers.onnx_inputs._source_rgb(panorama)

            self.assertIs(first, second)
            # Shrunk, but the short side stays above what a squashing model needs.
            self.assertLessEqual(max(first.size), 9000)
            self.assertGreaterEqual(min(first.size), auto_tagger.taggers.onnx_inputs.TAGGER_SOURCE_MIN_SIDE)
            self.assertEqual(first.mode, "RGB")

            small = Path(tmp) / "small.png"
            Image.new("RGBA", (300, 200), (0, 0, 0, 0)).save(small)
            self.assertEqual(auto_tagger.taggers.onnx_inputs._source_rgb(small).size, (300, 200))

            # A rewritten file is decoded again, not served from the cache.
            Image.new("RGB", (640, 480), "white").save(small)
            self.assertEqual(auto_tagger.taggers.onnx_inputs._source_rgb(small).size, (640, 480))

    def test_restart_waiter_returns_when_the_old_process_exits(self):
        from app.process_wait import wait_for_exit

        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
        # On Linux an exited child counts as running until its parent collects it.
        threading.Thread(target=proc.wait, daemon=True).start()
        start = time.monotonic()
        self.assertTrue(wait_for_exit(proc.pid, timeout=10))
        self.assertLess(time.monotonic() - start, 5)
        proc.wait()

        lingering = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        try:
            self.assertFalse(wait_for_exit(lingering.pid, timeout=0.3))
        finally:
            lingering.kill()
            lingering.wait()

    def test_progress_stream_ends_with_its_job(self):
        from app.uploads import job_state

        async def collect():
            with patch.object(job_state, "snapshot", AsyncMock(return_value={"id": "j", "status": "completed"})):
                return [payload async for payload in job_state.subscribe("j")]

        self.assertEqual(asyncio.run(collect()), [{"id": "j", "status": "completed"}])

    def test_ytdlp_startup_update_runs_at_most_daily(self):
        from app.system import ytdlp_updates

        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "ytdlp-startup-update"
            with patch.object(ytdlp_updates, "_startup_marker", return_value=marker):
                self.assertTrue(ytdlp_updates._startup_update_due("latest"))
                ytdlp_updates._record_startup_update("latest")
                self.assertFalse(ytdlp_updates._startup_update_due("latest"))
                # A different pin is a reason to run again straight away.
                self.assertTrue(ytdlp_updates._startup_update_due("2025.01.01"))
                marker.write_text(f"latest\n{time.time() - 25 * 3600}", encoding="utf-8")
                self.assertTrue(ytdlp_updates._startup_update_due("latest"))


if __name__ == "__main__":
    unittest.main()
