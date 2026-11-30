import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.services import media  # noqa: E402


class PreferUnshimmedMediaToolsTests(unittest.TestCase):
    def _tree(self, root: Path) -> tuple[Path, Path]:
        shim = root / "chocolatey" / "bin"
        real = root / "chocolatey" / "lib" / "ffmpeg" / "tools" / "ffmpeg" / "bin"
        for folder in (shim, real):
            folder.mkdir(parents=True)
            (folder / "ffmpeg.exe").write_bytes(b"")
            (folder / "ffprobe.exe").write_bytes(b"")
        return shim, real

    def test_puts_the_real_binary_ahead_of_a_chocolatey_shim(self):
        with tempfile.TemporaryDirectory() as tmp:
            shim, real = self._tree(Path(tmp))
            with patch.object(media.sys, "platform", "win32"), \
                 patch.object(media.shutil, "which", return_value=str(shim / "ffmpeg.exe")), \
                 patch.dict(os.environ, {"PATH": str(shim)}):
                self.assertEqual(media.prefer_unshimmed_media_tools(), real.resolve())
                self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], str(real.resolve()))

    def test_leaves_a_plain_install_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "ffmpeg" / "bin"
            plain.mkdir(parents=True)
            with patch.object(media.sys, "platform", "win32"), \
                 patch.object(media.shutil, "which", return_value=str(plain / "ffmpeg.exe")), \
                 patch.dict(os.environ, {"PATH": str(plain)}):
                self.assertIsNone(media.prefer_unshimmed_media_tools())
                self.assertEqual(os.environ["PATH"], str(plain))

    def test_does_nothing_off_windows(self):
        with patch.object(media.sys, "platform", "linux"):
            self.assertIsNone(media.prefer_unshimmed_media_tools())


if __name__ == "__main__":
    unittest.main()
