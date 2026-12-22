"""Pictures through a CDN: links instead of a sign-in, and clearing what is deleted."""
import asyncio
import json
import time
import unittest
from unittest.mock import patch

import httpx

from media_files import picture
from server_library_support import ServerLibraryTestCase

CDN = "https://pictures.example.com"
ZONE = "0123456789abcdef" * 2


class ImageCdnTests(ServerLibraryTestCase):
    def setUp(self):
        super().setUp()
        self.visitor = type(self.client)(self.client.app)  # signed in nowhere, as the CDN is
        self.visitor.portal = self.client.portal
        self._set(True)
        self.addCleanup(self._set, False)

    def _set(self, enabled, address=CDN, **more):
        saved = self.client.put("/api/admin/image-cdn", json={"enabled": enabled, "address": address, "linkHours": 6, **more})
        self.assertEqual(saved.status_code, 200, saved.text)
        return saved.json()

    def _open(self, link, **headers):
        self.assertTrue(link.startswith(f"{CDN}/api/media/cdn/"), link)
        return self.visitor.get(link.removeprefix(CDN), headers=headers)

    def _listed(self, person, post):
        return next(entry for entry in person.get("/api/posts").json()["results"] if entry["id"] == post["id"])

    def test_everybody_gets_the_same_links_and_they_need_no_sign_in(self):
        content = picture((200, 1, 1))
        post = self._added(self.gallery, content)
        shown = self._listed(self.ann, post)
        for links in (self._listed(self.ben, post), self.gallery.get(f"/api/posts/{post['id']}").json()):
            self.assertEqual((links["contentUrl"], links["thumbUrl"]), (shown["contentUrl"], shown["thumbUrl"]))
        # As a page on this machine asks, which the API lets in by name: the CDN keeps this answer for every page.
        answer = self._open(shown["contentUrl"], origin="http://localhost:8772")
        self.assertEqual((answer.status_code, answer.content, answer.headers["content-type"]), (200, content, "image/png"))
        self.assertEqual(answer.headers["access-control-allow-origin"], "*")
        self.assertFalse({"vary", "set-cookie", "access-control-allow-credentials"} & set(answer.headers))
        self.assertEqual(self._open(shown["contentUrl"], range="bytes=1-3").content, content[1:4])
        self.assertEqual(self._open(shown["thumbUrl"]).headers["content-type"], "image/jpeg")

        # Sync clients keep what they are told, and links do not last.
        (synced,) = [change["data"] for change in self.gallery.get("/api/sync/changes").json()["changes"]
                     if change["type"] == "post" and change["key"] == post["sha256"]]
        self._set(False)
        plain = self._listed(self.ann, post)
        self.assertEqual(plain["contentUrl"], f"/api/media/posts/{post['sha256'][:2]}/{post['sha256']}.png")
        self.assertEqual((synced["contentUrl"], synced["thumbUrl"]), (plain["contentUrl"], plain["thumbUrl"]))

    def test_a_link_lives_for_half_its_time_at_least_and_no_copy_outlives_it(self):
        post = self._added(self.gallery)
        start = int(time.time()) // (6 * 3600) * 6 * 3600
        for given in (start, start + 3 * 3600 - 1, start + 3 * 3600):
            with patch("app.library.image_cdn.time.time", return_value=given) as now:
                link = self._listed(self.ann, post)["contentUrl"]
                now.return_value = given + 3 * 3600
                kept = self._open(link)
                self.assertEqual(kept.status_code, 200)
                public, seconds = kept.headers["cache-control"].split(", max-age=")
                self.assertEqual(public, "public")
                now.return_value += int(seconds)
                self.assertLessEqual(now.return_value, given + 6 * 3600)
                self.assertEqual(self._open(link).status_code, 404)

    def test_only_an_unchanged_link_of_this_server_opens_a_file(self):
        post, other = self._added(self.gallery), self._added(self.gallery)
        links = self._listed(self.ann, post)
        link = links["contentUrl"]
        expires, signature = link.split("/")[-4:-2]
        refused = [
            link.replace(post["sha256"], other["sha256"]),
            link.replace("/posts/", "/thumbs/"),
            link.replace("/posts/", "/trial/"),
            link.replace(expires, str(int(expires) + 1)),
            link.replace(expires, "x"),
            link.replace(signature, ""),
            link.replace(signature, "%C3%A4"),
            link.replace(signature, signature[:-1]),
        ]
        for changed in refused:
            answer = self._open(changed)
            self.assertEqual((answer.status_code, "public" in answer.headers["cache-control"]), (404, False), changed)
        self.assertEqual(self._open(link).status_code, 200)

        self._set(False)
        self.assertEqual(self._open(link).status_code, 404)
        self._set(True)
        self.gallery.delete(f"/api/posts/{post['id']}")
        for gone in (link, links["thumbUrl"]):
            self.assertEqual(self._open(gone).status_code, 404)
        link = self._listed(self.ann, other)["contentUrl"]
        self.assertEqual(self.client.post("/api/admin/image-cdn/new-key").status_code, 200)
        self.assertEqual(self._open(link).status_code, 404)

    def test_what_needs_a_sign_in_is_never_for_shared_caches(self):
        post = self._added(self.gallery)
        name = f"{post['sha256'][:2]}/{post['sha256']}"
        for path in (f"/api/media/posts/{name}.png", f"/api/media/thumbs/{name}.jpg", "/api/posts", "/api/admin/image-cdn"):
            answer = self.client.get(path)
            self.assertEqual((answer.status_code, answer.headers["cache-control"].split(",")[0]), (200, "private"), path)
            self.assertNotIn("access-control-allow-origin", answer.headers)
            self.assertEqual(self.visitor.get(path).status_code, 401, path)

    def test_only_admins_set_it_and_nobody_reads_its_keys(self):
        for method, path in (("GET", ""), ("PUT", ""), ("POST", "/new-key"), ("POST", "/test")):
            self.assertEqual(self.ann.request(method, f"/api/admin/image-cdn{path}", json={"enabled": False}).status_code, 403)
        for address in ("http://pictures.example.com", "pictures.example.com", "https://a@b.example", "https://b.example/?x", ""):
            refused = self.client.put("/api/admin/image-cdn", json={"enabled": True, "address": address})
            self.assertEqual(refused.status_code, 422, address)
        self.assertEqual(
            self.client.put("/api/admin/image-cdn", json={"enabled": False, "cloudflareZone": "../../user"}).status_code, 422
        )
        self.assertTrue(self._set(True, cloudflareZone=ZONE, cloudflareToken="secret-token")["cloudflareTokenSet"])
        shown = self._set(True, cloudflareZone=ZONE)
        self.assertTrue(shown["cloudflareTokenSet"])

        from app.library import current_image_cdn

        for text in (str(shown), self.client.get("/api/admin/image-cdn").text, self.client.get("/api/admin/log").text):
            self.assertNotIn("secret-token", text)
            self.assertNotIn(current_image_cdn().key, text)
        self.assertFalse(self._set(True)["cloudflareTokenSet"])

    def _cloudflare(self, answers):
        """What it is told to clear; ``answers`` are its status codes, the last one from then on."""
        told = []

        def answer(request):
            assert request.headers["authorization"] == "Bearer secret-token"
            assert request.url.path == f"/client/v4/zones/{ZONE}/purge_cache"
            status = answers.pop(0) if len(answers) > 1 else answers[0]
            if status == 200:
                told.extend(json.loads(request.content)["tags"])
            return httpx.Response(status, json={"success": status == 200, "errors": [{"message": "Not now"}]})

        for name, value in (("_test_transport", httpx.MockTransport(answer)), ("_BETWEEN", 0), ("_WAITS", (0.01,))):
            patched = patch(f"app.library.cdn_clearing.{name}", value)
            patched.start()
            self.addCleanup(patched.stop)
        self._set(True, cloudflareZone=ZONE, cloudflareToken="secret-token")
        return told

    def _until(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)

    def test_what_goes_out_of_sight_is_cleared_and_tried_again(self):
        told = self._cloudflare([500, 200])
        deleted, removed, pushed, optimized = (self._added(self.gallery, picture((n, 9, 9), (300, 300))) for n in range(4))
        self.assertEqual(self._open(self._listed(self.ann, deleted)["contentUrl"]).headers["cache-tag"], f"nekobooru,{deleted['sha256']}")
        self.gallery.delete(f"/api/posts/{deleted['id']}")
        self.client.post(f"/api/admin/posts/{removed['id']}/remove", json={"block": True})
        self.gallery.post("/api/sync/push", json={"changes": [{"type": "post", "op": "delete", "sha256": pushed["sha256"]}]})
        smaller = self.gallery.post("/api/posts/bulk-optimize", json={"postIds": [optimized["id"]], "imageMaxDimension": 50}).json()
        self.assertEqual(smaller["optimized"], 1, smaller)
        gone = {post["sha256"] for post in (deleted, removed, pushed, optimized)}
        self._until(lambda: gone <= set(told))
        self.client.post("/api/admin/image-cdn/new-key")
        self._until(lambda: "nekobooru" in told)

    def test_a_restart_goes_on_with_what_could_not_be_cleared(self):
        from fastapi.testclient import TestClient

        answers = [403]
        told = self._cloudflare(answers)
        post = self._added(self.gallery)
        with patch("app.library.cdn_clearing._WAITS", (0.01, 0.01, 3600)):
            self.gallery.delete(f"/api/posts/{post['id']}")
            self._until(lambda: "image CDN" in self.client.get("/api/runtime/status").text)
            answers[0] = 200
            with patch("app.library.cdn_clearing._bell"), TestClient(self.client.app):
                self._until(lambda: told == [post["sha256"]])

    def test_the_admins_test_says_what_is_wrong(self):
        self._added(self.gallery)
        self._set(False)

        def cdn(change):
            async def answer(request):
                assert str(request.url).startswith(CDN)
                found = await asyncio.to_thread(
                    self.visitor.get, request.url.raw_path.decode(), headers={"origin": request.headers["origin"]}
                )
                given = {"status": found.status_code, "headers": dict(found.headers), "content": found.content}
                change(given)
                return httpx.Response(given["status"], headers=given["headers"], content=given["content"])

            return patch("app.core.public_fetch._test_transport", httpx.MockTransport(answer))

        def unreachable(_given):
            raise httpx.ConnectError("no such name")

        for change, ok, words in (
            (lambda given: None, True, "The CDN works"),
            (unreachable, False, "cannot be reached"),
            (lambda given: given.update(status=404), False, "does not know the picture"),
            (lambda given: given.update(status=403), False, "Refused (403)"),
            (lambda given: given.update(status=522), False, "could not fetch"),
            (lambda given: given.update(content=b"smaller"), False, "image optimisation"),
            (lambda given: given["headers"].pop("access-control-allow-origin"), False, "Access-Control-Allow-Origin"),
            (lambda given: given["headers"].update({"cache-control": "public, max-age=31536000"}), False, "Cache-Control"),
        ):
            with cdn(change):
                result = self.client.post("/api/admin/image-cdn/test").json()
            self.assertEqual((result["ok"], words in result["message"]), (ok, True), result)


if __name__ == "__main__":
    unittest.main()
