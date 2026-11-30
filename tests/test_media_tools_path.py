import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class PreferUnshimmedMediaToolsTests(unittest.TestCase):
    # Importing app.* fixes settings.config_file for the whole process, so it must
    # happen here, after the NEKO_* paths point at a temp folder - never at module
    # import time, where it would bind every later test class to the real config.
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls._env = {
            "NEKO_CONFIG_DIR": str(root / "config"),
            "NEKO_CONFIG_FILE": str(root / "config" / "settings.json"),
            "NEKO_DATA_DIR": str(root / "data"),
            "NEKO_LOGS_DIR": str(root / "logs"),
            "NEKO_CACHE_DIR": str(root / "cache"),
        }
        cls._previous_env = {key: os.environ.get(key) for key in cls._env}
        os.environ.update(cls._env)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from app.services import media

        cls.media = media

    @classmethod
    def tearDownClass(cls):
        sys.path.pop(0)
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.tmp.cleanup()

    def _tree(self, root: Path) -> tuple[Path, Path]:
        shim = root / "chocolatey" / "bin"
        real = root / "chocolatey" / "lib" / "ffmpeg" / "tools" / "ffmpeg" / "bin"
        for folder in (shim, real):
            folder.mkdir(parents=True)
            (folder / "ffmpeg.exe").write_bytes(b"")
            (folder / "ffprobe.exe").write_bytes(b"")
        return shim, real

    def test_puts_the_real_binary_ahead_of_a_chocolatey_shim(self):
        media = self.media
        with tempfile.TemporaryDirectory() as tmp:
            shim, real = self._tree(Path(tmp))
            with patch.object(media.sys, "platform", "win32"), \
                 patch.object(media.shutil, "which", return_value=str(shim / "ffmpeg.exe")), \
                 patch.dict(os.environ, {"PATH": str(shim)}):
                self.assertEqual(media.prefer_unshimmed_media_tools(), real.resolve())
                self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], str(real.resolve()))

    def test_leaves_a_plain_install_alone(self):
        media = self.media
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "ffmpeg" / "bin"
            plain.mkdir(parents=True)
            with patch.object(media.sys, "platform", "win32"), \
                 patch.object(media.shutil, "which", return_value=str(plain / "ffmpeg.exe")), \
                 patch.dict(os.environ, {"PATH": str(plain)}):
                self.assertIsNone(media.prefer_unshimmed_media_tools())
                self.assertEqual(os.environ["PATH"], str(plain))

    def test_does_nothing_off_windows(self):
        with patch.object(self.media.sys, "platform", "linux"):
            self.assertIsNone(self.media.prefer_unshimmed_media_tools())


if __name__ == "__main__":
    unittest.main()
