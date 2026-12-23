"""Deleted posts: what stays of them, what goes and when, and what an account has back of its room."""
import sqlite3
import time
import unittest
from contextlib import closing
from unittest.mock import patch

from media_files import picture
from server_library_support import ServerLibraryTestCase


class DeletedPostsTests(ServerLibraryTestCase):
    def _delete(self, person, post, days_ago=0):
        from app.core import settings

        self.assertEqual(person.delete(f"/api/posts/{post['id']}").status_code, 200)
        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute(
                "UPDATE posts SET deleted_at = datetime(deleted_at, ?) WHERE id = ?", (f"-{days_ago} days", post["id"])
            )
            database.commit()

    def _files(self, post):
        """Whether its file and its thumbnail are stored."""
        from app.media import original, thumbnail

        return [original(post["sha256"], post["extension"]).exists(), thumbnail(post["sha256"]).exists()]

    def _keep_for(self, days):
        chosen = self.client.put("/api/admin/deleted-posts", json={"days": days})
        self.assertEqual((chosen.status_code, chosen.json()), (200, {"days": days}), chosen.text)

    def _an_hour_later(self):
        from app.library.deleted_posts import remove_old_files

        self.client.portal.call(remove_old_files)

    def _restore(self, person, post):
        answer = person.post(f"/api/posts/{post['id']}/restore")
        return answer.status_code if answer.status_code == 200 else (answer.status_code, answer.json()["detail"]["code"])

    def test_the_files_of_deleted_posts_go_only_when_the_admin_says_after_how_long(self):
        shared = picture(next(self.colors))
        theirs, bens = self._added(self.ann, shared), self._added(self.ben, shared)
        old = self._added(self.ann, tags=["cat"], source="https://example.com/cat")
        self._added(self.ann, tags=["cat"])
        recent = self._added(self.ann)
        self.ann.post(f"/api/posts/{old['id']}/notes", json={"x": 0, "y": 0, "width": 1, "height": 1, "text": "private"})
        for post, days_ago in ((theirs, 10), (old, 10), (recent, 2)):
            self._delete(self.ann, post, days_ago)

        self.assertEqual(self.client.get("/api/admin/deleted-posts").json(), {"days": None})
        self._an_hour_later()
        self.assertEqual([self._files(post) for post in (theirs, old, recent)], [[True, True]] * 3)
        self.assertEqual(
            self.client.get("/api/admin/deleted-posts/preview?days=5").json(), {"posts": 2, "bytes": old["fileSize"]}
        )
        for method, path in (("GET", ""), ("PUT", ""), ("GET", "/preview?days=5")):
            answer = self.ann.request(method, f"/api/admin/deleted-posts{path}", json={"days": 1})
            self.assertEqual(answer.status_code, 403, path)

        self._keep_for(5)
        self.addCleanup(self._keep_for, None)
        entry = self.client.get("/api/admin/log").json()["entries"][0]
        self.assertEqual((entry["action"], entry["about"]), ("deleted_posts_kept", "5 days"))
        self._an_hour_later()
        self.assertEqual([self._files(post) for post in (theirs, old, recent)], [[True, True], [False, False], [True, True]])
        self.assertEqual(self.ben.get(bens["contentUrl"]).content, shared)
        self.assertEqual(self.ann.get(bens["contentUrl"]).status_code, 404)
        self.assertEqual(
            [self._restore(self.ann, post) for post in (theirs, old, recent)], [(410, "file_gone")] * 2 + [200]
        )

        # A phone still hears that it was deleted, and of nothing else.
        (mark,) = [change["data"] for change in self.ann.get("/api/sync/changes").json()["changes"]
                   if change["type"] == "post" and change["key"] == old["sha256"]]
        self.assertTrue(mark["deletedAt"])
        self.assertEqual((mark["tags"], mark["source"], mark["originalName"], mark["filename"]), ([], None, None, ""))
        self.assertNotIn("private", self.ann.get("/api/sync/changes").text)
        self.assertEqual(self.ann.get("/api/tags?q=cat").json()["results"][0]["usageCount"], 1)
        # Nor does anybody write on it again.
        self.assertEqual(self.ann.put(f"/api/posts/{old['id']}", json={"tags": ["dog"]}).status_code, 404)
        change = {"type": "post", "sha256": old["sha256"], "tags": ["dog"]}
        (pushed,) = self.ann.post("/api/sync/push", json={"changes": [change]}).json()["results"]
        self.assertEqual(pushed["status"], "error")

        again = self._added(self.ann, shared)
        self.assertEqual((self._files(again), self.ann.get(again["contentUrl"]).content), ([True, True], shared))

    def test_a_file_whose_removal_was_cut_off_goes_an_hour_later(self):
        from app.library.tidying import tidy

        async def killed(*_files):
            pass

        post = self._added(self.ann)
        self._delete(self.ann, post)
        with patch("app.library.deleted_posts.remove_unused_files", killed):
            self.assertGreaterEqual(self.ann.post("/api/account/deleted-posts/remove").json()["removed"], 1)
        self.assertEqual(self._files(post), [True, True])
        self.client.portal.call(tidy)
        self.assertEqual(self._files(post), [False, False])

        self._allow(self.ann)
        self._choose("gallery", removeMetadata=True)
        taken_down, moved = self._added(self.client), self._added(self.ann, self._photo("Paris"), library="mine")
        smaller = self._added(self.ann, picture(next(self.colors), (300, 300)), library="mine")
        with patch("app.library.take_down.remove_unused_file", killed), \
                patch("app.library.moving.remove_unused_file", killed), \
                patch("app.library.posts.remove_unused_file", killed):
            for person, path, body in (
                (self.client, f"/api/admin/posts/{taken_down['id']}/remove", {}),
                (self.ann, "/api/posts/to-server-library", {"postIds": [moved["id"]]}),
                (self.ann, "/api/posts/bulk-optimize", {"postIds": [smaller["id"]], "imageMaxDimension": 100}),
            ):
                self.assertEqual(person.post(path, json=body).status_code, 200, path)
        left = (taken_down, moved, smaller)
        self.assertEqual([self._files(post) for post in left], [[True, True]] * 3)
        self.client.portal.call(tidy)
        self.assertEqual([self._files(post) for post in left], [[False, False]] * 3)
        for post in (moved, smaller):
            self.assertEqual(self._files(self.ann.get(f"/api/posts/{post['id']}").json()), [True, True])

    def test_a_deleted_post_counts_until_its_owner_removes_it_for_good(self):
        def storage(person):
            return person.get("/api/account/storage").json()

        self.ann.post("/api/account/deleted-posts/remove")
        before, content = storage(self.ann)["used"], picture(next(self.colors), (90, 90))
        post, others = self._added(self.ann, content), self._added(self.ben)
        for person, each in ((self.ann, post), (self.ben, others)):
            self._delete(person, each)
        self.assertEqual(
            storage(self.ann), {"used": before + len(content), "limit": None, "deleted": len(content)}
        )
        self.client.patch(f"/api/auth/users/{self.ann.user_id}", json={"storageLimit": before + len(content)})
        self.addCleanup(self.client.patch, f"/api/auth/users/{self.ann.user_id}", json={"storageLimit": None})
        token = picture(next(self.colors))
        full = self.ann.post("/api/uploads", files={"content": ("a.png", token)})
        self.assertEqual(self._refusal(full), "storage_limit_reached")

        removed = self.ann.post("/api/account/deleted-posts/remove").json()
        self.assertEqual(removed, {"removed": 1, "bytes": len(content)})
        self.assertEqual(storage(self.ann), {"used": before, "limit": before + len(content), "deleted": 0})
        for _ in range(100):
            if self._files(post) == [False, False]:
                break
            time.sleep(0.02)
        self.assertEqual((self._files(post), self._files(others)), ([False, False], [True, True]))
        self.assertEqual((self._restore(self.ann, post), self._restore(self.ben, others)), ((410, "file_gone"), 200))
        self._added(self.ann, token)

    def test_what_an_admin_deleted_is_not_erased_by_adding_the_file_again(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        content = picture(next(self.colors))
        post = self._added(self.ann, content, library="server", tags=["kept"])
        mine = self._added(self.ann, content)
        self._delete(self.client, post)
        for how, add in self._every_way_to_add(self.ann, content):
            self.assertEqual(add(library="server"), (None, "deleted_by_admin"), how)
        moved = self.ann.post("/api/posts/to-server-library", json={"postIds": [mine["id"]]}).json()
        self.assertEqual(moved, {"moved": 0, "skipped": [{"postId": mine["id"], "reason": "deleted_by_admin"}]})
        # Whoever may restore it is told that it is there.
        asked = self._add(self.client, content, library="server")
        self.assertEqual((asked.status_code, asked.json()["detail"]["postId"]), (409, post["id"]))
        self.assertEqual(self._restore(self.client, post), 200)
        self.assertEqual(self.ann.get(f"/api/posts/{post['id']}").json()["tags"], ["kept"])

    def test_what_an_admin_deleted_stays_out_when_its_file_is_long_gone(self):
        self._choose("gallery", removeMetadata=True)
        for person in (self.ann, self.ben):
            self._allow(person)
            self.addCleanup(self._allow, person, False)
        photo = self._photo("Anns roof")
        by_admin, by_ann = self._added(self.ann, photo, library="server"), picture(next(self.colors))
        stored = self.ann.get(by_admin["contentUrl"]).content
        self.assertNotEqual(stored, photo)
        self._delete(self.client, by_admin, days_ago=31)
        self._delete(self.ann, self._added(self.ann, by_ann, library="server"), days_ago=31)
        self._keep_for(30)
        self.addCleanup(self._keep_for, None)
        self._an_hour_later()
        self.assertEqual(self._files(by_admin), [False, False])

        for removes in (True, False):
            self._choose("gallery", removeMetadata=removes)
            for content in (photo, stored):
                for how, add in self._every_way_to_add(self.ann, content):
                    self.assertEqual(add(library="server"), (None, "deleted_by_admin"), (how, removes))
        self._added(self.ann, photo)  # her own library is hers
        self._added(self.ben, by_ann, library="server")  # what Ann deleted herself is nobody's to keep out
        # An admin may want it back.
        self.assertTrue(self._sees(self.ben, self._added(self.client, photo, library="server")))

    def test_what_somebody_else_deleted_is_not_a_contributors_to_restore_or_remove(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        self.ann.post("/api/account/deleted-posts/remove")
        by_admin, by_ann, later = (self._added(self.ann, library="server") for _ in range(3))

        def storage():
            of_all = {user["id"]: user["storageUsed"] for user in self.client.get("/api/auth/users").json()}
            own = self.ann.get("/api/account/storage").json()
            self.assertEqual(own["used"], of_all[self.ann.user_id])
            return own["used"], own["deleted"]

        used, _ = storage()
        self._delete(self.client, by_admin)
        self.assertEqual(storage(), (used - by_admin["fileSize"], 0))
        self._delete(self.ann, by_ann)
        self.assertEqual(storage(), (used - by_admin["fileSize"], by_ann["fileSize"]))

        def restored(person, post):
            return person.post(f"/api/posts/{post['id']}/restore").status_code

        self.assertEqual([restored(self.ann, post) for post in (by_admin, by_ann)], [404, 200])
        self._delete(self.ann, by_ann)
        self.assertEqual(self.ann.get("/api/account/storage").json()["deleted"], by_ann["fileSize"])
        self.assertEqual(self.ann.post("/api/account/deleted-posts/remove").json()["removed"], 1)
        self.assertEqual(restored(self.client, by_admin), 200)
        self.assertEqual(storage(), (used - by_ann["fileSize"], 0))

        # Nor their own once they may no longer change what they added.
        self._delete(self.ann, later)
        self._allow(self.ann, False)
        self.assertEqual(self.ann.post("/api/account/deleted-posts/remove").json()["removed"], 0)
        self.assertEqual([restored(person, later) for person in (self.ann, self.gallery)], [404, 200])


if __name__ == "__main__":
    unittest.main()
