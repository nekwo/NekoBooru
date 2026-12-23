"""Reading a library over the API: who may see, count and change what."""
import asyncio
import contextlib
import hashlib
import io
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import auto_tag_support as support

sys.path.append(str(Path(__file__).resolve().parents[1]))  # regenerate_video_thumbnails.py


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

    def _set_active(self, user_id, active):
        """Straight in the database: nobody can deactivate themselves."""
        import sqlite3

        from app.core import settings

        with contextlib.closing(sqlite3.connect(settings.database_path)) as database:
            database.execute("UPDATE users SET is_active = ? WHERE id = ?", (active, user_id))
            database.commit()

    def test_only_an_admin_sees_another_accounts_numbers(self):
        self._upload_image_post()
        path = "/api/settings/dashboard"
        own = self.client.get(path).json()
        guests = self.client.get(path, params={"userId": self.guest_id})
        self.assertEqual(guests.status_code, 200, guests.text)
        self.assertNotEqual(guests.json(), own)
        self.assertEqual(self.client.get(path, params={"userId": 9999}).status_code, 404)

        # Numbers only: what the tags are is told when the guest shares the library.
        self._sign_in("guest")
        self._upload_image_post(tags=["guests_secret"])
        named = ("topTags", "tagsByCategory", "tagsLeftOut")
        for shared_with in ([], ["test-admin"]):
            self._sign_in("guest")
            self.client.put("/api/auth/shares", json={"granteeUsernames": shared_with})
            self._accept_share("test-admin", "guest")
            self._sign_in("guest")
            seen_by_guest = self.client.get(path).json()
            self.assertIn("guests_secret", [tag["name"] for tag in seen_by_guest["topTags"]])
            self.assertEqual(self.client.get(path, params={"userId": self.admin_id}).status_code, 403)
            self._sign_in("test-admin")
            seen_by_admin = self.client.get(path, params={"userId": self.guest_id}).json()
            if not shared_with:
                self.assertEqual([seen_by_admin.pop(key) for key in named], [[], [], True])
            for key in seen_by_admin.keys() - {"databaseSize", "databaseSizeFormatted"}:  # signing in writes
                self.assertEqual(seen_by_admin[key], seen_by_guest[key], key)
        self._sign_in("guest")
        self.client.put("/api/auth/shares", json={"granteeUsernames": []})

    def _accept_share(self, name, owner) -> dict:
        """Sign in as who was offered the library and accept it; returns their shares."""
        self._sign_in(name)
        answered = self.client.put("/api/auth/shares/declined", json={"username": owner, "declined": False})
        self.assertEqual(answered.status_code, 200, answered.text)
        return answered.json()

    def _status(self, method, path, body=None):
        return self.client.request(method, path, json=body).status_code

    def test_the_database_size_includes_writes_not_checkpointed_yet(self):
        from app.core import settings

        shown = self.client.get("/api/settings/dashboard").json()["databaseSize"]
        main = settings.database_path.stat().st_size
        log = settings.database_path.with_name(f"{settings.database_path.name}-wal").stat().st_size
        self.assertGreater(log, 0)
        self.assertEqual(shown, main + log)

    def test_a_shared_library_can_be_read_but_not_changed(self):
        post, other = self._upload_image_post(), self._upload_image_post()
        note = self.client.post(
            f"/api/posts/{post['id']}/notes", json={"x": 1, "y": 1, "width": 5, "height": 5, "text": "here"}
        ).json()
        comment = self.client.post(f"/api/posts/{post['id']}/comments", json={"text": "nice"}).json()
        pool = self.client.post("/api/pools", json={"name": "set"}).json()
        self.assertEqual(self._status("POST", f"/api/pools/{pool['id']}/posts", {"postIds": [post["id"]]}), 200)
        self.client.post("/api/tags", json={"name": "owners_own_word", "category": "general"})

        reads = [
            f"/api/posts/{post['id']}/notes",
            f"/api/posts/{post['id']}/comments",
            f"/api/posts/{post['id']}/ai-analysis",
            f"/api/pools/{pool['id']}",
            post["contentUrl"],
        ]
        note_body = {"x": 2, "y": 2, "width": 5, "height": 5, "text": "mine now"}
        writes = [
            ("POST", f"/api/posts/{post['id']}/notes", note_body),
            ("PUT", f"/api/notes/{note['id']}", note_body),
            ("DELETE", f"/api/notes/{note['id']}", None),
            ("POST", f"/api/posts/{post['id']}/comments", {"text": "mine now"}),
            ("PUT", f"/api/comments/{comment['id']}", {"text": "mine now"}),
            ("DELETE", f"/api/comments/{comment['id']}", None),
            ("POST", f"/api/posts/{post['id']}/ai-analysis/manual", {"description": "mine now"}),
            ("DELETE", f"/api/posts/{post['id']}/ai-analysis", None),
            ("POST", f"/api/posts/{post['id']}/auto-tags/preview", {}),
            ("PUT", f"/api/pools/{pool['id']}", {"name": "mine now"}),
            ("POST", f"/api/pools/{pool['id']}/posts", {"postIds": [other["id"]]}),
            ("PUT", f"/api/pools/{pool['id']}/reorder", {"postIds": [post["id"]]}),
            ("DELETE", f"/api/pools/{pool['id']}/posts/{post['id']}", None),
            ("DELETE", f"/api/pools/{pool['id']}", None),
        ]
        for offered, shared, read_status in ((False, False, 404), (True, False, 404), (True, True, 200)):
            self._sign_in("test-admin")
            self.client.put("/api/auth/shares", json={"granteeUsernames": ["guest"] if offered else []})
            self._sign_in("guest")
            if shared:
                self._accept_share("guest", "test-admin")
            listed = [found["id"] for found in self.client.get("/api/posts").json()["results"]]
            self.assertEqual(post["id"] in listed, shared)
            for path in reads:
                with self.subTest(offered=offered, shared=shared, path=path):
                    self.assertEqual(self._status("GET", path), read_status)
            suggested = self.client.get("/api/tags/autocomplete", params={"q": "owners_own"}).json()
            self.assertEqual([tag["name"] for tag in suggested], ["owners_own_word"] if shared else [])
            for method, path, body in writes:
                with self.subTest(shared=shared, method=method, path=path):
                    self.assertEqual(self._status(method, path, body), 404)

        # A guest's own pool cannot collect posts of a library shared with them.
        guest_pool = self.client.post("/api/pools", json={"name": "guest set"}).json()
        self.client.post(f"/api/pools/{guest_pool['id']}/posts", json={"postIds": [post["id"]]})
        self.assertEqual(self.client.get(f"/api/pools/{guest_pool['id']}").json()["posts"], [])

        self._sign_in("test-admin")
        self.client.put("/api/auth/shares", json={"granteeUsernames": []})
        kept = self.client.get(f"/api/pools/{pool['id']}").json()
        self.assertEqual((kept["name"], [p["id"] for p in kept["posts"]]), ("set", [post["id"]]))
        self.assertEqual(self.client.get(f"/api/posts/{post['id']}/notes").json()[0]["text"], "here")
        self.assertEqual(self.client.get(f"/api/posts/{post['id']}/comments").json()[0]["text"], "nice")

    def test_posts_say_whose_they_are_and_lists_keep_to_one_library(self):
        theirs = self._upload_image_post(tags=["whose_admins"])
        pool = self.client.post("/api/pools", json={"name": "whose"}).json()
        self.client.post(f"/api/pools/{pool['id']}/posts", json={"postIds": [theirs["id"]]})
        self.assertEqual((theirs["sharedBy"], theirs["canEdit"]), (None, True))
        offered = self.client.put("/api/auth/shares", json={"granteeUsernames": ["guest"]}).json()
        self.assertEqual((offered["sharedByMe"], offered["waitingForOthers"]), (["guest"], ["guest"]))
        self._sign_in("guest")
        shares = self.client.get("/api/auth/shares").json()
        self.assertEqual((shares["offeredToMe"], shares["sharedWithMe"]), (["test-admin"], []))
        shares = self._accept_share("guest", "test-admin")
        self.assertEqual((shares["offeredToMe"], shares["sharedWithMe"]), ([], ["test-admin"]))
        own = self._upload_image_post(tags=["whose_guests"])
        whose = {own["id"]: (None, True), theirs["id"]: ("test-admin", False)}

        def get(path, **params):
            answer = self.client.get(path, params=params)
            self.assertEqual(answer.status_code, 200, answer.text)
            return answer.json()

        def listed(**params):
            return {post["id"]: (post["sharedBy"], post["canEdit"]) for post in get("/api/posts", **params)["results"]}

        self.assertEqual(listed(limit=2), whose)
        for post_id, expected in whose.items():
            post = get(f"/api/posts/{post_id}")
            self.assertEqual((post["sharedBy"], post["canEdit"]), expected)
        for post in (get(f"/api/pools/{pool['id']}")["posts"][0],
                     get(f"/api/posts/{own['id']}/similar", limit=100, max_distance=64)["results"][0]["post"]):
            self.assertEqual((post["sharedBy"], post["canEdit"]), ("test-admin", False))
        synced = [change["data"] for change in get("/api/sync/changes")["changes"] if change["type"] == "post"]
        self.assertEqual({(post["sharedBy"], post["canEdit"]) for post in synced}, {(None, True)})
        own_pool = self.client.post("/api/pools", json={"name": "whose too"}).json()
        pools = {found["id"]: (found["sharedBy"], found["canEdit"]) for found in get("/api/pools", limit=100)["results"]}
        self.assertEqual((pools[own_pool["id"]], pools[pool["id"]]), ((None, True), ("test-admin", False)))
        self.assertEqual(get(f"/api/pools/{pool['id']}")["canEdit"], False)

        def suggested(library):
            return [tag["name"] for tag in get("/api/tags/autocomplete", q="whose_", library=library)]

        for library, posts, tags in (
            ("mine", {own["id"]}, ["whose_guests"]),
            ("user:guest", {own["id"]}, ["whose_guests"]),
            ("user:test-admin", {theirs["id"]}, ["whose_admins"]),
            ("user:nobody", set(), []),
        ):
            with self.subTest(library=library):
                found = listed(limit=500, library=library)
                self.assertEqual(posts, found.keys() & whose.keys())
                self.assertEqual({found[post_id] for post_id in found}, {whose[post_id] for post_id in posts})
                self.assertEqual(suggested(library), tags)
        around = get(f"/api/posts/{own['id']}/neighbors", library="mine")
        self.assertEqual(around["next"], next(iter([i for i in listed(limit=500, library="mine") if i != own["id"]]), None))
        self.assertEqual(self.client.get("/api/posts", params={"library": "theirs"}).status_code, 422)

        # A deactivated account's library no longer shows, so it is not offered either.
        for active, offered in ((False, []), (True, ["test-admin"])):
            self._set_active(self.admin_id, active)
            self.assertEqual(get("/api/auth/me")["sharedWithMe"], offered)

        # Who does not want it says so: gone at once, and sharing it again does not bring it back.
        def decline(declined, username="test-admin"):
            return self.client.put("/api/auth/shares/declined", json={"username": username, "declined": declined})

        self.assertEqual(decline(True, "nobody").status_code, 404)
        self.assertEqual(decline(True).json()["declinedByMe"], ["test-admin"])
        self._sign_in("test-admin")
        for names in ([], ["guest"]):
            shares = self.client.put("/api/auth/shares", json={"granteeUsernames": names}).json()
            self.assertEqual((shares["sharedByMe"], shares["declinedByOthers"]), (names, ["guest"]))
            self.assertEqual(shares["waitingForOthers"], [])
        self._sign_in("guest")
        self.assertEqual((get("/api/auth/me")["sharedWithMe"], listed(limit=500).keys() & whose.keys()), ([], {own["id"]}))
        self.assertEqual(get("/api/auth/shares")["offeredToMe"], [])
        self.assertEqual(self.client.get(f"/api/posts/{theirs['id']}").status_code, 404)
        self.assertEqual(decline(False).json()["sharedWithMe"], ["test-admin"])
        self.assertEqual(listed(limit=500).keys() & whose.keys(), set(whose))

        # Once it is no longer shared, naming the library shows nothing of it.
        self._sign_in("test-admin")
        self.client.put("/api/auth/shares", json={"granteeUsernames": []})
        self._sign_in("guest")
        self.assertEqual(listed(library="user:test-admin"), {})
        self.assertEqual(suggested("user:test-admin"), [])

    def test_a_tag_name_in_two_libraries_means_your_own(self):
        self.client.post("/api/tags", json={"name": "in_both", "category": "artist"})
        self.client.put("/api/auth/shares", json={"granteeUsernames": ["guest"]})
        # As from a version in which a share was seen at once: after the upgrade it still is.
        import sqlite3

        from app.core import settings
        from app.models import create_schema

        with contextlib.closing(sqlite3.connect(settings.database_path)) as database:
            database.execute("ALTER TABLE library_shares DROP COLUMN accepted")
        self.client.portal.call(create_schema)
        self._sign_in("guest")
        self.assertEqual(self.client.get("/api/auth/me").json()["sharedWithMe"], ["test-admin"])
        self.client.post("/api/tags", json={"name": "in_both", "category": "character"})
        seen = self.client.get("/api/tags/in_both").json()["category"]
        self._sign_in("test-admin")
        self.client.put("/api/auth/shares", json={"granteeUsernames": []})
        self.assertEqual(seen, "character")

    def test_a_pool_holds_each_post_once_in_the_order_given(self):
        first, second = self._upload_image_post(), self._upload_image_post()
        created = self.client.post("/api/pools", json={"name": "comic", "description": "pages"}).json()
        self.assertEqual((created["name"], created["postCount"]), ("comic", 0))
        path = f"/api/pools/{created['id']}"

        def posts():
            return [post["id"] for post in self.client.get(path).json()["posts"]]

        self.client.post(f"{path}/posts", json={"postIds": [first["id"], second["id"], first["id"]]})
        self.assertEqual(posts(), [first["id"], second["id"]])
        self.client.put(f"{path}/reorder", json={"postIds": [second["id"], first["id"]]})
        self.assertEqual(posts(), [second["id"], first["id"]])
        renamed = self.client.put(path, json={"name": "comic 2"}).json()
        self.assertEqual((renamed["name"], renamed["description"], renamed["postCount"]), ("comic 2", "pages", 2))
        self.client.delete(f"{path}/posts/{second['id']}")
        self.assertEqual(posts(), [first["id"]])
        listed = self.client.get("/api/pools", params={"q": "comic 2"}).json()
        self.assertEqual((listed["total"], [pool["postCount"] for pool in listed["results"]]), (1, [1]))

    def test_a_deleted_post_leaves_its_pools_until_it_is_restored(self):
        kept, deleted = self._upload_image_post(), self._upload_image_post()
        pool = self.client.post("/api/pools", json={"name": "with a gap"}).json()
        path = f"/api/pools/{pool['id']}"
        self.client.post(f"{path}/posts", json={"postIds": [kept["id"], deleted["id"]]})

        def shown():
            one = self.client.get(path).json()
            listed = self.client.get("/api/pools", params={"q": "with a gap"}).json()["results"][0]
            renamed = self.client.put(path, json={"description": "x"}).json()
            return [post["id"] for post in one["posts"]], {one["postCount"], listed["postCount"], renamed["postCount"]}

        self.client.delete(f"/api/posts/{deleted['id']}")
        self.assertEqual(shown(), ([kept["id"]], {1}))
        # The phone app sends a pool's whole list back when it edits one, so it is still told of both.
        changes = self.client.get("/api/sync/changes", params={"limit": 2000}).json()["changes"]
        synced = next(change["data"] for change in changes if change["key"] == pool["uuid"])
        self.assertEqual(synced["postSha256s"], [kept["sha256"], deleted["sha256"]])
        self.client.post(f"/api/posts/{deleted['id']}/restore")
        self.assertEqual(shown(), ([kept["id"], deleted["id"]], {2}))

    def test_an_edit_answers_with_the_new_tags(self):
        post = self._upload_image_post(tags=["before"])
        self.assertEqual(self.client.put(f"/api/posts/{post['id']}", json={"tags": ["after"]}).json()["tags"], ["after"])

    def test_an_edit_of_some_tags_leaves_the_others_as_they_are_by_now(self):
        for name in ("edited_cat", "edited_dog", "edited_animal"):
            self.client.post("/api/tags", json={"name": name})
        self.client.post("/api/tag-aliases", json={"alias": "feline", "target": "edited_cat"})
        self.client.post("/api/tag-implications", json={"antecedent": "edited_dog", "consequent": "edited_animal"})
        post = self._upload_image_post(tags=["edited_cat", "edited_old"])
        path = f"/api/posts/{post['id']}"
        # While somebody has the page open, a job adds a tag.
        self.client.post("/api/posts/bulk-update", json={"postIds": [post["id"]], "tagMode": "add", "tags": ["meanwhile"]})
        body = {"addTags": ["edited_dog", "Drawn By Me", "edited_old"], "removeTags": ["feline", "not_there"],
                "tagCategories": {"drawn_by_me": "artist"}, "tagDisplayNames": {"drawn_by_me": "drawn by (me)"}}
        changed = self.client.put(path, json=body).json()
        self.assertEqual(set(changed["tags"]), {"edited_old", "meanwhile", "edited_dog", "edited_animal", "drawn_by_me"})
        (drawn,) = [tag for tag in changed["tagDetails"] if tag["name"] == "drawn_by_me"]
        self.assertEqual(drawn["category"], "artist")
        counts = {name: self.client.get(f"/api/tags/{name}").json()["usageCount"] for name in ("edited_cat", "edited_old", "edited_dog")}
        self.assertEqual(counts, {"edited_cat": 0, "edited_old": 1, "edited_dog": 1})

        self.assertEqual(self.client.put(path, json={"removeTags": ["edited_dog"]}).json()["tags"].count("edited_dog"), 0)
        now = self.client.get(path).json()
        for both in ({"addTags": ["x"]}, {"removeTags": []}):
            self.assertEqual(self.client.put(path, json={"tags": ["y"], **both}).status_code, 422)
        self.assertEqual(self.client.get(path).json(), now)

    def test_a_selection_can_be_of_any_size(self):
        post = self._upload_image_post(tags=["selected"])["id"]
        pool = self.client.post("/api/pools", json={"name": "Large"}).json()["id"]
        selected = [post, *range(10**6, 10**6 + 40_000)]  # more than one statement takes; all but one are gone
        changed = self.client.post(
            "/api/posts/bulk-update", json={"postIds": selected, "tagMode": "add", "tags": ["with_many"], "safety": "sketchy"}
        )
        self.assertEqual((changed.status_code, changed.json()), (200, {"updated": 1}))
        now = self.client.get(f"/api/posts/{post}").json()
        self.assertEqual((set(now["tags"]), now["safety"]), ({"selected", "with_many"}, "sketchy"))
        self.assertEqual(self.client.post(f"/api/pools/{pool}/posts", json={"postIds": selected}).status_code, 200)
        self.assertEqual([each["id"] for each in self.client.get(f"/api/pools/{pool}").json()["posts"]], [post])
        smaller = self.client.post("/api/posts/bulk-optimize", json={"postIds": selected, "imageMaxDimension": 1000})
        self.assertEqual((smaller.status_code, smaller.json()["processed"]), (200, 1))
        deleted = self.client.post("/api/posts/bulk-delete", json={"postIds": selected})
        self.assertEqual((deleted.status_code, deleted.json()), (200, {"deleted": 1}))

    def test_an_edit_of_many_posts_that_is_cut_off_leaves_no_post_half_changed(self):
        from app.library import editing

        def broken_off(which, *, times=[]):
            times.append(which)
            if len(times) == 2:
                raise RuntimeError("cut off")
            return log_posts(which)

        def told():
            changes = self.client.get("/api/sync/changes", params={"since": cursor}).json()["changes"]
            return [change["key"] for change in changes if change["type"] == "post"]

        def state():
            now = [self.client.get(f"/api/posts/{post['id']}").json() for post in posts]
            return [(sorted(post["tags"]), post["safety"]) for post in now]

        log_posts = editing.log_posts
        posts = [self._upload_image_post(tags=["many_old", "many_kept"]) for _ in range(5)]
        cursor = self.client.get("/api/sync/changes", params={"limit": 1000}).json()["cursor"]
        ids, hashes = [post["id"] for post in posts], [post["sha256"] for post in posts]
        change = {"postIds": ids[::-1], "tagMode": "replace", "tags": ["many_kept", "many_new"], "safety": "sketchy"}
        before, after = (["many_kept", "many_old"], "safe"), (["many_kept", "many_new"], "sketchy")
        with mock.patch.object(editing, "_PORTION", 2):
            with mock.patch.object(editing, "log_posts", broken_off), self.assertRaisesRegex(RuntimeError, "cut off"):
                self.client.post("/api/posts/bulk-update", json=change)
            self.assertEqual((state(), told()), ([after] * 2 + [before] * 3, hashes[:2]))
            self.assertEqual(self.client.post("/api/posts/bulk-update", json=change).json(), {"updated": 5})
        self.assertEqual((state(), told()), ([after] * 5, hashes))
        counts = [self.client.get(f"/api/tags/{name}").json()["usageCount"] for name in ("many_old", "many_kept", "many_new")]
        self.assertEqual(counts, [0, 5, 5])

        cursor = self.client.get("/api/sync/changes", params={"limit": 1000}).json()["cursor"]
        self.client.post("/api/posts/bulk-delete", json={"postIds": ids[::-1]})
        self.assertEqual(told(), hashes)

    def test_a_deleted_post_is_not_found(self):
        post = self._upload_image_post()
        self.client.delete(f"/api/posts/{post['id']}")
        for method, path, body in (
            ("GET", "notes", None),
            ("POST", "notes", {"x": 1, "y": 1, "width": 5, "height": 5, "text": "t"}),
            ("GET", "comments", None),
            ("POST", "comments", {"text": "t"}),
            ("POST", "favorite", None),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(self._status(method, f"/api/posts/{post['id']}/{path}", body), 404)

    def test_missing_similarity_hashes_are_filled_on_request(self):
        first, second = self._upload_image_post(), self._upload_image_post()
        similar = f"/api/posts/{first['id']}/similar"

        async def forget_hashes():
            from sqlalchemy import update

            from app.core import async_session
            from app.models import Post

            async with async_session() as session:
                await session.execute(update(Post).where(Post.id.in_([first["id"], second["id"]])).values(phash=None))
                await session.commit()

        asyncio.run(forget_hashes())
        self.assertEqual(self.client.get(similar).json()["results"], [])

        def fill():
            self.client.post("/api/posts/similarity/backfill")
            deadline = time.monotonic() + 10
            while (status := self.client.get("/api/posts/similarity/backfill").json())["job"]["status"] == "running":
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            return status["job"]["status"], status["job"]["updated"], status["missing"]

        # Another account neither counts nor hashes them, and does not see the owner's job.
        self._sign_in("guest")
        self.assertEqual(self.client.get("/api/posts/similarity/backfill").json(), {"job": None, "missing": 0})
        self.assertEqual(fill(), ("completed", 0, 0))
        self._sign_in("test-admin")
        self.assertEqual(fill(), ("completed", 2, 0))
        # Flat images all hash alike.
        self.assertIn(second["id"], [item["post"]["id"] for item in self.client.get(similar).json()["results"]])

    def test_an_upgraded_database_gets_its_tag_counts_right(self):
        self._upload_image_post(tags=["counted_twice"])

        async def start_with_the_old_version_s_counts():
            from sqlalchemy import text

            from app.core import async_session
            from app.models import create_schema

            async with async_session() as session:
                await session.execute(text("UPDATE tags SET usage_count = 7 WHERE name = 'counted_twice'"))
                await session.execute(text("PRAGMA user_version = 0"))
                await session.commit()
            await create_schema()

        asyncio.run(start_with_the_old_version_s_counts())
        self.assertEqual(self.client.get("/api/tags/counted_twice").json()["usageCount"], 1)

    def test_or_joins_any_number_of_tags_and_filters(self):
        ids = {name: self._upload_image_post(tags=[name])["id"] for name in ("or_a", "or_b", "or_c")}
        deleted = self._upload_image_post(tags=["or_a", "or_c"])
        self.client.delete(f"/api/posts/{deleted['id']}")
        for query, names in (
            ("or_a OR or_b", "ab"),
            ("or_a OR or_b OR or_c", "abc"),
            ("or_a OR or_b OR or_c -or_b", "ac"),
            ("type:gif OR or_c", "c"),
            ("or_c OR type:gif", "c"),
            # A negated term is joined like any other: no A, or a B.
            ("-or_a OR or_b or_a", ""),
            ("-or_a OR or_b", "bc"),
            ("or_a OR -or_b", "ac"),
            ("or_a OR -safety:safe", "a"),
            ("or_a -or_b -safety:unsafe", "a"),
            ("!! OR or_b", "b"),
        ):
            with self.subTest(query=query):
                found = [post["id"] for post in self.client.get("/api/posts", params={"q": query}).json()["results"]]
                of_these = sorted({*found} & {*ids.values(), deleted["id"]})  # other tests' posts have no such tag either
                self.assertEqual(of_these, [ids[f"or_{letter}"] for letter in names])

    def test_hidden_ratings_stay_hidden_whatever_is_searched(self):
        from app.library.routes import posts as routes

        safe, sketchy, unsafe = (
            self._upload_image_post(tags=["rated"], safety=safety)["id"] for safety in ("safe", "sketchy", "unsafe")
        )

        def found(**search):
            return {post["id"] for post in self.client.get("/api/posts", params=search).json()["results"]} & {safe, sketchy, unsafe}

        everything = {safe, sketchy, unsafe}
        for query in ("", "rated", "rated OR safety:unsafe", "-other OR rated", "-rated OR safety:sketchy OR safety:unsafe OR rated"):
            with self.subTest(query=query):
                self.assertEqual(found(q=query), everything)
                self.assertEqual(found(q=query, hide="unsafe"), {safe, sketchy})
                self.assertEqual(found(q=query, hide="sketchy,unsafe"), {safe})
                beside = self.client.get(f"/api/posts/{safe}/neighbors", params={"q": query, "hide": "sketchy,unsafe", "order": "asc"})
                self.assertIsNone(beside.json()["next"])
        self.assertEqual(self.client.get(f"/api/posts/{safe}/neighbors", params={"q": "rated", "order": "asc"}).json()["next"], sketchy)
        with mock.patch.object(routes, "load_options", return_value=SimpleNamespace(semanticSearchEnabled=True)):
            self.assertEqual((found(q="rated"), found(q="rated", hide="safe")), (everything, {sketchy, unsafe}))
        # As older clients say it.
        self.assertEqual(found(q="rated -safety:sketchy -safety:unsafe"), {safe})
        for wrong in ("explicit", "safe,", "safe unsafe", ",", "Unsafe"):
            for path in ("/api/posts", f"/api/posts/{safe}/neighbors"):
                self.assertEqual(self.client.get(path, params={"hide": wrong}).status_code, 422, wrong)

    def test_pages_and_neighbors_walk_a_search_in_the_same_order(self):
        # All the same size, so sorting by width leaves the order to the ids.
        ids = [self._upload_image_post(tags=["walked"] + ["skipped"] * (n == 2))["id"] for n in range(6)]
        del ids[2]
        for sort in ("date", "width"):
            for order, expected in (("asc", ids), ("desc", ids[::-1])):
                with self.subTest(sort=sort, order=order):
                    view = {"q": "walked -skipped", "sort": sort, "order": order}
                    pages = [
                        self.client.get("/api/posts", params={**view, "limit": 2, "page": page}).json()
                        for page in (1, 2, 3, 4)
                    ]
                    self.assertEqual([post["id"] for page in pages for post in page["results"]], expected)
                    self.assertEqual([page["total"] for page in pages], [5, 5, 5, 5])
                    walked = [
                        self.client.get(f"/api/posts/{post_id}/neighbors", params=view).json() for post_id in expected
                    ]
                    self.assertEqual([step["next"] for step in walked], [*expected[1:], None])
                    self.assertEqual([step["prev"] for step in walked], [None, *expected[:-1]])

    def test_media_urls_cannot_climb_out_of_the_media_folder(self):
        post = self._upload_image_post()
        self.assertEqual(self.client.get(post["contentUrl"]).status_code, 200)
        self.assertEqual(self.client.get(post["thumbUrl"]).status_code, 200)
        subdir = post["sha256"][:2]
        # Starts with a hash the caller owns, then leaves for the database.
        for kind in ("posts", "thumbs"):
            climbing = f"/api/media/{kind}/{subdir}/{post['sha256']}%5c..%5c..%5c..%5cnekobooru.db"
            self.assertEqual(self.client.get(climbing).status_code, 404, kind)

    def test_a_thumbnail_made_again_replaces_the_browsers_copy(self):
        import regenerate_video_thumbnails as script

        from app.core import settings

        post = self._upload_image_post()
        picture = self.client.get(post["thumbUrl"]).content
        # As an older version made it.
        (settings.thumbs_dir / post["thumbUrl"].removeprefix("/api/media/thumbs/")).write_bytes(b"another picture")
        before = self.client.get(post["thumbUrl"])
        self.assertEqual((before.content, "immutable" in before.headers["cache-control"]), (b"another picture", True))
        cursor = self.client.get("/api/sync/changes").json()["cursor"]

        with contextlib.redirect_stdout(io.StringIO()):
            asyncio.run(script.regenerate_thumbnails(force=True, media_type="image"))
        remade = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertNotEqual(remade["thumbUrl"], post["thumbUrl"])
        self.assertEqual({**remade, "thumbUrl": None}, {**post, "thumbUrl": None})  # its date too
        self.assertEqual(self.client.get(remade["thumbUrl"]).content, picture)
        # Phones hear of it, and only of the post whose picture changed.
        changes = self.client.get("/api/sync/changes", params={"since": cursor}).json()["changes"]
        self.assertEqual([change["data"]["thumbUrl"] for change in changes], [remade["thumbUrl"]])

    def test_a_request_is_answered_while_something_else_writes(self):
        import sqlite3
        from contextlib import closing

        from app.core import settings

        with closing(sqlite3.connect(settings.database_path, isolation_level=None)) as other:
            other.execute("UPDATE sessions SET last_seen_at = '2020-01-01 00:00:00.000000'")
            other.execute("BEGIN IMMEDIATE")
            started = time.monotonic()
            self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
            self.assertLess(time.monotonic() - started, 4)  # did not wait for the writer
            other.execute("ROLLBACK")

    def test_an_update_of_the_web_app_is_seen_while_its_scripts_are_kept(self):
        import re

        page = self.client.get("/")
        self.assertEqual(page.headers["cache-control"], "no-cache")
        kept = {"If-None-Match": page.headers["etag"]}
        self.assertEqual(self.client.get("/posts/1", headers=kept).status_code, 304)

        script = re.search(r'src="(/assets/[^"]+[.]js)"', page.text)[1]
        plain = self.client.get(script, headers={"Accept-Encoding": "identity"})
        packed = self.client.get(script, headers={"Accept-Encoding": "gzip"})
        self.assertEqual(packed.headers["content-encoding"], "gzip")
        self.assertNotIn("content-encoding", plain.headers)
        self.assertEqual(packed.content, plain.content)
        for answer in (plain, packed):
            self.assertIn("immutable", answer.headers["cache-control"])
            self.assertIn("javascript", answer.headers["content-type"])

    def test_another_computer_gets_lists_compressed(self):
        from fastapi.testclient import TestClient

        post = self._upload_image_post(tags=[f"compressed_{number}" for number in range(40)])
        distant = TestClient(self.client.app, client=("192.168.1.20", 50000), cookies=dict(self.client.cookies))
        answer = distant.get("/api/posts")
        self.assertEqual(answer.headers["content-encoding"], "gzip")
        here = self.client.get("/api/posts")
        self.assertEqual(answer.json(), here.json())
        self.assertNotIn("content-encoding", here.headers)
        through_a_proxy_here = self.client.get("/api/posts", headers={"X-Forwarded-For": "192.168.1.20"})
        self.assertEqual(through_a_proxy_here.headers["content-encoding"], "gzip")
        self.assertNotIn("content-encoding", distant.get(post["contentUrl"]).headers)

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
        with mock.patch("app.library.stored_files.convert_video_to_gif", side_effect=slow_conversion):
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
