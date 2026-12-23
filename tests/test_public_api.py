"""What somebody without an account gets of a published booru, and what they never do."""
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from fake_s3 import FakeS3
from media_files import picture
from needed_tools import needs_ffmpeg
from publishing_support import API, PublishingTestCase


class PublicApiTests(PublishingTestCase):
    def _database(self, statement, *values):
        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute(statement, values)
            database.commit()

    def _addresses(self, post):
        return (
            f"{API}/boorus/cats/posts/{post['id']}",
            f"{API}/boorus/cats/media/posts/{post['sha256']}{post['extension']}",
            f"{API}/boorus/cats/media/thumbs/{post['sha256']}.jpg",
        )

    def test_a_post_that_is_not_published_is_reached_in_no_way(self):
        public = self._added(self.ann, tags=["public", "shared_word"])
        hidden = {
            "without the tag": self._added(self.ann, tags=["shared_word", "hidden_word"]),
            "of another rating": self._added(self.ann, tags=["public", "shared_word"], safety="unsafe"),
            "with an excluded tag": self._added(self.ann, tags=["public", "shared_word", "family"]),
            "deleted": self._added(self.ann, tags=["public", "shared_word"]),
            "blocked": self._added(self.ann, tags=["public", "shared_word"]),
            "somebody else's": self._added(self.ben, tags=["public", "shared_word"]),
        }
        self._publish(excludedTags=["family"])
        self.assertEqual(self._seen()["total"], 5 - 2)  # those two are still there
        self.ann.delete(f"/api/posts/{hidden['deleted']['id']}")
        self._database("INSERT INTO blocked_files (sha256, blocked_by, at) VALUES (?, '', '2026-01-01')", hidden["blocked"]["sha256"])

        def check_nothing_else():
            for query in (
                "", "shared_word", "public OR hidden_word", "hidden_word OR family OR public", "rating:unsafe OR public",
                "-nothing", "width:>0", "type:image", *(f"sha256:{post['sha256']} OR public" for post in hidden.values()),
            ):
                with self.subTest(query):
                    found = self._seen(q=query)
                    self.assertEqual(({post["id"] for post in found["posts"]}, found["total"]), ({public["id"]}, 1))
            self.assertEqual(self._seen(q="hidden_word")["total"], 0)
            about = self._seen("/boorus/cats")
            self.assertEqual((about["posts"], about["adult"]), (1, False))
            self.assertEqual([(tag["name"], tag["count"]) for tag in self._seen("/boorus/cats/tags", q="shared")["tags"]], [("shared_word", 1)])
            for word in ("hidden", "family"):
                self.assertEqual(self._seen("/boorus/cats/tags", q=word), {"tags": []})
            for why, post in hidden.items():
                with self.subTest(why):
                    self._gone(*self._addresses(post))

        check_nothing_else()
        # The excluded tag under another name still keeps its post in.
        self.ann.put("/api/tags/family", json={"name": "relatives"})
        check_nothing_else()
        self.assertEqual(self.ann.get("/api/publishing/booru").json()["excludedTags"], ["relatives"])

        # Everything is everything of this library, and nothing of another.
        self._publish(ratings=["safe", "sketchy", "unsafe"], requiredTags=[], everything=True)
        others = {hidden[why]["id"] for why in ("deleted", "blocked", "somebody else's")}
        shown = {public["id"], *(post["id"] for post in hidden.values())} - others
        about = self._seen("/boorus/cats")
        self.assertEqual((self._seen_ids(), about["posts"], about["adult"]), (shown, len(shown), True))
        self._gone(*self._addresses(hidden["somebody else's"]))
        # A visitor who wants no unsafe ones gets none, whatever they search, and the right number of the others.
        for query in ("", "shared_word OR rating:unsafe"):
            self.assertEqual(self._seen_ids(q=query), shown)
            found = self._seen(q=query, hide="unsafe")
            wanted = shown - {hidden["of another rating"]["id"]}
            self.assertEqual(({post["id"] for post in found["posts"]}, found["total"]), (wanted, len(wanted)))
        self.assertEqual(self.stranger.get(f"{API}/boorus/cats/posts", params={"hide": "explicit"}).status_code, 422)

    def test_a_deleted_excluded_tag_hides_every_post_until_the_owner_looks_again(self):
        for tags in (["public"], ["public", "old"], ["kin"], ["public", "secret"]):
            self._added(self.ann, tags=tags)
        self._publish(excludedTags=["old", "secret"])
        merged = self.ann.post("/api/tag-aliases", json={"alias": "old", "target": "kin"})
        self.assertEqual((merged.status_code, self._seen()["total"]), (200, 1), merged.text)

        deleted = self.ann.get("/api/tags/secret").json()
        for tag in ("secret", "kin"):  # "old" was merged into it
            asked = self.ann.delete(f"/api/tags/{tag}")
            self.assertEqual((asked.status_code, asked.json()["detail"]["booru"]), (409, {"name": "cats", "title": "cats"}))
        alias = f"/api/tag-aliases/{merged.json()['id']}"
        asked = self.ann.delete(alias)
        self.assertEqual((asked.status_code, asked.json()["detail"]["code"], self._seen()["total"]), (409, "closes_booru", 1))
        self.ann.delete("/api/tags/secret?closeBooru=true")
        self.assertEqual(self._seen()["total"], 0)
        # SQLite gives the id of the newest tag, once deleted, to the next one.
        self._added(self.ann, tags=["unrelated"])
        self.assertEqual(self.ann.get("/api/tags/unrelated").json()["id"], deleted["id"])
        self.assertEqual(self._seen()["total"], 0)
        self.assertEqual(self.ann.get("/api/publishing/booru").json()["excludedTags"], ["old", "secret"])
        # Nor is one of the same name the tag that was on the posts.
        self._added(self.ann, tags=["secret"])
        self.assertEqual(self._seen()["total"], 0)
        self._publish(excludedTags=["old", "secret"])
        self.assertEqual(self._seen()["total"], 2)
        self.ann.post("/api/tags", json={"name": "spare"})
        self.assertEqual((self.ann.delete("/api/tags/spare").status_code, self._seen()["total"]), (200, 2))
        # Nor is a tag its name becomes an alias of.
        self.ann.delete("/api/tags/secret?closeBooru=true")
        self.ann.post("/api/tag-aliases", json={"alias": "secret", "target": "unrelated"})
        self.assertEqual(self._seen()["total"], 0)
        self.assertEqual(self.ann.delete(f"{alias}?closeBooru=true").status_code, 200)

    def test_a_tag_excluded_before_the_library_had_it_is_not_let_out_without_a_word(self):
        for tags in (["public"], ["public", "clan"]):
            self._added(self.ann, tags=tags)
        self._publish(excludedTags=["cousins"])
        alias = self.ann.post("/api/tag-aliases", json={"alias": "cousins", "target": "clan"}).json()
        self.assertEqual(self._seen()["total"], 1)
        for keeps_it_in in (f"/api/tag-aliases/{alias['id']}", "/api/tags/clan"):
            for sure in ("", "?closeBooru=true"):
                asked = self.ann.delete(keeps_it_in + sure)
                self.assertEqual((asked.status_code, asked.json()["detail"]["code"]), (409, "shows_posts"))
        self.assertEqual(self._seen()["total"], 1)
        self.assertEqual(self.ann.delete(f"/api/tag-aliases/{alias['id']}?showPosts=true").status_code, 200)
        self.assertEqual(self._seen()["total"], 2)
        self._added(self.ann, tags=["public", "cousins"])
        asked = self.ann.put("/api/tags/cousins", json={"name": "nephews"})
        self.assertEqual((asked.status_code, asked.json()["detail"]["code"], self._seen()["total"]), (409, "shows_posts", 2))
        self.assertEqual(self.ann.put("/api/tags/cousins?showPosts=true", json={"name": "nephews"}).status_code, 200)
        self.assertEqual(self._seen()["total"], 3)

    def test_an_excluded_tag_that_was_renamed_and_then_merged_still_keeps_its_posts_in(self):
        for tags in (["public"], ["public", "cousins"], ["clan"]):
            self._added(self.ann, tags=tags)
        self._publish(excludedTags=["cousins"])
        renamed = self.ann.put("/api/tags/cousins", json={"name": "uncles"})
        merged = self.ann.post("/api/tag-aliases", json={"alias": "uncles", "target": "clan"})
        self.assertEqual((renamed.status_code, merged.status_code, self._seen()["total"]), (200, 200, 1))

    def test_closing_a_booru_closes_every_address_at_once(self):
        post = self._added(self.ann, tags=["public"])
        self._publish(listed=True)
        lists = [f"{API}/boorus/cats", f"{API}/boorus/cats/posts", f"{API}/boorus/cats/tags"]
        addresses = [*lists, *self._addresses(post)]
        for path in addresses:
            self.assertEqual(self.stranger.get(path).status_code, 200, path)
        self.assertEqual([booru["name"] for booru in self._seen("/boorus")["boorus"]], ["cats"])
        self._switch(False)
        self._gone(*addresses, f"{API}/boorus")
        self.assertIs(self._seen("/server")["publishing"], False)
        self._switch(True)
        self._publish(enabled=False)
        self._gone(*addresses)
        self._gone(f"{API}/boorus/dogs", f"{API}/boorus/dogs/posts")
        # Its owner, signed in, is answered like anybody else.
        self.assertEqual(self.ann.get(addresses[0]).status_code, 404)
        self._publish()
        self.assertEqual(self._seen("/boorus")["boorus"], [])

    def test_a_picture_that_was_just_shown_is_gone_with_the_next_request(self):
        post = self._added(self.ann, tags=["public"])
        self._publish(excludedTags=["family"])
        pictures, path = self._addresses(post)[1:], f"/api/posts/{post['id']}"
        blocked = "INSERT INTO blocked_files (sha256, blocked_by, at) VALUES (?, '', '2026-01-01')"
        active = lambda on: self.client.patch(f"/api/auth/users/{self.ann.user_id}", json={"isActive": on})  # noqa: E731
        self.addCleanup(self._sign_in, "ann")
        for why, close, open_again in (
            ("deleted", lambda: self.ann.delete(path), lambda: self.ann.post(f"{path}/restore")),
            ("tagged", lambda: self.ann.put(path, json={"tags": ["public", "family"]}),
             lambda: self.ann.put(path, json={"tags": ["public"]})),
            ("another rating", lambda: self.ann.put(path, json={"safety": "unsafe"}),
             lambda: self.ann.put(path, json={"safety": "safe"})),
            ("blocked, by another program", lambda: self._database(blocked, post["sha256"]),
             lambda: self._database("DELETE FROM blocked_files")),
            ("closed", lambda: self._publish(enabled=False), lambda: self._publish(excludedTags=["family"])),
            ("switched off", lambda: self._switch(False), lambda: self._switch(True)),
            ("owner deactivated", lambda: active(False), lambda: active(True)),
        ):
            with self.subTest(why):
                for picture in pictures * 2:
                    self.assertEqual(self.stranger.get(picture).status_code, 200)
                close()
                self._gone(*pictures)
                open_again()
        self.assertEqual(self.stranger.get(pictures[0]).status_code, 200)

    def test_a_new_booru_does_not_show_the_numbers_of_one_that_is_gone(self):
        self._added(self.ann, tags=["public"])
        self._publish(listed=True)
        self.assertEqual([booru["posts"] for booru in self._seen("/boorus")["boorus"]], [1])
        self.ann.delete("/api/publishing/booru?library=mine")
        self._publish(self.ben, name="dogs", listed=True)
        self.assertEqual([(booru["name"], booru["posts"]) for booru in self._seen("/boorus")["boorus"]], [("dogs", 0)])

    def test_a_visitor_gets_the_fields_named_here_and_no_others(self):
        token = self.ann.post("/api/uploads", files={"content": ("private name.png", picture((9, 9, 9)))}).json()["token"]
        made = self.ann.post("/api/posts", json={
            "contentToken": token, "autoTag": False, "tags": ["public"], "source": "https://example.com/art",
        }).json()
        self.addCleanup(self.ann.delete, f"/api/posts/{made['id']}")
        digits = "deadbeef" * 4
        self.assertEqual(made["originalName"], "private name.png")
        for column in ("filename", "original_name"):
            self._database(f"UPDATE posts SET {column} = ? WHERE id = ?", f"private_name_{digits}.png", made["id"])
        self._database("UPDATE posts SET original_md5 = ?, original_sha256 = ? WHERE id = ?", digits, digits * 2, made["id"])
        self.ann.post(f"/api/posts/{made['id']}/notes", json={"x": 0, "y": 0, "width": 1, "height": 1, "text": "private note"})
        self.ann.post(f"/api/posts/{made['id']}/comments", json={"text": "private comment"})
        self._publish(contact="me@example.com", description="Cats")

        (post,) = self._seen()["posts"]
        self.assertEqual(set(post), {
            "id", "sha256", "md5", "extension", "fileSize", "width", "height", "duration", "rating", "tags", "createdAt",
            "source", "fileUrl", "thumbUrl", "fileChanged",
        })
        self.assertEqual(set(post["tags"][0]), {"name", "displayName", "category", "color"})
        self.assertEqual(post, self._seen(f"/boorus/cats/posts/{made['id']}"))
        self.assertIsNone(post["source"])
        self.assertEqual(set(self._seen("/boorus/cats")), {
            "apiVersion", "name", "title", "description", "contact", "posts", "adult", "updatedAt",
        })
        everything = json.dumps([self._seen(), self._seen("/boorus/cats"), self._seen("/boorus/cats/tags", q="public")])
        for secret in ("private", "example.com/art", '"ann"', digits):
            self.assertNotIn(secret, everything)
        # Nor is it told by what a search finds.
        for query in (digits, f"hash:{digits}", f"md5:{digits}", digits * 2):
            self.assertEqual((self._seen(q=query)["total"], self.ann.get("/api/posts", params={"q": query}).json()["total"]), (0, 1))
        for query in ("fav:true", "-FAV:yes", "public OR pool:1", " ".join("a" * 40)):
            answer = self.stranger.get(f"{API}/boorus/cats/posts", params={"q": query})
            self.assertEqual((answer.status_code, answer.json()["detail"]["code"]), (400, "bad_search"), query)
        self._publish(showSources=True)
        self.assertEqual(self._seen()["posts"][0]["source"], "https://example.com/art")

    def test_a_photo_does_not_say_where_it_was_taken_unless_its_owner_wants_that(self):
        from app.core import settings

        original = self._photo("The garden")
        photo, plain = self._added(self.ann, original, tags=["public"]), self._added(self.ann, tags=["public"])
        self._publish()
        posts = {post["id"]: post for post in self._seen()["posts"]}
        sent = self.stranger.get(posts[photo["id"]]["fileUrl"])
        with Image.open(io.BytesIO(sent.content)) as image:
            self.assertEqual((dict(image.getexif().get_ifd(0x8825)), image.getexif()[0x0112]), ({}, 6))
        self.assertNotIn(b"The garden", sent.content + self.stranger.get(posts[photo["id"]]["thumbUrl"]).content)
        self.assertTrue(posts[photo["id"]]["fileChanged"])
        # Nothing to take out: the file itself, and known as such from then on.
        self.assertEqual(self.stranger.get(posts[plain["id"]]["fileUrl"]).content, self.ann.get(plain["contentUrl"]).content)
        self.assertFalse(self._seen(f"/boorus/cats/posts/{plain['id']}")["fileChanged"])

        self._publish(keepMetadata=True)
        kept = self.stranger.get(posts[photo["id"]]["fileUrl"], headers={"If-None-Match": sent.headers["etag"]})
        self.assertEqual((kept.status_code, kept.content), (200, original))

        from app.publishing.copies import tidy_copies

        self._publish(enabled=False)
        self.client.portal.call(tidy_copies)
        self.assertEqual([path for path in settings.cache_dir.glob("published*/**/*") if path.is_file()], [])

    def test_the_copy_for_visitors_goes_when_an_admin_removes_or_blocks_the_post(self):
        from app.core import settings

        def copies(post):
            return list(settings.cache_dir.glob(f"published*/**/{post['sha256']}.*"))

        self._publish()
        self.ann.put("/api/auth/shares", json={"granteeUsernames": ["test-admin"]})
        self.client.put("/api/auth/shares/declined", json={"username": "ann", "declined": False})
        self.addCleanup(self.ann.put, "/api/auth/shares", json={"granteeUsernames": []})
        for block in (False, True):
            photo = self._photo("The shed")
            post, _elsewhere = self._added(self.ann, photo, tags=["public"]), block and self._added(self.ben, photo)
            self.assertEqual(self.stranger.get(self._addresses(post)[1]).status_code, 200)
            self.assertEqual(len(copies(post)), 1)
            gone = self.client.post(f"/api/admin/posts/{post['id']}/remove", json={"block": block, "everywhere": False})
            self.assertEqual((gone.status_code, copies(post)), (200, []), gone.text)

    def test_files_come_out_of_an_object_storage_too(self):
        storage = FakeS3().in_use()
        storage.__enter__()
        self.addCleanup(storage.__exit__, None, None, None)
        photo, plain = self._added(self.ann, self._photo("The attic"), tags=["public"]), self._added(self.ann, tags=["public"])
        self._publish()
        answers = [self.stranger.get(path) for post in (photo, plain) for path in self._addresses(post)[1:]]
        self.assertEqual([answer.status_code for answer in answers], [200] * 4)
        self.assertNotIn(b"The attic", answers[0].content)
        self.assertEqual(answers[2].content, self.ann.get(plain["contentUrl"]).content)

    def test_a_file_that_cannot_be_cleaned_is_not_sent(self):
        from app.media import MediaRefused

        post = self._added(self.ann, self._photo("The cellar"), tags=["public"])
        self._publish()
        with patch("app.publishing.copies.write_without_metadata", side_effect=MediaRefused("damaged")):
            answer = self.stranger.get(self._addresses(post)[1])
        self.assertEqual((answer.status_code, answer.json()["detail"]["code"]), (503, "file_unavailable"))
        self.assertIn("retry-after", answer.headers)

    @needs_ffmpeg
    def test_a_video_plays_from_the_middle_and_can_be_kept_for_a_short_while(self):
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder) / "a.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=5:duration=1", "-pix_fmt", "yuv420p",
                 "-metadata", "location=+52.5+013.4/", "-metadata", "comment=The garden", str(made)], check=True, timeout=60,
            )
            content = made.read_bytes()
        token = self.ann.post("/api/uploads", files={"content": ("a.mp4", content)}).json()["token"]
        video = self.ann.post("/api/posts", json={"contentToken": token, "autoTag": False, "tags": ["public"]}).json()
        self.addCleanup(self.ann.delete, f"/api/posts/{video['id']}")
        self._publish()
        address = self._addresses(video)[1]
        whole = self.stranger.get(address)
        self.assertEqual((whole.status_code, whole.headers["content-type"]), (200, "video/mp4"))
        self.assertIn(b"The garden", content)
        self.assertNotIn(b"The garden", whole.content)
        part = self.stranger.get(address, headers={"Range": "bytes=100-199", "If-Range": whole.headers["etag"]})
        self.assertEqual((part.status_code, part.content), (206, whole.content[100:200]))
        for path in (address, self._addresses(video)[2]):
            first = self.stranger.get(path)
            self.assertRegex(first.headers["cache-control"], r"^public, max-age=\d{1,3}$")
            again = self.stranger.get(path, headers={"If-None-Match": first.headers["etag"]})
            self.assertEqual(again.status_code, 304)
            self.assertIn(video["sha256"], first.headers["cache-tag"])

    def test_one_visitor_cannot_ask_without_end(self):
        from app.publishing.routes import public

        self._publish()
        for query in ({"limit": 101}, {"page": 1001}):
            self.assertEqual(self.stranger.get(f"{API}/boorus/cats/posts", params=query).status_code, 422)
        self._forget_visitors()
        few = {"_allowed": 3, "_forget_every": 60}
        for limit, path, answer in (
            (public._SEARCHES, "posts", 200), (public._PICTURES, f"media/thumbs/{'0' * 64}.jpg", 404)
        ):
            with patch.multiple(limit, **few):
                answers = [self.stranger.get(f"{API}/boorus/cats/{path}") for _ in range(4)]
            self.assertEqual([each.status_code for each in answers], [answer] * 3 + [429])
            self.assertGreaterEqual(int(answers[-1].headers["retry-after"]), 1)
        self.assertEqual(self.ann.get("/api/posts").status_code, 200)

    def test_the_page_of_a_booru_says_whose_it_is(self):
        self._publish(title='Cats "&" <script>alert(1)</script>')
        page = self.stranger.get("/b/cats")
        self.assertEqual(page.status_code, 200)
        self.assertIn('<meta name="nekobooru-booru" content="cats">', page.text)
        self.assertIn("<title>Cats &quot;&amp;&quot; &lt;script&gt;alert(1)&lt;/script&gt;</title>", page.text)
        self.assertIn('<meta name="robots" content="noindex, nofollow">', page.text)
        self.assertEqual(page.headers["content-security-policy"], self.stranger.get("/").headers["content-security-policy"])
        self._publish(searchEngines=True)
        self.assertNotIn("robots", self.stranger.get("/b/cats").text)
        self._switch(False)
        for path in ("/b/cats", "/b/dogs", "/b/cats/post/1"):
            gone = self.stranger.get(path)
            self.assertEqual(gone.status_code, 404)
            self.assertIn('<div id="app">', gone.text)
            self.assertNotIn("nekobooru-booru", gone.text)


if __name__ == "__main__":
    unittest.main()
