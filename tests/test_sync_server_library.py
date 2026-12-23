"""The phone and the server library: it is given what its account added there, and may change no more than that."""
import unittest

from server_library_support import ServerLibraryTestCase


class SyncServerLibraryTests(ServerLibraryTestCase):
    def setUp(self):
        super().setUp()
        self._choose("gallery", everyoneShares=True)

    def _pull(self, person, since=0, **params):
        answer = person.get("/api/sync/changes", params={"since": since, "limit": 2000, **params}).json()
        return answer, {change["key"]: change for change in answer["changes"] if change["type"] == "post"}

    def _push(self, person, post, **change):
        body = {"changes": [{"type": "post", "sha256": post["sha256"], "library": "server", **change}]}
        return person.post("/api/sync/push", json=body).json()["results"][0]

    def test_a_phone_gets_what_its_account_added_and_changes_it(self):
        hers, bens = self._added(self.ann, tags=["hers"]), self._added(self.ben)
        self.client.put(f"/api/posts/{hers['id']}", json={"tags": ["by_an_admin"]})

        answer, posts = self._pull(self.ann, additions=True)
        self.assertEqual(answer["serverLibrary"], "gallery")
        self.assertNotIn(bens["sha256"], posts)
        shown = posts[hers["sha256"]]["data"]
        self.assertEqual((shown["tags"], shown["inServerLibrary"]), (["by_an_admin"], True))
        # An app from before this could not say which library it means, so it gets none of them.
        old_answer, old_posts = self._pull(self.ann)
        self.assertEqual((hers["sha256"] in old_posts, "serverLibrary" in old_answer), (False, False))
        self.assertEqual(self._push(self.ann, hers, library=None, tags=["old"])["code"], "post_gone")

        self.assertEqual(self._push(self.ann, hers, tags=["from_the_phone"])["status"], "updated")
        self.assertEqual(self._push(self.ann, hers, type="favorite")["status"], "favorited")
        self.assertEqual(self.ben.get(f"/api/posts/{hers['id']}").json()["tags"], ["from_the_phone"])
        changes = self._pull(self.ann, answer["cursor"], additions=True)[0]["changes"]
        self.assertIn({"type": "favorite", "op": "upsert", "key": hers["sha256"]}, changes)

        self.assertEqual(self._push(self.ann, hers, op="delete")["status"], "deleted")
        self.assertFalse(self._sees(self.ben, hers))
        self.assertIsNotNone(self._pull(self.ann, additions=True)[1][hers["sha256"]]["data"]["deletedAt"])

    def test_a_phone_is_told_when_a_post_got_another_file(self):
        hers = self._added(self.ann, self._photo("porch"))
        cursor = self._pull(self.ann, additions=True)[0]["cursor"]
        self.client.post("/api/posts/bulk-optimize", json={"postIds": [hers["id"]], "imageMaxDimension": 4})
        now = self.client.get(f"/api/posts/{hers['id']}").json()
        self.assertNotEqual(now["sha256"], hers["sha256"])

        posts = self._pull(self.ann, cursor, additions=True)[1]
        self.assertEqual((posts[hers["sha256"]]["op"], posts[now["sha256"]]["op"]), ("delete", "upsert"))

    def test_a_phone_changes_nothing_else_there(self):
        hers, bens = self._added(self.ann), self._added(self.ben)
        for change in ({"tags": ["mine_now"]}, {"op": "delete"}, {"type": "favorite"}):
            self._push(self.ann, bens, **change)
        untouched = self.ben.get(f"/api/posts/{bens['id']}").json()
        self.assertEqual((untouched["tags"], untouched["deletedAt"]), ([], None))

        # Once she may not add there any more, she may not change what she added either.
        self._choose("gallery", everyoneShares=False)
        for change in ({"tags": ["late"]}, {"op": "delete"}):
            self.assertEqual(self._push(self.ann, hers, **change)["code"], "not_allowed")
        self.assertTrue(self._sees(self.ben, hers))


if __name__ == "__main__":
    unittest.main()
