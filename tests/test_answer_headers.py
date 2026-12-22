import re
import unittest
from unittest.mock import patch

import auto_tag_support as support


class AnswerHeadersTests(support.AutoTagApiTestCase):
    """What a browser, a proxy or a CDN is told with every answer."""

    def test_nothing_between_the_server_and_a_browser_keeps_an_api_answer(self):
        from fastapi.testclient import TestClient

        app = self.client.app
        reads = {
            route.path for route in app.routes
            if route.path.startswith("/api/") and "{" not in route.path and "GET" in (getattr(route, "methods", None) or ())
        }
        self.assertGreater(len(reads), 30)
        stranger = TestClient(app)
        for path in sorted(reads | {"/api/posts/999999", "/api/no-such-thing"}):
            with self.subTest(path):
                self.assertEqual(stranger.get(path).headers.get("cache-control"), "private, no-store")
        for path in ("/api/auth/me", "/api/posts", "/api/posts/999999", "/api/tags", "/api/settings", "/api/no-such-thing"):
            with self.subTest(path, signed_in=True):
                self.assertEqual(self.client.get(path).headers.get("cache-control"), "private, no-store")
        with patch("app.library.routes.pools.select", side_effect=RuntimeError("broken")):
            crashed = TestClient(app, raise_server_exceptions=False, cookies=self.client.cookies).get("/api/pools")
        self.assertEqual((crashed.status_code, crashed.headers.get("cache-control")), (500, "private, no-store"))

        post = self._upload_image_post(tags=["kept_by_the_browser"])
        for url in (post["contentUrl"], post["thumbUrl"]):
            self.assertIn("immutable", self.client.get(url).headers["cache-control"])


if __name__ == "__main__":
    unittest.main()
