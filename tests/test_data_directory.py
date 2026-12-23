import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

import auto_tag_support as support


class DataDirectoryApiTests(support.AutoTagApiTestCase):
    """Moving the library to another folder while the server is in use."""

    def test_the_copied_library_is_whole_although_a_write_is_under_way(self):
        from app.core import settings

        post = self._upload_image_post(tags=["moved_along"])
        new_dir = Path(self.tmp.name) / "moved"
        ask = {"data_dir": str(new_dir), "migrate": False}
        self.assertTrue(self.client.put("/api/settings/data-dir", json=ask).json()["needs_migration"])
        self.assertFalse(new_dir.exists())

        with closing(sqlite3.connect(settings.database_path, isolation_level=None)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("UPDATE posts SET source = 'unfinished'")
            moved = self.client.put("/api/settings/data-dir", json={**ask, "migrate": True})
            writer.execute("ROLLBACK")
        self.assertEqual(moved.status_code, 200, moved.text)
        with closing(sqlite3.connect(new_dir / "nekobooru.db")) as copy:
            rows = copy.execute("SELECT sha256, source FROM posts").fetchall()
            log = copy.execute("SELECT admin_name, action, about FROM admin_actions").fetchall()
        self.assertEqual(log, [("test-admin", "data_folder_moved", str(new_dir.resolve()))])
        self.assertEqual(len(rows), 1)
        self.assertNotEqual(rows[0][1], "unfinished")
        self.assertTrue(any(path.stem.startswith(rows[0][0]) or rows[0][0] in path.name for path in (new_dir / "posts").rglob("*")), post)

        # A folder with something in it is somebody's: refused and left alone.
        refused = self.client.put("/api/settings/data-dir", json={**ask, "migrate": True})
        self.assertEqual(refused.status_code, 400, refused.text)
        self.assertTrue((new_dir / "nekobooru.db").exists())

    def test_until_the_restart_everything_stays_in_the_old_folder(self):
        """The folder is chosen in the settings file here, as in the installed app."""
        import os
        from unittest.mock import patch

        from app.core import SettingsManager, settings
        from app.system.restart import clear_restart_handler, register_restart_handler

        old_dir, new_dir = settings.data_dir, Path(self.tmp.name) / "chosen"
        SettingsManager(settings.config_file).set_data_dir(str(old_dir))
        restarts = []
        register_restart_handler(lambda arguments: None, lambda: restarts.append(1))
        self.addCleanup(clear_restart_handler)
        with patch.dict(os.environ):
            del os.environ["NEKO_DATA_DIR"]
            self.assertEqual(settings.data_dir, old_dir)
            moved = self.client.put("/api/settings/data-dir", json={"data_dir": str(new_dir), "migrate": True})
            self.assertEqual(moved.status_code, 200, moved.text)
            self.assertEqual((moved.json()["restarting"], len(restarts)), (True, 1))
            # The open database is still the old one, so files have to go beside it.
            self.assertEqual(settings.posts_dir, old_dir / "posts")
        self.assertEqual(SettingsManager(settings.config_file).get_data_dir(), str(new_dir))


if __name__ == "__main__":
    unittest.main()
