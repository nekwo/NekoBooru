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

    def test_a_start_that_changes_the_tables_copies_the_database_first(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {f"NEKO_{name}_DIR": folder for name in ("DATA", "CONFIG", "LOGS", "MODELS", "RUNTIMES", "CACHE")}
            with patch.dict(os.environ, {**env, "NEKO_CONFIG_FILE": str(Path(folder) / "settings.json")}):
                asyncio.run(self._start_after_updates(Path(folder)))

    async def _start_after_updates(self, folder: Path):
        from app.core.database import reset_engine_for_tests
        from app.startup import init_db

        file, backups = folder / "nekobooru.db", folder / "backups"

        async def start():
            engine = reset_engine_for_tests()
            try:
                await init_db()
            finally:
                await engine.dispose()

        def columns(database: Path) -> set[str]:
            with closing(sqlite3.connect(database)) as opened:
                return {row[1] for row in opened.execute("PRAGMA table_info(tags)")}

        def make_it_older():
            with closing(sqlite3.connect(file)) as database:
                database.execute("ALTER TABLE tags DROP COLUMN e621_name")

        await start()  # a new database
        await start()  # nothing new
        self.assertFalse(backups.exists())

        make_it_older()
        backups.write_text("in the way")  # no copy can be made
        with self.assertRaisesRegex(RuntimeError, "The database was not changed"):
            await start()
        self.assertNotIn("e621_name", columns(file))
        backups.unlink()

        for _ in range(5):
            await start()
            make_it_older()
        copies = list(backups.iterdir())
        self.assertEqual(len(copies), 3)  # the last few, not one for every update there ever was
        for copy in copies:
            self.assertNotIn("e621_name", columns(copy))

    def test_a_copy_made_while_the_previous_version_runs_is_used_only_if_nothing_was_written_since(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {f"NEKO_{name}_DIR": folder for name in ("DATA", "CONFIG", "LOGS", "MODELS", "RUNTIMES", "CACHE")}
            with patch.dict(os.environ, {**env, "NEKO_CONFIG_FILE": str(Path(folder) / "settings.json")}):
                self._restart_after_updates(Path(folder))

    def _restart_after_updates(self, folder: Path):
        from app.core import get_engine
        from app.core.database import reset_engine_for_tests
        from app.startup import init_db, prepare_ahead

        file, backups = folder / "nekobooru.db", folder / "backups"

        async def start():
            try:
                await init_db()
            finally:
                await get_engine().dispose()

        reset_engine_for_tests()
        prepare_ahead()
        self.assertFalse(file.exists())
        asyncio.run(start())
        with closing(sqlite3.connect(file, isolation_level=None)) as previous:  # the version that still runs
            for written_since in (False, True):
                with self.subTest(written_since=written_since):
                    previous.execute("ALTER TABLE tags DROP COLUMN e621_name")
                    earlier = set(backups.glob("*"))
                    prepare_ahead()
                    ahead = set(backups.glob("*")) - earlier
                    self.assertEqual({path.suffix for path in ahead}, {".part"})  # no backup yet
                    if written_since:
                        previous.execute("INSERT INTO tags (name) VALUES ('the_last_one')")
                    asyncio.run(start())
                    (copy,) = set(backups.glob("*")) - earlier
                    self.assertEqual({copy.stem} == {path.stem for path in ahead}, not written_since)
                    with closing(sqlite3.connect(copy)) as opened:
                        self.assertNotIn("e621_name", {row[1] for row in opened.execute("PRAGMA table_info(tags)")})
                        self.assertEqual(opened.execute("SELECT COUNT(*) FROM tags").fetchone(), (int(written_since),))

            previous.execute("ALTER TABLE tags DROP COLUMN e621_name")
            with patch("app.core.backup.backups_dir", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(RuntimeError, "The database was not changed"):
                    prepare_ahead()  # so the previous version goes on

    def test_an_upgraded_library_may_have_a_file_another_one_has(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {f"NEKO_{name}_DIR": folder for name in ("DATA", "CONFIG", "LOGS", "MODELS", "RUNTIMES", "CACHE")}
            with patch.dict(os.environ, {**env, "NEKO_CONFIG_FILE": str(Path(folder) / "settings.json")}):
                asyncio.run(self._upgrade_posts(Path(folder) / "library.db"))

    async def _upgrade_posts(self, file: Path):
        from sqlalchemy.ext.asyncio import create_async_engine

        from app.models import create_schema

        # Before accounts, when a file was unique on the whole server.
        with closing(sqlite3.connect(file)) as old:
            old.executescript("""
                CREATE TABLE posts (id INTEGER PRIMARY KEY, sha256 VARCHAR(64) NOT NULL, filename VARCHAR(255) NOT NULL,
                    extension VARCHAR(10) NOT NULL, file_size INTEGER NOT NULL, width INTEGER, height INTEGER, duration FLOAT,
                    safety VARCHAR(10), source TEXT, created_at DATETIME, updated_at DATETIME);
                CREATE UNIQUE INDEX ix_posts_sha256 ON posts(sha256);
                CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(64) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL,
                    is_admin BOOLEAN NOT NULL, is_active BOOLEAN NOT NULL, created_at DATETIME, updated_at DATETIME);
                INSERT INTO users (id, username, password_hash, is_admin, is_active) VALUES (1, 'a', '', 1, 1), (2, 'b', '', 0, 1);
                INSERT INTO posts (id, sha256, filename, extension, file_size) VALUES (1, 'aa', 'a.png', '.png', 1);
            """)
        engine = create_async_engine(f"sqlite+aiosqlite:///{file}")
        try:
            with patch("app.models.schema.get_engine", return_value=engine):
                await create_schema()
                await create_schema()
        finally:
            await engine.dispose()
        add = "INSERT INTO posts (sha256, owner_id, filename, extension, file_size) VALUES ('aa', ?, 'a.png', '.png', 1)"
        with closing(sqlite3.connect(file)) as upgraded:
            upgraded.execute("UPDATE posts SET owner_id = 1")
            # Whoever was here before may do what they always could.
            may = "can_browse_boorus, can_download_links, can_use_ai"
            self.assertEqual(upgraded.execute(f"SELECT {may} FROM users").fetchall(), [(1, 1, 1)] * 2)
            upgraded.execute(add, (2,))
            with self.assertRaises(sqlite3.IntegrityError):
                upgraded.execute(add, (1,))
            self.assertEqual(upgraded.execute("SELECT COUNT(*) FROM posts WHERE sha256 = 'aa'").fetchone(), (2,))


if __name__ == "__main__":
    unittest.main()
