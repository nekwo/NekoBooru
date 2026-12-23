"""The library everybody on the server sees: choosing it, seeing it, adding to it and changing it."""
import hashlib
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, patch
from zipfile import ZipFile

from PIL import Image

from media_files import picture
from needed_tools import needs_ffmpeg
from server_library_support import ServerLibraryTestCase


class ServerLibraryTests(ServerLibraryTestCase):
    def test_everybody_sees_the_chosen_library_and_no_other(self):
        shown, private = self._added(self.gallery, tags=["shown_word"]), self._added(self.ben, tags=["private_word"])
        self.assertEqual(self.client.get("/api/admin/server-library/preview?name=ben").json(), {
            "posts": self.ben.get("/api/posts?library=mine").json()["total"],
        })

        me = self.ann.get("/api/auth/me").json()
        self.assertEqual((me["serverLibrary"]["name"], me["sharedWithMe"]), ("gallery", ["gallery"]))
        for person, may_add in ((self.ann, False), (self.client, True), (self.gallery, True)):
            me = person.get("/api/auth/me").json()
            self.assertEqual((me["serverLibrary"]["mayAdd"], me["may"]["addToServerLibrary"]), (may_add, may_add))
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
            self._sign_in("gallery")
        self.assertTrue(self._sees(self.ann, shown))
        self._choose(None)
        self.assertFalse(self._sees(self.ann, shown))

    def _writes(self, post):
        """Every way to change a post that needs no AI: what was refused has to answer 404 or reach nothing."""
        path, one = f"/api/posts/{post['id']}", {"postIds": [post["id"]]}
        note = {"x": 1, "y": 1, "width": 5, "height": 5, "text": "here"}
        return [
            ("PUT", path, {"tags": ["changed_word"], "source": "https://example.com/changed"}, None),
            ("POST", f"{path}/notes", note, None),
            ("POST", f"{path}/comments", {"text": "said"}, None),
            ("POST", f"{path}/ai-analysis/manual", {"description": "described"}, None),
            ("POST", "/api/posts/bulk-update", {**one, "safety": "sketchy"}, {"updated": 0}),
            ("POST", "/api/posts/bulk-optimize", {**one, "imageMaxDimension": 4}, 0),
            ("POST", "/api/posts/bulk-delete", one, {"deleted": 0}),
            ("POST", f"{path}/restore", None, None),
            ("DELETE", path, None, None),
            ("POST", f"{path}/restore", None, None),
        ]

    def _changed(self, person, post):
        """Which of the writes reached the post."""
        reached = []
        for method, path, body, nothing in self._writes(post):
            answer = person.request(method, path, json=body)
            if nothing is None:
                self.assertIn(answer.status_code, (200, 404), answer.text)
                reached.append(answer.status_code == 200)
            else:
                self.assertEqual(answer.status_code, 200, answer.text)
                reached.append((answer.json()["processed"] if nothing == 0 else answer.json()) != nothing)
        return reached

    def test_an_admin_changes_any_post_in_it_and_everybody_else_none(self):
        post = self._added(self.gallery, tags=["first_word"])
        everything = [True] * len(self._writes(post))
        self.assertNotIn(True, self._changed(self.ann, post))
        self.assertEqual(self._sees(self.ann, post), True)
        for person, whose in (
            (self.ann, ("gallery", False, True)), (self.client, ("gallery", True, True)), (self.gallery, (None, True, True))
        ):
            seen = [person.get(f"/api/posts/{post['id']}").json()]
            seen += [found for found in person.get("/api/posts?library=server").json()["results"] if found["id"] == post["id"]]
            self.assertEqual([(p["sharedBy"], p["canEdit"], p["inServerLibrary"]) for p in seen], [whose] * 2)
        self.assertEqual(self._changed(self.client, post), everything)
        deleted = self.client.get("/api/admin/log").json()["entries"][0]
        self.assertEqual((deleted["action"], deleted["about"]), ("server_posts_deleted", f"#{post['id']}"))
        self.assertEqual(self.gallery.get("/api/tags/changed_word").json()["usageCount"], 1)

        private = self._added(self.ben)
        self.assertNotIn(True, self._changed(self.client, private))
        self._choose(None)
        self.assertNotIn(True, self._changed(self.client, post))

    def test_contributors_add_to_it_and_change_only_what_they_added(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        self._added(self.gallery, tags=["known_word"], tagCategories={"known_word": "artist"})
        mine = self._added(self.ann, library="server", tags=["known_word", "anns_word"])
        self.assertEqual((mine["sharedBy"], mine["addedBy"], mine["canEdit"]), ("gallery", "ann", True))
        self.assertEqual(self._added(self.ann)["inServerLibrary"], False)  # her own library stays the default
        # The tags are the library's: used by its name, not copied from hers.
        self.assertEqual(self.gallery.get("/api/tags/anns_word").json()["usageCount"], 1)
        details = {tag["name"]: tag["category"] for tag in mine["tagDetails"]}
        self.assertEqual(details["known_word"], "artist")

        theirs = self._added(self.client, library="server")
        self.assertEqual(self.ann.get(f"/api/posts/{theirs['id']}").json()["canEdit"], False)
        everything = [True] * len(self._writes(mine))
        self.assertEqual(self._changed(self.ann, mine), everything)
        self.assertNotIn(True, self._changed(self.ann, theirs))
        self.assertNotIn(True, self._changed(self.ben, mine))

        self._allow(self.ann, False)
        self.assertNotIn(True, self._changed(self.ann, mine))
        self.assertTrue(self._sees(self.ann, mine))
        self.assertEqual(self._changed(self.client, mine), everything)

        # Deleted, its picture is there only for who may change the post.
        def pictures(person):
            return [person.get(theirs[url]).status_code for url in ("contentUrl", "thumbUrl")]

        self.assertEqual(pictures(self.ann), [200, 200])
        self.client.delete(f"/api/posts/{theirs['id']}")
        self.assertEqual([pictures(person) for person in (self.gallery, self.client, self.ann)], [[200] * 2] * 2 + [[404] * 2])

    def test_every_way_to_add_goes_where_it_may(self):
        from app.core import SettingsManager, settings

        def outcome(person, **library):
            found = {}
            for how, add in self._every_way_to_add(person):
                post_id, refused = add(**library)
                post = person.get(f"/api/posts/{post_id}").json() if post_id else {}
                found[how] = refused or ("server" if post["inServerLibrary"] else "mine")
            self.assertEqual(len(set(found.values())), 1, found)
            return found["post"]

        self.assertEqual(outcome(self.ben, library="server"), "server_library_closed")
        self.assertEqual(outcome(self.ben), "mine")
        self.assertEqual(outcome(self.client, library="server"), "server")
        before = self._added(self.ben)

        SettingsManager(settings.config_file).set_booru_search_settings({"enabled": True})
        self._added(self.ben, tags=["danbooru_71"])
        self._added(self.gallery, tags=["danbooru_72"])

        def on_boorus(**library):
            lookup = {"keys": ["danbooru:71", "danbooru:72"], **library}
            found = self.ben.post("/api/booru-search/in-library", json=lookup).json()["found"]
            return [found[key]["shared"] for key in lookup["keys"]]

        self.assertEqual(on_boorus(), [False, True])
        self._choose("gallery", everyoneShares=True)
        self.assertEqual(on_boorus(), [True, False])  # what an import would find there already
        me = self.ben.get("/api/auth/me").json()["serverLibrary"]
        self.assertEqual((me["mayAdd"], me["mustAdd"]), (True, True))
        self.assertEqual(outcome(self.ben), "server")
        self.assertEqual(outcome(self.ben, library="mine"), "must_share")
        self.assertEqual(outcome(self.client), "mine")  # admins choose
        self.assertEqual(outcome(self.client, library="server"), "server")
        self.assertFalse(self._sees(self.ann, before))

        self._choose(None)
        self.assertEqual(outcome(self.ben), "mine")
        self.assertEqual(outcome(self.client, library="server"), "server_library_closed")

    def test_a_job_asks_again_when_it_runs(self):
        from app.library import create_post

        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)

        async def once_the_admin_took_it_back(*args):
            self._allow(self.ann, False)
            return await create_post(*args)

        content = picture(next(self.colors))
        made = self.ann.post(
            "/api/upload-jobs", json={"kind": "local", "filename": "a.png", "size": len(content), "library": "server"}
        ).json()
        path = f"/api/upload-jobs/{made['id']}"
        ready = self.ann.put(f"{path}/content", content=content).json()
        with patch("app.uploads.publish.create_post", once_the_admin_took_it_back):
            self.ann.post(f"{path}/publish", json={"artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"]})
            job = self._wait_for_job(self.ann, path)
        self.assertEqual((job["status"], job["error"]["code"]), ("failed", "server_library_closed"))

    def test_a_photo_does_not_tell_everybody_where_it_was_taken(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        photo = self._photo("Anns garden")
        own = self._added(self.ann, photo)
        self.assertEqual(self.ann.get(own["contentUrl"]).content, photo)  # what is private is never touched

        shown = self._added(self.ann, photo, library="server")
        stored = self.ben.get(shown["contentUrl"]).content
        self.assertNotIn(b"Anns garden", stored)
        self.assertEqual((shown["sha256"], shown["fileSize"]), (hashlib.sha256(stored).hexdigest(), len(stored)))
        self.assertEqual((shown["width"], shown["height"]), (20, 40))
        for again in (photo, stored):
            self.assertEqual(self._add(self.ann, again, library="server").json()["detail"]["postId"], shown["id"])

        # What it was before finds it, but only for who may change it: the others are not told that this was it.
        md5, sha256 = hashlib.md5(photo).hexdigest(), hashlib.sha256(photo).hexdigest()
        for query in (md5, f"md5:{md5}", sha256, f"sha256:{sha256[:16]}"):
            for person, found in ((self.ann, [shown["id"]]), (self.client, [shown["id"]]), (self.ben, [])):
                page = person.get("/api/posts", params={"q": query, "library": "user:gallery"}).json()["results"]
                self.assertEqual([post["id"] for post in page], found, query)
        self.client.put("/api/settings/booru-search", json={"enabled": True})
        self.addCleanup(self.client.put, "/api/settings/booru-search", json={"enabled": False})
        with patch("app.boorus.exact_matches.get_json", AsyncMock(return_value=None)):
            looked_for = [person.get(f"/api/posts/{shown['id']}/online-matches").json()["md5"] for person in (self.ann, self.ben)]
        self.assertEqual(looked_for, [md5, hashlib.md5(stored).hexdigest()])

        # An upload job keeps what it was sent: publishing it can be tried again.
        sent = self._photo("Anns gate")
        path = f"/api/upload-jobs/{self.ann.post('/api/upload-jobs', json={'kind': 'local', 'filename': 'a.jpg'}).json()['id']}"
        ready = self.ann.put(f"{path}/content", content=sent).json()
        artifact = ready["artifacts"][0]
        self.ann.post(
            f"{path}/publish", json={"artifactId": artifact["id"], "revision": ready["revision"], "library": "server"}
        )
        post = self.ann.get(f"/api/posts/{self._wait_for_job(self.ann, path)['resultPostId']}").json()
        self.assertNotIn(b"Anns gate", self.ben.get(post["contentUrl"]).content)
        self.assertEqual(self.ann.get(artifact["contentUrl"]).content, sent)

        # An admin may want to keep it. The photo is known all the same.
        self._choose("gallery", removeMetadata=False)
        self.assertEqual(self._add(self.ann, photo, library="server").json()["detail"]["postId"], shown["id"])
        kept = self._photo("The old mill")
        self.assertEqual(self.ben.get(self._added(self.ann, kept, library="server")["contentUrl"]).content, kept)

    def test_an_upload_stays_as_it_was_sent_until_there_is_a_post_or_never_will_be(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        self.ann.delete("/api/uploads/left-over")

        def upload(content):
            return self.ann.post("/api/uploads", files={"content": ("a.jpg", content)}).json()["token"]

        def save(token):
            answer = self.ann.post("/api/posts", json={"contentToken": token, "autoTag": False, "library": "server"})
            return answer.status_code, answer.json()

        def files_waiting():
            from app.core import settings

            return self.ann.get("/api/uploads/left-over").json()["count"], sum(1 for _ in settings.uploads_dir.glob("*.jpg"))

        photo = self._photo("Anns boat")
        token = upload(photo)
        for trouble in ("place_file", "make_thumbnail_in_turn"):  # both after its details were taken out
            with patch(f"app.library.posts.{trouble}", side_effect=OSError("disk full")):
                self.assertEqual(save(token)[0], 500)
            self.assertEqual(self.ann.get(f"/api/uploads/{token}/content").content, photo)
            self.assertEqual(files_waiting(), (1, 1))
        status, post = save(token)
        self.assertEqual(status, 200, post)
        self.assertNotIn(b"Anns boat", self.ben.get(post["contentUrl"]).content)
        self.assertEqual(files_waiting(), (0, 0))

        self.assertEqual(save(upload(photo))[1]["detail"]["code"], "duplicate_post")
        self.client.post(f"/api/admin/posts/{post['id']}/remove", json={"block": True})
        self.assertEqual(save(upload(photo))[1]["detail"]["code"], "file_blocked")
        self.assertEqual(files_waiting(), (0, 0))

    @needs_ffmpeg
    def test_videos_an_older_version_cleaned_half_are_cleaned_once(self):
        from sqlalchemy import text

        from app.core import DiskFull, get_engine
        from app.library import run_backfill

        def as_it_was(source, target, _extension):
            """What an older version made of a video: with its subtitles."""
            shutil.copyfile(source, target)
            with open(target, "ab") as file:
                file.write(b"\0\0\0\x08free")

        async def not_repaired():
            async with get_engine().begin() as conn:
                await conn.execute(text("PRAGMA user_version = 7"))
                await conn.execute(text("DELETE FROM videos_to_clean"))

        def add(person, content, **body):
            token = person.post("/api/uploads", files={"content": ("a.mp4", content)}).json()["token"]
            return person.post("/api/posts", json={"contentToken": token, "autoTag": False, **body}).json()

        def after_a_start():
            self.client.portal.call(run_backfill)
            return self.gallery.get(f"/api/posts/{post['id']}").json()

        sent = self._video_with_subtitles("Anns street")
        with patch("app.library.stored_files.write_without_metadata", as_it_was):
            post = add(self.gallery, sent, tags=["a_flight"])
        before = self.ben.get(post["contentUrl"]).content
        self.assertIn(b"Anns street", before)
        private = add(self.ann, before)
        cursor = self.gallery.get("/api/sync/changes").json()["cursor"]
        self.client.portal.call(not_repaired)

        self._choose("gallery", removeMetadata=False)
        self.assertEqual(after_a_start(), post)
        self._choose("gallery")
        for trouble in (
            patch("app.library.clean_videos.require_disk_room", side_effect=DiskFull),
            patch("app.media.metadata.encode_seconds", return_value=0),
            patch("app.library.posts.place_file", side_effect=OSError("disk full")),
        ):
            with trouble:
                self.assertEqual(after_a_start(), post)
            self.assertEqual(self.ben.get(post["contentUrl"]).content, before)

        now = after_a_start()
        content = self.ben.get(now["contentUrl"]).content
        self.assertNotIn(b"Anns street", content)
        self.assertEqual((now["sha256"], now["fileSize"]), (hashlib.sha256(content).hexdigest(), len(content)))
        self.assertEqual([now[key] for key in ("updatedAt", "tags", "width")], [post[key] for key in ("updatedAt", "tags", "width")])
        self.assertEqual(self.ben.get(now["thumbUrl"]).status_code, 200)
        self.assertEqual(self.ann.get(private["contentUrl"]).content, before)  # what is private is never touched
        changes = self.gallery.get("/api/sync/changes", params={"since": cursor}).json()["changes"]
        told = {(change["key"], change["op"]) for change in changes if change["type"] == "post"}
        self.assertEqual(told, {(post["sha256"], "delete"), (now["sha256"], "upsert")})
        for again in (sent, before, content):
            self.assertEqual(add(self.gallery, again)["detail"]["postId"], post["id"])
        with patch("app.library.clean_videos.video_tracks", side_effect=AssertionError("looked at again")):
            self.assertEqual(after_a_start(), now)

        removed = self.client.post(f"/api/admin/posts/{post['id']}/remove", json={"block": True}).json()
        self.assertEqual(removed, {"removed": 1, "otherCopies": 1})
        self.assertEqual(add(self.ben, sent)["detail"]["code"], "file_blocked")

    def _video_with_subtitles(self, words):
        with tempfile.TemporaryDirectory() as raw:
            (Path(raw) / "a.srt").write_text(f"1\n00:00:00,000 --> 00:00:01,000\n{words}\n", encoding="utf-8")
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=1", "-i", "a.srt",
                 "-pix_fmt", "yuv420p", "-c:s", "mov_text", "a.mp4"],
                check=True, timeout=60, cwd=raw,
            )
            return (Path(raw) / "a.mp4").read_bytes()

    def test_a_file_keeps_its_name_for_who_may_change_the_post(self):
        import io
        from zipfile import ZipFile

        ids = [add(library="mine")[0] for _, add in self._every_way_to_add(self.ann)]
        token = self.ann.post(
            "/api/uploads", files={"content": ("C:\\me\\My secret caf\u00e9.png", picture(next(self.colors)))}
        ).json()["token"]
        ids.append(self.ann.post("/api/posts", json={"contentToken": token, "autoTag": False}).json()["id"])
        self.ann.put("/api/auth/shares", json={"granteeUsernames": ["ben"]})
        self.ben.put("/api/auth/shares/declined", json={"username": "ann", "declined": False})
        self.addCleanup(self.ann.put, "/api/auth/shares", json={"granteeUsernames": []})

        def names(person):
            listed = {post["id"]: post["originalName"] for post in person.get("/api/posts").json()["results"]}
            alone = [person.get(f"/api/posts/{post_id}").json()["originalName"] for post_id in ids]
            self.assertEqual([listed[post_id] for post_id in ids], alone)
            return alone

        self.assertEqual(names(self.ann), ["a.png"] * 4 + ["My secret caf\u00e9.png"])
        self.assertEqual(names(self.ben), [None] * 5)

        # Nor does a search tell anybody else what is in such a name.
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        md5 = "0123456789abcdef0123456789abcdef"
        named = []
        for library in ("mine", "server"):
            token = self.ann.post(
                "/api/uploads", files={"content": (f"sample_{md5}.png", picture(next(self.colors)))}
            ).json()["token"]
            body = {"contentToken": token, "autoTag": False, "library": library}
            named.append(self.ann.post("/api/posts", json=body).json()["id"])
        for query in (f"hash:{md5}", f"md5:{md5}", md5, "hash:01234567", f"sha256:{md5}"):
            for person, there in ((self.ann, set(named)), (self.ben, set())):
                found = {post["id"] for post in person.get("/api/posts", params={"q": query}).json()["results"]}
                self.assertEqual(found, there, query)
                others = {post["id"] for post in person.get("/api/posts", params={"q": f"-{query}"}).json()["results"]}
                if ":" in query:
                    self.assertEqual(set(named) - others, there, query)
        beside = [person.get(f"/api/posts/{named[1]}/neighbors", params={"q": f"hash:{md5}"}).json() for person in (self.ann, self.ben)]
        self.assertEqual(beside, [{"prev": None, "next": named[0]}, {"prev": None, "next": None}])
        with ZipFile(io.BytesIO(self.ann.get("/api/account/export").content)) as archive:
            self.assertIn(f"files/{ids[-1]} My secret caf\u00e9.png", archive.namelist())

    def test_ones_own_posts_can_be_moved_there(self):
        self.assertEqual(self._refusal(self.ann.post("/api/posts/to-server-library", json={"postIds": []})), "server_library_closed")
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        photo = self._photo("Anns porch")
        post = self._added(self.ann, photo, tags=["moved_word"], tagCategories={"moved_word": "artist"})
        path = f"/api/posts/{post['id']}"
        comment = self.ann.post(f"{path}/comments", json={"text": "my porch"}).json()
        pool = self.ann.post("/api/pools", json={"name": "porches"}).json()
        self.ann.post(f"/api/pools/{pool['id']}/posts", json={"postIds": [post["id"]]})
        twice = picture(next(self.colors))
        self._added(self.gallery, twice)
        there, bens = self._added(self.ann, twice), self._added(self.ben)
        cursor = self.ann.get("/api/sync/changes?limit=2000").json()["cursor"]

        answer = self.ann.post(
            "/api/posts/to-server-library", json={"postIds": [post["id"], there["id"], bens["id"]]}
        ).json()
        self.assertEqual(answer, {"moved": 1, "skipped": [
            {"postId": there["id"], "reason": "already_there"}, {"postId": bens["id"], "reason": "not_found"},
        ]})
        moved = self.ben.get(path).json()
        self.assertEqual((moved["addedBy"], moved["inServerLibrary"], moved["tags"]), ("ann", True, ["moved_word"]))
        self.assertEqual(moved["tagDetails"][0]["category"], "artist")
        self.assertNotIn(b"Anns porch", self.ben.get(moved["contentUrl"]).content)
        self.assertEqual(self.ben.get(moved["thumbUrl"]).status_code, 200)
        self.assertIs(self.ann.get(path).json()["canEdit"], True)
        # The file with the place in it is gone, and her own tag, pool and phone no longer have the post.
        self.assertFalse(self._stored(post).exists())
        self.assertEqual(self.ann.get("/api/tags/moved_word").json()["usageCount"], 0)
        self.assertEqual(self.ann.get(f"/api/pools/{pool['id']}").json()["posts"], [])
        changes = {change["key"]: change["op"] for change in self.ann.get(f"/api/sync/changes?since={cursor}").json()["changes"]}
        self.assertEqual((changes[post["sha256"]], changes[comment["uuid"]]), ("delete", "delete"))
        self.assertNotIn(moved["sha256"], changes)

    def _stored(self, post):
        from app.core import settings

        return settings.posts_dir / post["contentUrl"].removeprefix("/api/media/posts/")

    def test_a_file_already_there_is_told_only_of_the_library_it_was_meant_for(self):
        for person in (self.ann, self.ben):
            self._allow(person)
            self.addCleanup(self._allow, person, False)
        content = picture(next(self.colors))
        private = self._added(self.ben, content)
        hers = self._added(self.ann, content, library="server", tags=["hers_only"])
        self.assertNotEqual(hers["id"], private["id"])
        again = self._add(self.ben, content, library="server")
        self.assertEqual((again.status_code, again.json()["detail"]["post"]["canEdit"]), (409, False))
        token = self.ben.post("/api/uploads", files={"content": ("a.png", content)}).json()["token"]
        change = {"type": "post", "contentToken": token, "library": "server", "tags": ["bens_now"]}
        pushed = self.ben.post("/api/sync/push", json={"changes": [change]}).json()["results"][0]
        self.assertEqual((pushed["status"], pushed["serverId"]), ("deduped", hers["id"]))
        self.assertEqual(self.ann.get(f"/api/posts/{hers['id']}").json()["tags"], ["hers_only"])

        # Deleted, only she is told; from anybody else it is a new post, and nothing of the old one is on it.
        self.ann.delete(f"/api/posts/{hers['id']}")
        self.assertIs(self._add(self.ann, content, library="server").json()["detail"]["deleted"], True)
        new = self._added(self.ben, content, library="server")
        self.assertEqual((new["addedBy"], new["tags"]), ("ben", []))
        self.assertEqual(self.ann.post(f"/api/posts/{hers['id']}/restore").status_code, 404)

    def test_only_who_may_change_the_library_says_what_its_tags_are(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        self._added(self.gallery, tags=["plain_word_x"])

        def shown_after(person, tag, spelling):
            told = {"tagCategories": {tag: "artist"}, "tagDisplayNames": {tag: spelling}}
            post = self._added(person, library="server", tags=[tag], **told)
            self.assertEqual(person.put(f"/api/posts/{post['id']}", json={"tags": [tag], **told}).status_code, 200)
            (shown,) = self.gallery.get(f"/api/posts/{post['id']}").json()["tagDetails"]
            return shown["displayName"], shown["category"]

        self.assertEqual(shown_after(self.ann, "plain_word_x", "plain word (x)"), ("plain word x", "general"))
        self.assertEqual(shown_after(self.ann, "new_word_x", "new word (x)"), ("new word (x)", "artist"))
        self.assertEqual(shown_after(self.client, "plain_word_x", "another word"), ("plain word x", "artist"))
        self.assertEqual(shown_after(self.client, "plain_word_x", "plain word (x)"), ("plain word (x)", "artist"))

    def test_its_tags_and_pools_are_the_admins(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        post = self._added(self.ann, library="server", tags=["old_name"])
        own = self._added(self.client, tags=["old_name"])
        there = {"library": "server"}
        writes = (
            ("PUT", "/api/tags/old_name", {"name": "new_name", "category": "artist"}),
            ("POST", "/api/tags", {"name": "other_name"}),
            ("POST", "/api/tag-implications", {"antecedent": "new_name", "consequent": "other_name"}),
            ("POST", "/api/tag-aliases", {"alias": "short_name", "target": "new_name"}),
            ("DELETE", "/api/tags/other_name", None),
        )
        for method, path, body in (*writes, ("GET", "/api/tag-aliases", None), ("GET", "/api/tag-categories", None)):
            self.assertEqual(self._refusal(self.ann.request(method, path, json=body, params=there)), "not_allowed", path)
        self.assertEqual(self._refusal(self.ann.post("/api/pools", json={"name": "best", **there})), "not_allowed")

        for method, path, body in writes:
            answer = self.client.request(method, path, json=body, params=there)
            self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(self.ann.get(f"/api/posts/{post['id']}").json()["tags"], ["new_name"])
        self.assertEqual(self.client.get(f"/api/posts/{own['id']}").json()["tags"], ["old_name"])
        aliases = self.client.get("/api/tag-aliases", params=there).json()
        self.assertEqual([alias["aliasName"] for alias in aliases], ["short_name"])
        recorded = self.client.get("/api/admin/log").json()["entries"][len(writes) - 1]
        self.assertEqual(
            (recorded["action"], recorded["about"]),
            ("server_tags_changed", "old_name renamed to new_name and put under artist"),
        )

        pool = self.client.post("/api/pools", json={"name": "best", **there}).json()
        self.client.post(f"/api/pools/{pool['id']}/posts", json={"postIds": [post["id"], own["id"]]})
        shown = self.ann.get(f"/api/pools/{pool['id']}").json()
        self.assertEqual((shown["canEdit"], shown["inServerLibrary"]), (False, True))
        self.assertEqual([entry["id"] for entry in shown["posts"]], [post["id"]])

    def _account(self, name):
        """One that only this test uses."""
        login = {"username": name, "password": f"{name}-password"}
        made = self.client.post("/api/auth/users", json=login)
        self.assertEqual(made.status_code, 200, made.text)
        person = type(self.client)(self.client.app)
        person.portal, person.user_id = self.client.portal, made.json()["id"]
        self.assertEqual(person.post("/api/auth/login", json=login).status_code, 200)
        return person

    def _change_account(self, person, **changes):
        self.assertEqual(self.client.patch(f"/api/auth/users/{person.user_id}", json=changes).status_code, 200)

    def test_what_somebody_adds_counts_for_them_and_not_for_its_owner(self):
        carl, content = self._account("carl"), picture(next(self.colors))
        self._change_account(carl, may={"addToServerLibrary": True, "useAi": False})
        self._change_account(self.gallery, storageLimit=0)
        self.addCleanup(self._change_account, self.gallery, storageLimit=None)

        added = self._added(carl, content, library="server", autoTag=True)
        self.assertIn("not allowed this account to use the AI", added["autoTagWarning"])
        self.assertEqual(carl.get("/api/account/storage").json()["used"], len(content))
        full = self.gallery.post("/api/uploads", files={"content": ("a.png", content)})
        self.assertEqual(self._refusal(full), "storage_limit_reached")
        own = self._added(carl)
        # Theirs to take along, though not what others wrote on it, nor any of it once they may not change it.
        for post, text in ((added, "from the owner"), (own, "from Carl")):
            person = self.gallery if post is added else carl
            self.assertEqual(person.post(f"/api/posts/{post['id']}/comments", json={"text": text}).status_code, 200)
        for may, posts in ((True, 2), (False, 1)):
            self._change_account(carl, may={"addToServerLibrary": may})
            with ZipFile(io.BytesIO(carl.get("/api/account/export").content)) as archive:
                *files, about = map(archive.read, archive.namelist())
            self.assertEqual((len(files), content in files), (posts, may))
            self.assertEqual((b"from the owner" in about, b"from Carl" in about), (False, True))
        self._change_account(carl, may={"addToServerLibrary": True})

        # A file that a job still holds counts as the post made of it, until somebody else deletes that.
        job = carl.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png", "library": "server"}).json()
        there = f"/api/upload-jobs/{job['id']}"
        ready = carl.put(f"{there}/content", content=picture(next(self.colors))).json()
        carl.post(f"{there}/publish", json={"artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"]})
        for _ in range(200):
            if (post := carl.get(there).json()["resultPostId"]):
                break
            time.sleep(0.05)
        self.assertEqual(carl.get("/api/uploads/left-over").json()["count"], 0)
        self.assertEqual(self.gallery.delete(f"/api/posts/{post}").status_code, 200)
        self.assertEqual(carl.get("/api/uploads/left-over").json()["count"], 1)

        # At the limit nothing new comes by any door, but one's own post can still change libraries.
        waiting = [carl.post("/api/uploads", files={"content": ("a.png", picture(next(self.colors)))}).json()["token"] for _ in "12"]
        self._change_account(carl, storageLimit=1)
        self.assertEqual(self._refusal(carl.post("/api/posts", json={"contentToken": waiting[0], "library": "server"})), "storage_limit_reached")
        change = {"type": "post", "contentToken": waiting[1], "library": "server"}
        (pushed,) = carl.post("/api/sync/push", json={"changes": [change]}).json()["results"]
        self.assertEqual((pushed["status"], pushed["code"]), ("error", "storage_limit_reached"))
        moved = carl.post("/api/posts/to-server-library", json={"postIds": [own["id"]]}).json()
        self.assertEqual(moved, {"moved": 1, "skipped": []})

    def test_what_is_written_there_says_who_wrote_it(self):
        emma, note = self._account("emma"), {"x": 1, "y": 2, "width": 3, "height": 4}
        self._change_account(emma, may={"addToServerLibrary": True})
        shared, others, private = self._added(emma, library="server"), self._added(self.gallery), self._added(emma)

        def write(person, post, text):
            path = f"/api/posts/{post['id']}"
            return [
                person.post(f"{path}/comments", json={"text": text}).json(),
                person.post(f"{path}/notes", json={**note, "text": text}).json(),
            ]

        def authors(person, post):
            path = f"/api/posts/{post['id']}"
            return [[each["author"] for each in person.get(f"{path}/{kind}").json()] for kind in ("comments", "notes")]

        self.assertEqual([each["author"] for each in write(emma, shared, "from emma")], ["emma"] * 2)
        for each, kind in zip(write(self.gallery, shared, "from the owner"), ("comments", "notes")):
            edited = self.client.put(f"/api/{kind}/{each['id']}", json={"text": "put right"}).json()
            self.assertEqual((edited["author"], edited["text"]), ("gallery", "put right"))
        write(self.client, others, "from the admin")
        self.assertEqual(authors(self.ben, shared), [["emma", "gallery"]] * 2)
        # Nobody else writes in a private library.
        write(emma, private, "to myself")
        self.assertEqual(authors(emma, private), [[None]] * 2)

        with ZipFile(io.BytesIO(self.client.get("/api/account/export").content)) as archive:
            elsewhere = json.loads(archive.read("library.json"))["writtenElsewhere"]
        [comment], [written] = ([each for each in elsewhere[kind] if each["sha256"] == others["sha256"]] for kind in elsewhere)
        self.assertEqual(comment["text"], "from the admin")
        self.assertEqual(written, {"sha256": others["sha256"], **note, "text": "from the admin"})
        with ZipFile(io.BytesIO(emma.get("/api/account/export").content)) as archive:
            taken = json.loads(archive.read("library.json"))
        self.assertEqual(
            [[comment["text"] for comment in post["comments"]] for post in taken["posts"]], [["from emma"], ["to myself"]]
        )

        # The words stay when the account goes, as its posts do.
        self.assertEqual(emma.post("/api/account/delete", json={"password": "emma-password"}).status_code, 200)
        for _ in range(200):
            if authors(self.ben, shared) == [[None, "gallery"]] * 2:
                break
            time.sleep(0.02)
        self.assertEqual(authors(self.ben, shared), [[None, "gallery"]] * 2)

    def test_it_outlives_who_added_to_it_and_cannot_be_deleted_itself(self):
        dora = self._account("dora")
        self._change_account(dora, may={"addToServerLibrary": True})
        content = picture(next(self.colors))
        shared, private = self._added(dora, content, library="server", tags=["doras_word"]), self._added(dora)
        theirs = self._added(self.gallery)
        dora.put("/api/auth/shares", json={"granteeUsernames": ["ann"]})
        self.ann.put("/api/auth/shares/declined", json={"username": "dora", "declined": False})
        for person, post in ((dora, theirs), (self.ann, private)):
            self.assertEqual(person.post(f"/api/posts/{post['id']}/report", json={"reason": "Look"}).status_code, 200)

        for answer in (
            self.client.delete(f"/api/admin/users/{self.gallery.user_id}"),
            self.gallery.post("/api/account/delete", json={"password": "gallery-password"}),
        ):
            self.assertEqual((answer.status_code, answer.json()["detail"]["code"]), (409, "is_server_library"))
        self.assertEqual(self.gallery.get("/api/auth/me").status_code, 200)

        used = self.gallery.get("/api/account/storage").json()["used"]
        self.assertEqual(dora.post("/api/account/delete", json={"password": "dora-password"}).status_code, 200)
        for _ in range(200):  # its row goes last
            if self.gallery.get("/api/account/storage").json()["used"] == used + len(content):
                break
            time.sleep(0.02)
        kept = self.ann.get(f"/api/posts/{shared['id']}").json()
        self.assertEqual((kept["sharedBy"], kept["addedBy"], kept["tags"]), ("gallery", None, ["doras_word"]))
        self.assertEqual(self.ann.get(kept["contentUrl"]).content, content)
        self.assertEqual(self.gallery.get("/api/account/storage").json()["used"], used + len(content))
        # What dora reported stays reported; a report of dora's own post went with it.
        reports = self.client.get("/api/admin/reports").json()
        self.assertEqual([(report["post"]["id"], report["reportedBy"]) for report in reports], [(theirs["id"], None)])
        self.client.post(f"/api/admin/reports/{reports[0]['id']}/dismiss")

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
