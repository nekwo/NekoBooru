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
        from app.services import preview_encode, upload_job_runners

        cls.preview = preview_encode
        cls.runners = upload_job_runners

    def _decodes(self, width, height, works):
        with patch.object(self.preview, "get_video_info", return_value={"width": width, "height": height}), \
             patch.object(self.preview, "_decode_works", side_effect=works) as probe:
            return self.preview.preview_decodes(SOURCE), probe

    def test_small_sources_skip_the_hardware_probe(self):
        decodes, probe = self._decodes(854, 480, [])
        self.assertEqual(decodes, [self.preview.SOFTWARE_DECODE])
        probe.assert_not_called()

    def test_first_working_hardware_decoder_is_used_with_software_behind_it(self):
        decodes, _ = self._decodes(3840, 2160, [False, True])
        self.assertEqual(decodes, [self.preview._hardware_decodes()[1], self.preview.SOFTWARE_DECODE])

    def test_no_working_hardware_means_software(self):
        decodes, _ = self._decodes(3840, 2160, [False, False])
        self.assertEqual(decodes, [self.preview.SOFTWARE_DECODE])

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
