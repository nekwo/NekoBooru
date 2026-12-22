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
        self.assertEqual(len(rows), 1)
        self.assertNotEqual(rows[0][1], "unfinished")
        self.assertTrue(any(path.stem.startswith(rows[0][0]) or rows[0][0] in path.name for path in (new_dir / "posts").rglob("*")), post)

        # A folder with something in it is somebody's: refused and left alone.
        refused = self.client.put("/api/settings/data-dir", json={**ask, "migrate": True})
        self.assertEqual(refused.status_code, 400, refused.text)
        self.assertTrue((new_dir / "nekobooru.db").exists())


if __name__ == "__main__":
    unittest.main()
