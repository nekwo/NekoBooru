"""Boorus to look at: those of this server, those on its list and those other owners added, but not what is hidden."""
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

import httpx

from other_servers_support import OtherServersTestCase

DOGS, LAKES = "https://cats.example/b/dogs", "https://lakes.example/b/lake"


class FindingBoorusTests(OtherServersTestCase):
    def setUp(self):
        super().setUp()
        self._publish(title="Ann's cats", showAdded=True)
        self._publish(self.client, "server", name="dogs", title="Dogs")
        self._save()
        self._save(self.ann, DOGS)

    def _database(self, statement):
        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute(statement)
            database.commit()

    def _list(self, address, state="listed"):
        origin = address.partition("/b/")[0]
        self._database(
            "INSERT INTO directory_entries (address, origin, title, adult, note, public_key, key_changed, signed_at, state, at)"
            f" VALUES ('{address}', '{origin}', 'x', 0, '', '', 0, '2026-01-01', '{state}', '2026-01-01')"
        )
        self.addCleanup(self._database, "DELETE FROM directory_entries")

    def _find(self, person=None):
        found = (person or self.ben).get("/api/boorus/find").json()
        return {kind: [booru["address"] for booru in boorus] for kind, boorus in found.items()}

    def _hide(self, person, address, method="POST", **body):
        answer = person.request(method, "/api/boorus/hidden", json={"address": address, **body})
        if answer.status_code == 200 and method == "POST":
            self.addCleanup(self._hide, person, address, "DELETE", **body)
        return answer

    def test_the_boorus_an_owner_added_are_shown_when_they_say_so(self):
        found = self.ben.get("/api/boorus/find").json()
        self.assertEqual(found, {"here": [], "listed": [], "neighbours": [
            {"address": DOGS, "title": "Dogs", "adult": False, "via": "Ann's cats", "added": False},
        ]})
        self._publish(title="Ann's cats")
        self._forget_answers()
        self.assertEqual(self._find(), {"here": [], "listed": [], "neighbours": []})
        self.assertEqual(self._seen("/boorus/cats/neighbours"), {"boorus": []})
        self._publish(showAdded=True, enabled=False)
        self._gone("/api/public/v1/boorus/cats/neighbours")

    def test_the_listed_boorus_of_this_server_are_found_but_not_ones_own_or_hidden_ones(self):
        self._publish(title="Ann's cats", description="Only cats", listed=True)
        self.asked.clear()
        self.assertEqual(self.client.get("/api/boorus/find").json(), {"listed": [], "neighbours": [], "here": [
            {"address": "/b/cats", "title": "Ann's cats", "note": "Only cats", "adult": False, "added": False},
        ]})
        self.assertEqual(self.asked, [])
        self.assertEqual(self._find(self.ann)["here"], [])

        # Somebody else's list names it by the address of this server.
        named = {"boorus": [{"address": "https://testserver/b/cats", "title": "Cats"}]}
        with self._ask_there(lambda _: httpx.Response(200, json=named)):
            self.assertEqual(self._find(), {"here": ["/b/cats"], "listed": [], "neighbours": []})
            self._hide(self.ben, "/b/cats")
            self.assertEqual(self._find(), {"here": [], "listed": [], "neighbours": []})
        self.assertEqual(self._find(self.client)["here"], ["/b/cats"])
        self._hide(self.client, "/b/cats", everyone=True)
        self.assertEqual(self._find(self.client)["here"], [])
        self._hide(self.client, "/b/cats", "DELETE", everyone=True)
        self._publish(listed=True, enabled=False)
        self.assertEqual(self._find(self.client)["here"], [])

    def test_a_library_somebody_was_invited_to_is_told_to_nobody(self):
        self.client.put("/api/admin/invites", json={"enabled": True})
        self.addCleanup(self.client.put, "/api/admin/invites", json={"enabled": False})
        link = self.ben.post("/api/publishing/invites", json={}).json()["link"]
        self._save(self.ann, link.replace("http://testserver", "https://cats.example"))
        self.assertEqual([booru["address"] for booru in self._seen("/boorus/cats/neighbours")["boorus"]], [DOGS])

    def test_hiding_is_for_oneself_or_by_an_admin_for_everybody(self):
        self._list(LAKES)
        self._list("https://wait.example/b/a-b", "asked")
        self.assertEqual(self.client.get("/api/admin/notices").json()["waitingBoorus"], 1)
        self.assertEqual(self._find(), {"here": [], "listed": [LAKES], "neighbours": [DOGS]})
        self.assertEqual(self._hide(self.ben, f"{LAKES}/").status_code, 200)
        self.assertEqual((self._find()["listed"], self._find(self.ann)["listed"]), ([], [LAKES]))
        self.assertEqual(self._code(self._hide(self.ben, DOGS, everyone=True)), (403, "not_allowed"))
        self.assertEqual(self._find()["neighbours"], [DOGS])
        self._hide(self.client, DOGS, everyone=True)
        self.assertEqual(self.client.get("/api/admin/log").json()["entries"][0]["action"], "booru_hidden")
        self.assertEqual(self._find()["neighbours"], [])
        self.assertEqual(self._code(self._hide(self.ben, DOGS, "DELETE", everyone=True)), (403, "not_allowed"))
        self._hide(self.ben, DOGS, "DELETE")
        self.assertEqual(self._find()["neighbours"], [])
        self.assertEqual(self.client.get("/api/boorus/hidden").json(), {"boorus": [{"address": DOGS, "everyone": True}]})
        self.assertEqual(self.ben.get("/api/boorus/hidden").json(), {"boorus": [{"address": LAKES, "everyone": False}]})

    def _looks(self, answer, hours):
        """How often the lakes were asked in each of these hours, with this answer."""
        from app.boorus import regular_looks

        asked = []
        with self._ask_there(lambda _: answer), patch.object(regular_looks, "_BETWEEN", 0):
            for _ in range(hours):
                self._database("UPDATE directory_entries SET next_check_at = datetime(next_check_at, '-67 minutes')")
                self._forget_answers()
                self.asked.clear()
                self.client.portal.call(regular_looks.check_due)
                asked.append(sum(request.url.host == "lakes.example" for request in self.asked))
        return asked

    def test_a_listed_booru_that_is_gone_is_offered_to_nobody_until_it_is_back(self):
        self._list(LAKES)
        self._list("https://wait.example/b/a-b", "asked")
        there, gone = httpx.Response(200, json={"title": "Lakes"}), httpx.Response(404, json={"detail": "Not found"})
        problem = lambda: {  # noqa: E731
            entry["address"]: entry["problem"] for entry in self.client.get("/api/admin/directory/entries").json()
        }[LAKES]
        lists = lambda: (self._find()["listed"], [booru["address"] for booru in self._seen("/directory")["boorus"]])  # noqa: E731

        self.assertEqual((self._looks(there, 20), problem(), lists()), ([1] + [0] * 19, None, ([LAKES], [LAKES])))
        self.assertEqual((sum(self._looks(gone, 10)) > 1, problem(), lists()), (True, "closed", ([], [])))
        self.assertEqual((sum(self._looks(there, 10)), problem(), lists()), (1, None, ([LAKES], [LAKES])))

        # A server may be away for a night.
        self.assertEqual((sum(self._looks(httpx.Response(502), 30)) > 2, problem(), lists()[0]), (True, None, [LAKES]))
        self._looks(httpx.Response(502), 36)
        self.assertEqual((problem(), lists()), ("unreachable", ([], [])))
        # An admin who puts it on the list again has it looked at again at once.
        (entry,) = [entry for entry in self.client.get("/api/admin/directory/entries").json() if entry["address"] == LAKES]
        self.client.post(f"/api/admin/directory/entries/{entry['id']}", json={"state": "listed"})
        self.assertEqual((self._looks(there, 1), problem(), lists()[0]), ([1], None, [LAKES]))

    def test_a_listed_booru_that_changes_is_shown_as_it_is_now_but_does_not_lose_its_adult_mark(self):
        self._list(LAKES)
        says = lambda **about: self._looks(httpx.Response(200, json={"title": "x", "adult": False, **about}), 24)  # noqa: E731

        def entry():
            (one,) = self.client.get("/api/admin/directory/entries").json()
            return one

        def shown():
            (one,) = self._seen("/directory")["boorus"]
            return one["title"], one["adult"]

        def decide(**decision):
            answer = self.client.post(f"/api/admin/directory/entries/{entry()['id']}", json={"state": "listed", **decision})
            self.assertEqual(answer.status_code, 200, answer.text)

        says()
        self.assertEqual((entry()["titleBefore"], entry()["adultAdded"], shown()), (None, False, ("x", False)))
        says(title="Lewd lakes", adult=True)
        self.assertEqual((entry()["titleBefore"], entry()["adultAdded"], shown()), ("x", True, ("Lewd lakes", True)))
        says()
        self.assertEqual((entry()["titleBefore"], entry()["saysNotAdult"], shown()), (None, True, ("x", True)))
        decide()
        self.assertEqual((entry()["adultAdded"], shown()), (False, ("x", True)))
        decide(adult=False)
        self.assertEqual((entry()["saysNotAdult"], shown()), (False, ("x", False)))
        self.assertEqual(self.client.get("/api/admin/log").json()["entries"][0]["action"], "booru_adult_mark_off")

    def test_what_a_neighbour_is_called_is_checked(self):
        said = {"boorus": [
            {"address": "javascript:alert(1)", "title": "a"}, {"address": "https://lakes.example/invite#" + "a" * 32}, "x",
            {"address": LAKES + "/post/1?x", "title": "\u202eLakes", "secret": 1},
        ]}
        with self._ask_there(lambda _: httpx.Response(200, json=said)):
            found = self.ben.get("/api/boorus/find").json()["neighbours"]
        self.assertEqual(found, [{"address": LAKES, "title": "Lakes", "adult": True, "via": "Ann's cats", "added": False}])
        # One whose server does not answer takes nothing from the others.
        with self._ask_there(lambda _: httpx.Response(500)):
            self.assertEqual(self._find(), {"here": [], "listed": [], "neighbours": []})


if __name__ == "__main__":
    unittest.main()
