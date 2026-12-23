"""Whether other people use this server: what an admin is told and may choose."""
from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

from test_sign_in import ADMIN, ServerTestCase


class HostingSwitchTests(ServerTestCase):
    def setUp(self):
        self.server.post("/api/auth/login", json=ADMIN)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert cls.server.post("/api/auth/bootstrap-admin", json=ADMIN).status_code == 200

    def choose(self, for_others: bool):
        return self.server.put("/api/admin/hosting", json={"forOthers": for_others})

    def test_it_is_on_by_itself_while_something_for_others_is_in_use(self):
        def hosting():
            told = self.server.get("/api/admin/hosting").json()
            self.assertEqual(self.server.get("/api/auth/me").json()["forOthers"], told["forOthers"])
            return told

        nobody = {"forOthers": False, "inUse": []}
        self.assertEqual(hosting(), nobody)
        for what, path, on, off in (
            ("signUp", "/api/admin/sign-up", {"mode": "code"}, {"mode": "off"}),
            ("terms", "/api/admin/terms", {"enabled": True, "text": "Be kind."}, {"enabled": False, "text": ""}),
            ("serverLibrary", "/api/admin/server-library", {"name": "admin"}, {"name": None}),
            ("publishing", "/api/admin/publishing", {"enabled": True}, {"enabled": False}),
            ("invites", "/api/admin/invites", {"enabled": True}, {"enabled": False}),
            ("booruList", "/api/admin/directory", {"taking": True}, {"taking": False}),
        ):
            with self.subTest(what):
                self.assertEqual(self.server.put(path, json=on).status_code, 200)
                self.assertEqual(hosting(), {"forOthers": True, "inUse": [what]})
                refused = self.choose(False)
                self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (400, "hosting_in_use"))
                self.server.put(path, json=off)
                self.assertEqual(hosting(), nobody)

        self.assertEqual(self.choose(True).json(), {"forOthers": True, "inUse": []})
        self.assertEqual(self.choose(False).json(), nobody)
        actions = [entry["action"] for entry in self.server.get("/api/admin/log").json()["entries"][:2]]
        self.assertEqual(actions, ["for_others_off", "for_others_on"])

        with patch("app.accounts.passwords._PBKDF2_ITERATIONS", 1):
            guest = {"username": "guest", "password": "a long password"}
            guest_id = self.server.post("/api/auth/users", json=guest).json()["id"]
        self.assertEqual(hosting(), {"forOthers": True, "inUse": ["accounts"]})
        visitor = self.visitor()
        visitor.post("/api/auth/login", json=guest)
        self.assertEqual(visitor.put("/api/admin/hosting", json={"forOthers": True}).status_code, 403)
        self.server.patch(f"/api/auth/users/{guest_id}", json={"isActive": False})
        self.assertEqual(hosting(), nobody)

    def test_work_for_others_starts_and_ends_without_a_restart(self):
        from app.accounts import run_for_others

        async def work():
            running.append(1)
            try:
                await asyncio.Event().wait()
            finally:
                running.pop()

        async def becomes(expected):
            for _ in range(500):
                if len(running) == expected:
                    return True
                await asyncio.sleep(0.01)

        running: list[int] = []
        with patch("app.accounts.hosting._LOOK_EVERY", 0.01), patch("app.accounts.hosting._GO_ON_FOR", 0):
            loop = self.server.portal.start_task_soon(run_for_others, work)
            for for_others in (True, False, True):
                self.choose(for_others)
                self.assertTrue(self.server.portal.call(becomes, int(for_others)))
            loop.cancel()
            self.assertTrue(self.server.portal.call(becomes, 0))
        self.choose(False)


if __name__ == "__main__":
    unittest.main()
