import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

import auto_tag_support as support


class ServerOperationTests(support.AutoTagApiTestCase):
    """What the one who runs the server, and the machines that watch it, rely on."""

    def test_readiness_follows_the_database(self):
        from app.core import settings

        self.assertEqual(self.client.get("/api/health/ready").status_code, 200)
        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute("ALTER TABLE users RENAME TO users_away")
            broken = self.client.get("/api/health/ready")
            alive = self.client.get("/api/health")
            database.execute("ALTER TABLE users_away RENAME TO users")
        self.assertEqual((broken.status_code, alive.status_code), (503, 200), broken.text)
        self.assertEqual(self.client.get("/api/health/ready").status_code, 200)


if __name__ == "__main__":
    unittest.main()
