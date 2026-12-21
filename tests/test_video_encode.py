import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class VideoEncodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from app.media import optimize, video_encode

        cls.media = optimize
        cls.encode = video_encode

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name) / "source.mp4"
        self.source.write_bytes(b"x" * 1000)

    def _optimize(self, works, exits=(0,), info=None, extension=".mp4", **options):
        """Run the optimizer with fake FFmpeg runs; returns (result, commands)."""
        commands = []
        codes = iter(exits)
        source_info = {"codec": "av1", "width": 3840, "height": 2160, "duration": 10.0, "videoBitrateKbps": 10_000, "pixelFormat": "yuv420p", **(info or {})}

        def run(cmd, **_kwargs):
            commands.append(cmd)
            code = next(codes)
            Path(cmd[-1]).write_bytes(b"small" if code == 0 else b"")
            return code

        with patch.object(self.media, "check_ffmpeg_available", return_value=True), \
             patch.object(self.media, "get_video_info", return_value=source_info), \
             patch.object(self.media, "_run_ffmpeg_with_progress", side_effect=run), \
             patch.object(self.encode, "_works", side_effect=lambda _job, attempt: works in attempt.label if works else False):
            options = {"video_max_dimension": 720, "video_bitrate_kbps": 500, **options}
            return self.media.optimize_media_to_temp(self.source, extension, **options), commands

    @staticmethod
    def _encoder(cmd):
        return cmd[cmd.index("-c:v") + 1]

    def test_a_working_gpu_decodes_and_encodes(self):
        result, (cmd,) = self._optimize("NVIDIA")
        self.assertTrue(result["changed"], result)
        self.assertEqual(self._encoder(cmd), "av1_nvenc")
        self.assertLess(cmd.index("-hwaccel"), cmd.index("-i"))
        filters = cmd[cmd.index("-vf") + 1]
        self.assertLess(filters.index("scale_cuda"), filters.index("hwdownload"))
        self.assertIn("min(720,iw)", filters)
        self.assertEqual(cmd[cmd.index("-maxrate") + 1], "500k")

    def test_without_a_gpu_the_cpu_command_is_used(self):
        result, (cmd,) = self._optimize(None)
        self.assertTrue(result["changed"], result)
        self.assertEqual(self._encoder(cmd), "libaom-av1")
        self.assertNotIn("-hwaccel", cmd)
        self.assertNotIn("hwdownload", cmd[cmd.index("-vf") + 1])

    def test_a_gpu_encode_that_fails_partway_is_redone_on_the_cpu(self):
        result, commands = self._optimize("NVIDIA", exits=(1, 0))
        self.assertTrue(result["changed"], result)
        self.assertEqual([self._encoder(cmd) for cmd in commands], ["av1_nvenc", "libaom-av1"])

    def test_each_codec_family_is_kept(self):
        for codec, extension, expected in [("h264", ".mp4", "h264_nvenc"), ("hevc", ".mp4", "hevc_nvenc"), ("av1", ".webm", "av1_nvenc"), ("vp9", ".webm", "libvpx-vp9")]:
            with self.subTest(codec=codec):
                _, (cmd,) = self._optimize("NVIDIA", info={"codec": codec}, extension=extension)
                self.assertEqual(self._encoder(cmd), expected)
                self.assertIn("-hwaccel", cmd)

    def test_small_reductions_are_not_halved_first(self):
        _, (cmd,) = self._optimize("NVIDIA", info={"width": 1280, "height": 720})
        self.assertNotIn("scale_cuda", cmd[cmd.index("-vf") + 1])

    def test_ten_bit_sources_stay_ten_bit(self):
        _, (cmd,) = self._optimize("NVIDIA", info={"pixelFormat": "yuv420p10le"})
        self.assertTrue(cmd[cmd.index("-vf") + 1].endswith("format=p010le"))

    def test_rotated_sources_are_turned_upright_in_system_memory(self):
        _, (cmd,) = self._optimize("NVIDIA", info={"rotation": 90})
        self.assertEqual(self._encoder(cmd), "av1_nvenc")
        self.assertNotIn("-hwaccel_output_format", cmd)
        self.assertNotIn("scale_cuda", cmd[cmd.index("-vf") + 1])

    def test_social_copies_of_rotated_sources_keep_their_shape(self):
        # FFmpeg turns the picture upright before scaling, so the size must be upright too.
        _, (cmd,) = self._optimize(None, social_compatible=True, info={"rotation": -90})
        self.assertIn("scale=1068:1900", cmd[cmd.index("-vf") + 1])

    def test_social_copies_are_compatible_h264_from_the_gpu_too(self):
        result, (cmd,) = self._optimize("NVIDIA", social_compatible=True, info={"frameRate": 60.0})
        self.assertEqual(result["compatibility"], "social")
        self.assertEqual(self._encoder(cmd), "h264_nvenc")
        self.assertEqual(cmd[cmd.index("-profile:v") + 1], "high")
        self.assertEqual(cmd[cmd.index("-pix_fmt") + 1], "yuv420p")
        self.assertIn("fps=40", cmd[cmd.index("-vf") + 1])
        self.assertNotIn("-x264-params", cmd)


if __name__ == "__main__":
    unittest.main()
