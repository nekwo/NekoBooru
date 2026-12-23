"""Following a search on a booru of another server: what is new in it, and how seldom it is asked."""
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

import httpx

from other_servers_support import OtherServersTestCase


class BooruFollowTests(OtherServersTestCase):
    def setUp(self):
        super().setUp()
        self._publish()
        self.booru = self._save()

    def _database(self, statement, *values):
        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            found = database.execute(statement, values).fetchall()
            database.commit()
            return found

    def _hour_passes(self):
        from app.boorus import regular_looks, saved

        self._database("UPDATE booru_follows SET next_check_at = datetime(next_check_at, '-70 minutes')")
        saved._kept.clear()
        self.asked.clear()
        with patch.object(regular_looks, "_BETWEEN", 0):
            self.client.portal.call(regular_looks.check_due)
        return [request.url.params["q"] for request in self.asked]

    def _follow(self, query="", person=None):
        answer = (person or self.ben).post("/api/boorus/follows", json={"booruId": self.booru["id"], "q": query})
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def _follows(self):
        return {each["q"]: each for each in self.ben.get("/api/boorus/follows").json()["follows"]}

    def _new(self, person=None):
        return (person or self.ben).get("/api/boorus/new").json()

    def test_a_followed_search_collects_what_came_since_until_it_is_seen(self):
        self._added(self.ann, tags=["public", "cat"])
        cats, dogs = self._follow(" cat "), self._follow("dog")
        self.assertEqual((cats["q"], cats["newCount"], cats["problem"]), ("cat", 0, None))
        self.assertEqual(self._code(self.ben.post("/api/boorus/follows", json={"booruId": self.booru["id"], "q": "cat"})), (409, "already_followed"))
        cat, dog = (self._added(self.ann, tags=["public", tag], source="https://example.com/a") for tag in ("cat", "dog"))
        self._added(self.ann, tags=["cat"])
        self.assertEqual(sorted(self._hour_passes()), ["cat", "dog"])
        found = self._new()
        self.assertEqual({(post["id"], post["follow"], post["booru"]) for post in found["posts"]}, {
            (cat["id"], cats["id"], self.booru["source"]), (dog["id"], dogs["id"], self.booru["source"]),
        })
        self.assertEqual(self.ben.get(found["posts"][0]["thumbUrl"]).status_code, 200)
        self._hour_passes()  # the same page again
        self.assertEqual([each["newCount"] for each in self._follows().values()], [1, 1])
        self.ben.post("/api/boorus/new/seen", json={"followId": cats["id"]})
        self.assertEqual([post["id"] for post in self._new()["posts"]], [dog["id"]])
        self.ben.post("/api/boorus/new/seen", json={"followId": None})
        self._hour_passes()
        self.assertEqual(self._new()["total"], 0)
        self.assertEqual(self.ben.delete(f"/api/boorus/follows/{dogs['id']}").status_code, 200)
        self.assertEqual(self._hour_passes(), ["cat"])
        # They go with the booru.
        self.ben.delete(f"/api/boorus/{self.booru['id']}")
        self.assertEqual((self._follows(), self._hour_passes()), ({}, []))

    def test_a_server_that_fails_is_asked_less_and_less(self):
        self._follow("cat")
        self.assertEqual(self._code(self.ben.post("/api/boorus/follows", json={"booruId": self.booru["id"], "q": "fav:yes"})), (400, "bad_search"))
        with self._ask_there(lambda _: httpx.Response(500)):
            asked = []
            for _ in range(7):
                asked.append(len(self._hour_passes()))
                self._forget_answers()
        self.assertEqual(asked, [1, 0, 1, 0, 0, 0, 1])  # after one hour, two, and four
        follow = self._follows()["cat"]
        self.assertIn("does not answer", follow["problem"])
        self.assertIsNotNone(follow["checkedAt"])

    def test_follows_are_their_accounts_alone_and_stop_with_the_tick(self):
        followed = self._follow()
        self._added(self.ann, tags=["public"])
        self._hour_passes()
        self.assertEqual(self._new(self.ann)["total"], 0)
        self.assertEqual(self.ann.get("/api/boorus/follows").json(), {"follows": []})
        self.assertEqual(self.ann.delete(f"/api/boorus/follows/{followed['id']}").status_code, 404)
        self.assertEqual(self.ann.post("/api/boorus/follows", json={"booruId": self.booru["id"]}).status_code, 404)
        for seen in (followed["id"], None):
            self.ann.post("/api/boorus/new/seen", json={"followId": seen})
        self.assertEqual(self._new()["total"], 1)
        # A page that still names a search that is gone does not mean another one by it.
        self.ben.delete(f"/api/boorus/follows/{followed['id']}")
        self.assertNotEqual(self._follow("dog")["id"], followed["id"])
        self.client.patch(f"/api/auth/users/{self.ben.user_id}", json={"may": {"browseBoorus": False}})
        self.addCleanup(self.client.patch, f"/api/auth/users/{self.ben.user_id}", json={"may": {"browseBoorus": True}})
        self.assertEqual(self._code(self.ben.get("/api/boorus/new")), (403, "booru_search_disabled"))
        self.assertEqual(self._hour_passes(), [])


if __name__ == "__main__":
    unittest.main()
