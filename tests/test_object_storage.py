"""A library whose files are in an object storage in place of the data folder."""
import unittest
from datetime import datetime
from unittest.mock import patch

import auto_tag_support as support
from fake_s3 import SECRET, FakeS3
from media_files import MP4_START, picture, read_as_a_video


class ObjectStorageTests(support.AutoTagApiTestCase):
    def setUp(self):
        storage = FakeS3().in_use()
        self.storage = storage.__enter__()
        self.addCleanup(storage.__exit__, None, None, None)

    def _create(self, content, name="a.png"):
        token = self.client.post("/api/uploads", files={"content": (name, content)}).json()["token"]
        return self.client.post("/api/posts", json={"contentToken": token, "autoTag": False})

    def _here(self):
        from app.core import settings

        folders = (settings.posts_dir, settings.thumbs_dir, settings.uploads_dir)
        return [path for folder in folders for path in folder.rglob("*") if path.is_file() and path.suffix != ".owner"]

    def test_a_post_lives_and_goes_in_the_storage(self):
        content = picture((9, 8, 7), (400, 300))
        post = self._create(content).json()
        self.assertEqual(self._here(), [])
        self.assertEqual(self.storage.objects[f"neko/posts/{post['sha256'][:2]}/{post['sha256']}.png"], content)

        whole = self.client.get(post["contentUrl"])
        self.assertEqual((whole.status_code, whole.content, whole.headers["content-type"]), (200, content, "image/png"))
        self.assertEqual((whole.headers["accept-ranges"], whole.headers["etag"]), ("bytes", f'"{post["sha256"]}"'))
        part = self.client.get(post["contentUrl"], headers={"range": "bytes=2-5", "if-range": whole.headers["etag"]})
        self.assertEqual((part.status_code, part.content), (206, content[2:6]))
        self.assertEqual(part.headers["content-range"], f"bytes 2-5/{len(content)}")
        self.assertEqual(self.client.get(post["contentUrl"], headers={"range": "bytes=2-5", "if-range": '"old"'}).status_code, 200)
        self.assertEqual(self.client.get(post["contentUrl"], headers={"range": "bytes=999999-"}).status_code, 416)
        thumb = self.client.get(post["thumbUrl"])
        self.assertEqual((thumb.status_code, thumb.headers["content-type"]), (200, "image/jpeg"))
        again = self.client.get(post["thumbUrl"], headers={"if-none-match": thumb.headers["etag"]})
        self.assertEqual(again.status_code, 304)

        # What works on the file gets a copy of it, and leaves none behind.
        smaller = self.client.post("/api/posts/bulk-optimize", json={"postIds": [post["id"]], "imageMaxDimension": 100}).json()
        self.assertEqual(smaller["optimized"], 1, smaller)
        post = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertEqual(
            sorted(self.storage.objects),
            sorted([f"neko/posts/{post['sha256'][:2]}/{post['sha256']}{post['extension']}",
                    f"neko/thumbs/{post['sha256'][:2]}/{post['sha256']}.jpg"]),
        )
        self.assertEqual(self.client.post(f"/api/admin/posts/{post['id']}/remove", json={}).json()["removed"], 1)
        self.assertEqual((self.storage.objects, self._here()), ({}, []))

    def test_recent_thumbnails_are_not_asked_for_again(self):
        from app.core import settings
        from app.media import thumbnail

        posts = [self._create(picture((red, 0, 0), (300, 300))).json() for red in (50, 90, 130)]

        def asked_for(post):
            """How often the storage was asked for the post's thumbnail when somebody looked at it."""
            key = f"neko/thumbs/{post['thumbUrl'].removeprefix('/api/media/thumbs/')}"
            before = self.storage.requests.count(("GET", key))
            self.assertEqual(self.client.get(post["thumbUrl"]).content, self.storage.objects[key])
            return self.storage.requests.count(("GET", key)) - before

        self.assertEqual([asked_for(post) for post in (*posts, *posts)], [1, 1, 1, 0, 0, 0])
        # One made again takes the place of the one that was kept.
        other = settings.uploads_dir / "other.jpg"
        other.write_bytes(picture((9, 9, 9), kind="JPEG"))
        thumbnail(posts[0]["sha256"]).put(other)
        self.assertEqual([asked_for(posts[0]), asked_for(posts[0])], [1, 0])
        # A limit that has room for one of them at most.
        size = len(self.client.get(posts[1]["thumbUrl"]).content)
        with patch.object(settings, "thumb_cache_mb", size * 1.5 / 1024**2):
            posts.append(self._create(picture((170, 0, 0), (300, 300))).json())
            self.assertEqual([asked_for(post) for post in (posts[3], posts[3], posts[1], posts[3])], [1, 0, 1, 1])
        for post in posts:
            self.client.post(f"/api/admin/posts/{post['id']}/remove", json={})
            self.assertEqual(self.client.get(post["thumbUrl"]).status_code, 404)
        self.assertEqual([path for path in settings.cache_dir.rglob("*.jpg")], [])

    def test_what_cannot_be_stored_leaves_neither_post_nor_file(self):
        for broken in (
            lambda method, key: method == "PUT",
            lambda method, key: method == "PUT" and "/thumbs/" in key,
        ):
            self.storage.broken = broken
            refused = self._create(picture((1, 1, 1)))
            self.assertEqual((refused.status_code, "storage" in refused.text), (503, True), refused.text)
            self.assertEqual((self.storage.objects, self._here()), ({}, []))
        self.assertEqual(self.client.get("/api/posts").json()["total"], 0)
        self.storage.broken = lambda method, key: False
        created = self._create(picture((1, 1, 1)))
        self.assertEqual(created.status_code, 200, created.text)

        self.storage.broken = lambda method, key: True
        self.assertEqual(self.client.get(created.json()["contentUrl"]).status_code, 503)
        self.assertEqual(self.client.get(created.json()["thumbUrl"]).status_code, 503)
        self.storage.broken = lambda method, key: False
        self.client.post(f"/api/admin/posts/{created.json()['id']}/remove", json={})

    def test_a_large_file_goes_in_parts(self):
        content = MP4_START + bytes(range(256)) * 10
        with patch("app.media.object_storage.PART_BYTES", 1000), read_as_a_video():
            post = self._create(content, "a.mp4").json()
            self.assertEqual(self.client.get(post["contentUrl"]).content, content)
            self.client.post(f"/api/admin/posts/{post['id']}/remove", json={})

            self.storage.broken = lambda method, key: len(self.storage.uploads.get("up&1", ())) == 2
            refused = self._create(content + b"x", "a.mp4")
        self.assertEqual(refused.status_code, 503)
        self.assertEqual(self.storage.objects, {})

    def test_a_library_is_copied_over_once(self):
        from app.media.copy_to_object_storage import copy_all

        with patch("app.core.settings.s3_endpoint", ""):
            post = self._create(picture((4, 5, 6))).json()
        here = self._here()
        self.assertEqual(len(here), 2)
        for path in here:
            self.addCleanup(path.unlink)
        self.storage.broken = lambda method, key: method == "PUT" and "/thumbs/" in key
        self.assertEqual(dict(copy_all(lambda _: None)), {"copied": 1, "failed": 1})
        self.storage.broken = lambda method, key: False
        self.assertEqual(dict(copy_all()), {"copied": 1, "there": 1})
        self.assertEqual(self._here(), here)
        self.assertEqual(self.client.get(post["contentUrl"]).content, picture((4, 5, 6)))
        self.client.post(f"/api/admin/posts/{post['id']}/remove", json={})

    def test_the_secret_stays_out_of_answers_and_logs(self):
        from app.core.config import Settings

        with self.assertLogs(level="DEBUG") as logged:
            self.storage.broken = lambda method, key: True
            answers = [self._create(picture((2, 2, 2))).text]
            answers += [self.client.get(f"/api/{path}").text for path in ("settings", "runtime/status", "admin/notices")]
            with self.assertRaises(ValueError) as refused:
                Settings(s3_endpoint=self.storage.endpoint, s3_secret=SECRET)
        self.assertIn("NEKO_S3_BUCKET", str(refused.exception))
        for text in (*answers, *logged.output, str(refused.exception)):
            self.assertNotIn(SECRET, text)


