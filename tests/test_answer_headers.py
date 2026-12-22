import base64
import hashlib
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

    def test_only_the_web_apps_own_scripts_run_and_nobody_frames_it(self):
        from app.core import settings

        page = self.client.get("/post/1")
        rules = dict(rule.split(" ", 1) for rule in page.headers["content-security-policy"].split("; "))
        inline = re.findall(r"<script>(.*?)</script>", page.text.replace("\r\n", "\n"), re.DOTALL)
        hashes = [f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'" for script in inline]
        self.assertEqual(rules["script-src"], " ".join(["'self'", *hashes]))
        self.assertEqual(rules["frame-ancestors"], "'none'")
        # A browser puts the headers of this answer on the page it kept.
        kept = self.client.get("/post/1", headers={"If-None-Match": page.headers["etag"]})
        self.assertEqual(kept.status_code, 304)
        self.assertEqual(kept.headers["content-security-policy"], page.headers["content-security-policy"])

        post = self._upload_image_post(tags=["only_a_picture"])
        for path in ("/", "/favicon.svg", "/api/posts", "/api/no-such-thing", post["contentUrl"], post["thumbUrl"]):
            with self.subTest(path):
                headers = self.client.get(path).headers
                self.assertEqual(headers["x-content-type-options"], "nosniff")
                self.assertIn("frame-ancestors 'none'", headers["content-security-policy"])
                self.assertNotIn("strict-transport-security", headers)
                if path != "/":  # an uploaded file among them: never a page that runs something
                    self.assertTrue(headers["content-security-policy"].startswith("default-src 'none'"))
                    self.assertNotIn("script-src", headers["content-security-policy"])
        with patch.object(settings, "https_only", True):
            self.assertIn("max-age=", self.client.get("/").headers["strict-transport-security"])

    def test_the_api_describes_itself_to_nobody_unless_asked_to(self):
        for path in ("/openapi.json", "/docs", "/redoc"):
            answer = self.client.get(path)
            # The web app's page, as at any address the server does not know.
            self.assertNotIn("openapi", answer.text.lower(), path)

    def test_with_an_origin_secret_only_the_cdn_is_answered(self):
        from pydantic import SecretStr

        from app.core import settings

        with patch.object(settings, "origin_secret", SecretStr("known to the CDN")):
            for path in ("/", "/api/auth/status", "/api/posts"):
                self.assertEqual(self.client.get(path).status_code, 403, path)
                wrong = self.client.get(path, headers={"X-Origin-Secret": "known to the CD"})
                self.assertEqual(wrong.status_code, 403, path)
                right = self.client.get(path, headers={"X-Origin-Secret": "known to the CDN"})
                self.assertEqual(right.status_code, 200, path)
            self.assertEqual(self.client.get("/api/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
