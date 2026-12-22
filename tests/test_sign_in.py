"""Who gets in: the first account of a new server, and signing in against guessing."""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ADMIN = {"username": "admin", "password": "correct horse battery staple"}


class ServerTestCase(unittest.TestCase):
    """A throwaway server without accounts."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        folders = {f"NEKO_{name}_DIR": str(root / name.lower())
                   for name in ("CONFIG", "DATA", "LOGS", "MODELS", "RUNTIMES", "CACHE")}
        environment = patch.dict(os.environ, {**folders, "NEKO_CONFIG_FILE": str(root / "config" / "settings.json")})
        environment.start()
        cls.addClassCleanup(environment.stop)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

        from app import core
        from app.core.database import reset_engine_for_tests
        from app.main import app
        from fastapi.testclient import TestClient

        reset_engine_for_tests()
        cls.addClassCleanup(lambda: asyncio.run(core.get_engine().dispose()))
        cls.settings = core.settings
        cls.server = cls.enterClassContext(TestClient(app))

    def visitor(self, address: str = "testclient", **headers: str):
        """Someone else's browser: no cookies yet, at an address of its own."""
        from fastapi.testclient import TestClient

        # Shares the running server's event loop, as every visitor of a real one does.
        visitor = TestClient(self.server.app, client=(address, 50000), headers=headers)
        visitor.portal = self.server.portal
        return visitor


class FirstAccountTests(ServerTestCase):
    def setUp(self):
        from app.core import async_session
        from app.models import User
        from sqlalchemy import delete

        async def forget_everyone():
            async with async_session() as db:
                await db.execute(delete(User))
                await db.commit()

        self.server.portal.call(forget_everyone)

    def test_two_people_at_once_do_not_both_become_the_admin(self):
        def claim(name):
            return self.visitor().post("/api/auth/bootstrap-admin", json={**ADMIN, "username": name}).status_code

        with ThreadPoolExecutor(2) as both:
            self.assertEqual(sorted(both.map(claim, ("one", "two"))), [200, 409])


class SignInTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert cls.server.post("/api/auth/bootstrap-admin", json=ADMIN).status_code == 200

    def test_everyone_else_is_answered_while_a_password_is_checked(self):
        checking, answered = threading.Event(), threading.Event()

        def slow_check(_raw, _stored):
            checking.set()
            return answered.wait(10)

        with patch("app.accounts.passwords.verify_password", slow_check), ThreadPoolExecutor(1) as elsewhere:
            sign_in = elsewhere.submit(self.visitor().post, "/api/auth/login", json=ADMIN)
            self.assertTrue(checking.wait(10))
            self.assertEqual(self.server.get("/api/auth/me").status_code, 200)
            self.assertFalse(sign_in.done())
            answered.set()
            self.assertEqual(sign_in.result().status_code, 200)

    def test_a_name_nobody_has_takes_the_same_work_as_a_wrong_password(self):
        import hashlib

        work = {}
        for name in ("admin", "nobody"):
            with patch("hashlib.pbkdf2_hmac", side_effect=hashlib.pbkdf2_hmac) as hashed:
                refused = self.visitor().post("/api/auth/login", json={"username": name, "password": "wrong"})
            work[name] = (refused.status_code, refused.json(), [call.args[3] for call in hashed.call_args_list])
        self.assertEqual(work["admin"][0], 401)
        self.assertEqual(work["nobody"], work["admin"])


if __name__ == "__main__":
    unittest.main()