class SignatureTests(unittest.TestCase):
    def test_requests_are_signed_as_in_amazons_examples(self):
        """From "Authenticating Requests: Using the Authorization Header" in the S3 API reference."""
        support.add_backend_path()
        from app.media.s3_signature import EMPTY_SHA256, query_string, signed_headers

        site = "https://examplebucket.s3.amazonaws.com"
        for method, url, headers, content, signature in (
            ("GET", f"{site}/test.txt", {"range": "bytes=0-9"}, EMPTY_SHA256,
             "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"),
            ("PUT", f"{site}/test%24file.text",
             {"date": "Fri, 24 May 2013 00:00:00 GMT", "x-amz-storage-class": "REDUCED_REDUNDANCY"},
             "44ce7dd67c959e0d3524ffac1771dfbba87d2b6b4b4e99e42034a8b803f8b072",
             "98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd"),
            ("GET", f"{site}/?{query_string({'lifecycle': ''})}", {}, EMPTY_SHA256,
             "fea454ca298b7da1c68078a5d1bdbfbbe0d65c699e0f91ac7a200a0136783543"),
            ("GET", f"{site}/?{query_string({'prefix': 'J', 'max-keys': '2'})}", {}, EMPTY_SHA256,
             "34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7"),
        ):
            signed = signed_headers(
                method, url, headers, content, key_id="AKIAIOSFODNN7EXAMPLE",
                secret="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", region="us-east-1", at=datetime(2013, 5, 24),
            )
            self.assertTrue(signed["authorization"].endswith(f"Signature={signature}"), url)


if __name__ == "__main__":
    unittest.main()
