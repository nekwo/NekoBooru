"""Reading a library over the API: who may see, count and change what."""
import asyncio
import hashlib
import threading
import unittest
from unittest import mock

import auto_tag_support as support


class LibraryReadingTests(support.AutoTagApiTestCase):
    """The bootstrapped admin owns a library; "guest" is a second, ordinary account."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        guest = cls.client.post("/api/auth/users", json={"username": "guest", "password": "guest-password1"})
        assert guest.status_code == 200, guest.text
        cls.guest_id = guest.json()["id"]
        cls.admin_id = cls.client.get("/api/auth/me").json()["id"]

    def setUp(self):
        self._sign_in("test-admin")

    def _sign_in(self, username):
        password = {"test-admin": "test-admin-password", "guest": "guest-password1"}[username]
        response = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)

    def test_only_an_admin_sees_another_accounts_numbers(self):
        self._upload_image_post()
        for path in ("/api/settings/dashboard", "/api/settings/stats"):
            with self.subTest(path=path):
                self._sign_in("test-admin")
                own = self.client.get(path).json()
                guests = self.client.get(path, params={"userId": self.guest_id})
                self.assertEqual(guests.status_code, 200, guests.text)
                self.assertNotEqual(guests.json(), own)
                self.assertEqual(self.client.get(path, params={"userId": 9999}).status_code, 404)

                self._sign_in("guest")
                self.assertEqual(self.client.get(path).json(), guests.json())
                self.assertEqual(self.client.get(path, params={"userId": self.admin_id}).status_code, 403)

    def test_media_urls_cannot_climb_out_of_the_media_folder(self):
        post = self._upload_image_post()
        self.assertEqual(self.client.get(post["contentUrl"]).status_code, 200)
        self.assertEqual(self.client.get(post["thumbUrl"]).status_code, 200)
        subdir = post["sha256"][:2]
        # Starts with a hash the caller owns, then leaves for the database.
        for kind in ("posts", "thumbs"):
            climbing = f"/api/media/{kind}/{subdir}/{post['sha256']}%5c..%5c..%5c..%5cnekobooru.db"
            self.assertEqual(self.client.get(climbing).status_code, 404, kind)

    def test_converting_a_video_to_gif_leaves_the_server_answering(self):
        video = b"not really a video"
        sha256 = hashlib.sha256(video).hexdigest()

        async def add_video():
            from app.core import async_session, settings
            from app.models import Post

            path = settings.posts_dir / sha256[:2] / f"{sha256}.mp4"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(video)
            async with async_session() as session:
                session.add(
                    Post(owner_id=self.admin_id, sha256=sha256, filename="v.mp4", extension=".mp4", file_size=len(video))
                )
                await session.commit()

        asyncio.run(add_video())
        started, answered, seen = threading.Event(), threading.Event(), []

        def slow_conversion(_source, dest):
            started.set()
            seen.append(answered.wait(5))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"GIF89a")
            return True

        url = f"/api/media/posts/{sha256[:2]}/{sha256}.mp4"
        gifs = []
        with mock.patch("app.library.routes.posts_media.convert_video_to_gif", side_effect=slow_conversion):
            download = threading.Thread(target=lambda: gifs.append(self.client.get(url, params={"format": "gif"})))
            download.start()
            self.assertTrue(started.wait(5))
            self.assertEqual(self.client.get("/api/health").status_code, 200)
            answered.set()
            download.join(10)
        self.assertEqual(seen, [True], "the health check waited for the conversion")
        self.assertEqual((gifs[0].status_code, gifs[0].content), (200, b"GIF89a"))


if __name__ == "__main__":
    unittest.main()
