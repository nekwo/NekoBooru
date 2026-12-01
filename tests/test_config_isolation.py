import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]


class ConfigPathsFollowTheEnvironmentTests(unittest.TestCase):
    """settings' runtime folders must track NEKO_* after the first import.

    Under `unittest discover` the whole suite shares one process, so whichever
    test imports app.config first would otherwise fix config_file for every
    later test class - and a test that imported it with no NEKO_* set pointed
    the suite at the owner's real config/settings.json.
    """

    @classmethod
    def setUpClass(cls):
        cls.first = tempfile.TemporaryDirectory()
        cls._previous_env = {key: os.environ.get(key) for key in cls._keys()}
        os.environ.update(cls._env(Path(cls.first.name)))
        sys.path.insert(0, str(REPO_ROOT / "backend"))
        from app.config import settings

        cls.settings = settings

    @classmethod
    def tearDownClass(cls):
        sys.path.pop(0)
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.first.cleanup()

    @staticmethod
    def _keys():
        return ["NEKO_CONFIG_DIR", "NEKO_CONFIG_FILE", "NEKO_LOGS_DIR", "NEKO_MODELS_DIR", "NEKO_RUNTIMES_DIR", "NEKO_AI_VENV"]

    @staticmethod
    def _env(root: Path) -> dict:
        return {
            "NEKO_CONFIG_DIR": str(root / "config"),
            "NEKO_CONFIG_FILE": str(root / "config" / "settings.json"),
            "NEKO_LOGS_DIR": str(root / "logs"),
            "NEKO_MODELS_DIR": str(root / "models"),
            "NEKO_RUNTIMES_DIR": str(root / "runtimes"),
            "NEKO_AI_VENV": str(root / "runtimes" / "python-ai"),
        }

    def test_paths_follow_a_later_environment_change(self):
        with tempfile.TemporaryDirectory() as second:
            root = Path(second).resolve()
            with patch.dict(os.environ, self._env(root)):
                self.assertEqual(self.settings.config_file, root / "config" / "settings.json")
                self.assertEqual(self.settings.config_dir, root / "config")
                self.assertEqual(self.settings.logs_dir, root / "logs")
                self.assertEqual(self.settings.models_dir, root / "models")
                self.assertEqual(self.settings.runtimes_dir, root / "runtimes")
                self.assertEqual(self.settings.ai_venv_dir, root / "runtimes" / "python-ai")

    def test_config_dir_alone_moves_the_settings_file(self):
        with tempfile.TemporaryDirectory() as second:
            root = Path(second).resolve()
            env = {key: value for key, value in os.environ.items() if key != "NEKO_CONFIG_FILE"}
            env["NEKO_CONFIG_DIR"] = str(root)
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(self.settings.config_file, root / "settings.json")

    def test_a_pinned_settings_file_wins_until_cleared(self):
        with tempfile.TemporaryDirectory() as second:
            pinned = Path(second) / "pinned.json"
            self.settings.config_file = pinned
            try:
                self.assertEqual(self.settings.config_file, pinned)
            finally:
                self.settings.config_file = None
            self.assertEqual(self.settings.config_file, Path(os.environ["NEKO_CONFIG_FILE"]).resolve())

    def test_the_suite_never_points_at_the_real_config(self):
        self.assertNotEqual(self.settings.config_file, (REPO_ROOT / "config" / "settings.json").resolve())


if __name__ == "__main__":
    unittest.main()
