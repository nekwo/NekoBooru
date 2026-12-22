import asyncio
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

SOURCE = Path("source.mp4")
HARDWARE = (["-hwaccel", "cuda"], "scale=2:2")


class PreviewEncodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from app.media import preview_encode
        from app.uploads import job_runners as upload_job_runners

        cls.preview = preview_encode
        cls.runners = upload_job_runners

    def test_large_sources_use_the_first_hardware_decoder_that_works(self):
        hardware, software = self.preview._hardware_decodes(), self.preview.SOFTWARE_DECODE
        for size, works, expected in (
            ((854, 480), [], [software]),  # small enough that probing costs more than it saves
            ((3840, 2160), [False, True], [hardware[1], software]),
            ((3840, 2160), [False, False], [software]),
        ):
            info = dict(zip(("width", "height"), size))
            with patch.object(self.preview, "get_video_info", return_value=info), \
                 patch.object(self.preview, "_decode_works", side_effect=works):
                self.assertEqual(self.preview.preview_decodes(SOURCE), expected, (size, works))

    def test_decoder_options_come_before_the_input(self):
        cmd = self.preview.preview_command(SOURCE, Path("out.mp4"), HARDWARE)
        self.assertLess(cmd.index("-hwaccel"), cmd.index("-i"))

    def _encode(self, outcomes):
        runners = self.runners
        with patch.object(runners, "preview_decodes", return_value=[HARDWARE, self.preview.SOFTWARE_DECODE]), \
             patch.object(runners.jobs, "set_progress", new=AsyncMock()), \
             patch.object(runners, "_run_ffmpeg", side_effect=outcomes) as run:
            try:
                asyncio.run(runners._encode_preview("job", SOURCE, Path("out.mp4"), 10, threading.Event()))
            finally:
                self.runs = [call.args[0] for call in run.call_args_list]

    def test_failed_hardware_encode_is_retried_in_software(self):
        self._encode([self.runners.jobs.JobError("ffmpeg_failed", "no"), None])
        self.assertIn("-hwaccel", self.runs[0])
        self.assertNotIn("-hwaccel", self.runs[1])

    def test_cancel_does_not_start_the_software_encode(self):
        with self.assertRaises(self.runners.jobs.JobCancelled):
            self._encode([self.runners.jobs.JobCancelled()])
        self.assertEqual(len(self.runs), 1)

    def test_progress_reports_every_percent_of_a_stage(self):
        runners = self.runners

        async def run():
            emit = runners._ffmpeg_progress_bridge(asyncio.get_running_loop(), "job", "sample", "proxy", 55, 20)
            for percent in (25, 25, 26, 27):
                emit(percent, {})
            await asyncio.sleep(0.05)

        with patch.object(runners.jobs, "set_progress", new=AsyncMock()) as progress:
            asyncio.run(run())
        calls = [call.args for call in progress.call_args_list]
        self.assertEqual([args[4] for args in calls], ["Proxy 25%", "Proxy 26%", "Proxy 27%"])
        self.assertEqual(runners.jobs._stage_progress("sample", "proxy", calls[1][3]), 26)


if __name__ == "__main__":
    unittest.main()
