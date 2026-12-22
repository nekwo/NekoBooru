"""The library everybody on the server sees: choosing it, seeing it, adding to it and changing it."""
import unittest

import auto_tag_support as support
from media_files import picture


class ServerLibraryTests(support.AutoTagApiTestCase):
    """The admin is test-admin; "gallery" is the account whose library is chosen."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.people = {"admin": cls.client}
        for name in ("gallery", "ann", "ben"):
            made = cls.client.post("/api/auth/users", json={"username": name, "password": f"{name}-password"})
            assert made.status_code == 200, made.text
            person = cls.people[name] = type(cls.client)(cls.client.app)
            person.user_id = made.json()["id"]
            signed_in = person.post("/api/auth/login", json={"username": name, "password": f"{name}-password"})
            assert signed_in.status_code == 200, signed_in.text
        cls.colors = iter((red, green, 7) for red in range(256) for green in range(256))

    def setUp(self):
        for name in ("gallery", "ann", "ben"):
            setattr(self, name, self.people[name])
        self._choose("gallery")
        self.addCleanup(self._choose, None)

    def _choose(self, name, **options):
        chosen = self.client.put("/api/admin/server-library", json={"name": name, **options})
        self.assertEqual(chosen.status_code, 200, chosen.text)
        return chosen.json()

    def _add(self, person, content=None, **body):
        content = content or picture(next(self.colors))
        token = person.post("/api/uploads", files={"content": ("a.png", content)}).json()["token"]
        return person.post("/api/posts", json={"contentToken": token, "autoTag": False, **body})

    def _added(self, person, content=None, **body):
        answer = self._add(person, content, **body)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def _sees(self, person, post):
        return person.get(f"/api/posts/{post['id']}").status_code == 200

    def test_everybody_sees_the_chosen_library_and_no_other(self):
        shown, private = self._added(self.gallery, tags=["shown_word"]), self._added(self.ben, tags=["private_word"])
        self.assertEqual(self.client.get("/api/admin/server-library/preview?name=ben").json(), {"posts": 1})

        me = self.ann.get("/api/auth/me").json()
        self.assertEqual((me["serverLibrary"]["name"], me["sharedWithMe"]), ("gallery", ["gallery"]))
        for library in ("", "server", "user:gallery"):
            listed = self.ann.get("/api/posts", params={"library": library, "limit": 500}).json()["results"]
            ids = [post["id"] for post in listed]
            self.assertIn(shown["id"], ids, library)
            self.assertNotIn(private["id"], ids, library)
        for path in (shown["contentUrl"], shown["thumbUrl"], f"/api/posts/{shown['id']}/comments", "/api/tags/shown_word"):
            self.assertEqual(self.ann.get(path).status_code, 200, path)
        for path in (private["contentUrl"], f"/api/posts/{private['id']}", "/api/tags/private_word"):
            self.assertEqual(self.ann.get(path).status_code, 404, path)
        synced = [change["key"] for change in self.ann.get("/api/sync/changes").json()["changes"]]
        self.assertNotIn(shown["sha256"], synced)

        # Neither once its account is deactivated, nor once there is none.
        self.client.patch(f"/api/auth/users/{self.gallery.user_id}", json={"isActive": False})
        try:
            me = self.ann.get("/api/auth/me").json()
            self.assertEqual((me["serverLibrary"], me["sharedWithMe"], self._sees(self.ann, shown)), (None, [], False))
        finally:
            self.client.patch(f"/api/auth/users/{self.gallery.user_id}", json={"isActive": True})
        self.assertTrue(self._sees(self.ann, shown))
        self._choose(None)
        self.assertFalse(self._sees(self.ann, shown))

    def test_only_an_admin_chooses_it_and_that_is_recorded(self):
        path = "/api/admin/server-library"
        for method, url, body in (("GET", path, None), ("PUT", path, {"name": "ann"}), ("GET", f"{path}/preview?name=ben", None)):
            self.assertEqual(self.ann.request(method, url, json=body).status_code, 403, url)
        unknown = self.client.put(path, json={"name": "nobody"})
        self.assertEqual((unknown.status_code, unknown.json()["detail"]["code"]), (404, "unknown_account"))

        self.assertEqual(self._choose("gallery", everyoneShares=True)["everyoneShares"], True)
        ended = self._choose(None, everyoneShares=True, removeMetadata=False)
        self.assertEqual(ended, {"name": None, "everyoneShares": False, "removeMetadata": False})
        self._choose(None)
        actions = [entry["action"] for entry in self.client.get("/api/admin/log").json()["entries"]]
        self.assertEqual(
            actions[:5],
            ["remove_metadata_on", "remove_metadata_off", "everyone_shares_off", "server_library_ended", "everyone_shares_on"],
        )


if __name__ == "__main__":
    unittest.main()
