"""Reading a library over the API: who may see, count and change what."""
import unittest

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

    def test_media_urls_cannot_climb_out_of_the_media_folder(self):
        post = self._upload_image_post()
        self.assertEqual(self.client.get(post["contentUrl"]).status_code, 200)
        self.assertEqual(self.client.get(post["thumbUrl"]).status_code, 200)
        subdir = post["sha256"][:2]
        # Starts with a hash the caller owns, then leaves for the database.
        for kind in ("posts", "thumbs"):
            climbing = f"/api/media/{kind}/{subdir}/{post['sha256']}%5c..%5c..%5c..%5cnekobooru.db"
            self.assertEqual(self.client.get(climbing).status_code, 404, kind)


if __name__ == "__main__":
    unittest.main()
