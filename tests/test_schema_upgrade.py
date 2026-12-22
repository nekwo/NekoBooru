import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


class SchemaUpgradeTests(unittest.TestCase):
    """Starting a newer version on the database an older one left."""

    def test_an_upgrade_that_is_cut_off_keeps_every_tag(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {f"NEKO_{name}_DIR": folder for name in ("DATA", "CONFIG", "LOGS", "MODELS", "RUNTIMES", "CACHE")}
            with patch.dict(os.environ, {**env, "NEKO_CONFIG_FILE": str(Path(folder) / "settings.json")}):
                asyncio.run(self._upgrade_twice(Path(folder) / "library.db"))

    async def _upgrade_twice(self, file: Path):
        from sqlalchemy.ext.asyncio import create_async_engine

        from app.models import create_schema

        # Before accounts: tags had no owner.
        with closing(sqlite3.connect(file)) as old:
            old.executescript("""
                CREATE TABLE tag_categories (id INTEGER PRIMARY KEY, name VARCHAR(50) UNIQUE, color VARCHAR(7), "order" INTEGER);
                CREATE TABLE tags (id INTEGER PRIMARY KEY, name VARCHAR(255) NOT NULL,
                    category_id INTEGER REFERENCES tag_categories(id), usage_count INTEGER, created_at DATETIME);
                CREATE UNIQUE INDEX ix_tags_name ON tags(name);
                CREATE TABLE tag_aliases (id INTEGER PRIMARY KEY, alias_name VARCHAR(255) UNIQUE, target_id INTEGER REFERENCES tags(id));
                INSERT INTO tag_categories VALUES (1, 'general', NULL, 0);
                INSERT INTO tags VALUES (1, 'kept', 1, 0, NULL), (2, 'also_kept', 1, 0, NULL);
            """)
        engine = create_async_engine(f"sqlite+aiosqlite:///{file}")
        try:
            with patch("app.models.schema.get_engine", return_value=engine):
                for step in ("_repoint_stale_tag_references", "_make_favorites_per_user"):
                    with patch(f"app.models.schema.{step}", side_effect=OSError("cut off")), self.assertRaises(OSError):
                        await create_schema()
                await create_schema()
        finally:
            await engine.dispose()
        with closing(sqlite3.connect(file)) as upgraded:
            names = [name for (name,) in upgraded.execute("SELECT name FROM tags ORDER BY id")]
        self.assertEqual(names, ["kept", "also_kept"])


if __name__ == "__main__":
    unittest.main()
