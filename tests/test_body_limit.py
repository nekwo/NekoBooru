"""How much one request may bring: a stranger cannot fill the memory, and nothing the clients send is cut off."""
from __future__ import annotations

import unittest

from test_sign_in import ADMIN, ServerTestCase

MB = 1024 * 1024


class BodyLimitTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert cls.server.post("/api/auth/bootstrap-admin", json=ADMIN).status_code == 200

    def claims(self, who, method: str, path: str, size: int):
        """The answer to a request that says it brings so much, and has not yet."""
        return who.request(method, path, content=b"{", headers={"Content-Length": str(size)})

    def test_too_large_a_body_is_refused_whether_or_not_it_says_how_large_it_is(self):
        def in_chunks(size):
            yield b"[" * size

        for who in (self.visitor(), self.server):
            for path in ("/api/auth/login", "/api/posts", "/api/sync/push", "/api/no-such-thing"):
                refused = self.claims(who, "POST", path, 200 * MB)
                self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (413, "body_too_large"), path)
                self.assertIn("nosniff", refused.headers["x-content-type-options"])
            refused = who.post("/api/auth/login", content=in_chunks(3 * MB))
            self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (413, "body_too_large"))

    def test_a_stranger_sends_no_more_than_a_form(self):
        stranger = self.visitor(Authorization="Bearer made-up")
        for path in ("/api/auth/login", "/api/posts/bulk-delete", "/api/sync/push"):
            self.assertEqual(self.claims(stranger, "POST", path, MB).status_code, 401, path)
            self.assertEqual(stranger.post(path, content=(b"[" * MB for _ in range(1))).status_code, 401, path)

    def test_files_are_not_limited_here_but_only_taken_from_who_may_send_them(self):
        for method, path in (
            ("POST", "/api/uploads"),
            ("PUT", "/api/uploads/pieces/some-upload?offset=0"),
            ("PUT", "/api/upload-jobs/some-job/content"),
            ("POST", "/api/auto-tags/infer"),
        ):
            with self.subTest(path):
                self.assertIn(self.claims(self.visitor(), method, path, 200 * MB).status_code, (401, 403))
                self.assertNotIn("body_too_large", self.claims(self.server, method, path, 200 * MB).text)
        begun = self.server.post("/api/uploads/pieces", json={"name": "a.mp4", "size": 9 * MB}).json()
        sent = self.server.put(f"/api/uploads/pieces/{begun['id']}?offset=0", content=b"\0" * (9 * MB))
        self.assertEqual(sent.json(), {"received": 9 * MB})

    def test_lists_of_100_000_posts_fit_into_one_request(self):
        everything = range(1_000_000, 1_100_000)
        pool = {"type": "pool", "op": "delete", "uuid": "all-of-it", "postSha256s": [f"{n:064x}" for n in everything]}
        self.assertEqual(self.server.post("/api/sync/push", json={"changes": [pool]}).status_code, 200)
        # Refused for want of a server library, which is said once the list has been read.
        moved = self.server.post("/api/posts/to-server-library", json={"postIds": list(everything)})
        self.assertEqual((moved.status_code, moved.json()["detail"]["code"]), (403, "server_library_closed"))


if __name__ == "__main__":
    unittest.main()
