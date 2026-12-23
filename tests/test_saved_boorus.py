"""Boorus of other servers: adding one, looking at it and importing from it, and what is refused on the way."""
import asyncio
import gzip
import json
import socket
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import httpx

from media_files import MP4_START, picture
from other_servers_support import CATS, OtherServersTestCase


class SavedBooruTests(OtherServersTestCase):
    def _on_the_list(self, person):
        return person.get("/api/boorus").json()["boorus"]

    def test_a_booru_is_looked_at_added_searched_and_imported_from(self):
        content = picture((40, 40, 40))
        post = self._added(self.ann, content, tags=["public", "cat"], source="https://example.com/art")
        self._added(self.ann, tags=["public"])
        self._publish(title="Ann's cats", showSources=True)

        shown = self.ben.post("/api/boorus/preview", json={"address": " cats.example/b/cats/post/1?q=x "}).json()
        self.assertEqual(
            (shown["address"], shown["host"], shown["title"], shown["posts"], shown["private"], shown["added"]),
            (CATS, "cats.example", "Ann's cats", 2, False, False),
        )
        self.assertEqual(self.ben.get(shown["samples"][0]["thumbUrl"]).headers["content-type"], "image/jpeg")
        self.assertEqual(self.ann.get(shown["samples"][0]["thumbUrl"]).status_code, 404)
        self.assertEqual(self._on_the_list(self.ben), [])

        saved = self._save()
        self.assertEqual(self._on_the_list(self.ben), [saved])
        self.assertEqual((saved["source"], saved["state"], saved["adult"]), (f"nb{saved['id']}", "ok", False))
        self.assertEqual(self._code(self.ben.post("/api/boorus", json={"address": CATS})), (409, "already_added"))

        booru = f"/api/boorus/{saved['id']}"
        found = self.ben.get(f"{booru}/posts?q=cat").json()
        self.assertEqual((found["total"], [each["id"] for each in found["posts"]]), (1, [post["id"]]))
        (seen,) = found["posts"]
        theirs = self._seen(f"/boorus/cats/posts/{post['id']}")
        self.assertEqual({**seen, "fileUrl": None, "thumbUrl": None}, {**theirs, "fileUrl": None, "thumbUrl": None})
        self.assertEqual(self.ben.get(f"{booru}/posts/{post['id']}").json(), seen)
        self.assertEqual(self.ben.get(f"{booru}/tags?q=ca").json()["tags"][0]["name"], "cat")
        for address, kind in ((seen["fileUrl"], "image/png"), (seen["thumbUrl"], "image/jpeg")):
            self.assertTrue(address.startswith(f"{booru}/media/"))
            file = self.ben.get(address)
            self.assertEqual((file.status_code, file.headers["content-type"]), (200, kind))
        part = self.ben.get(seen["fileUrl"], headers={"Range": "bytes=10-19"})
        self.assertEqual((part.status_code, part.content), (206, self.stranger.get(theirs["fileUrl"]).content[10:20]))

        key = f"{saved['source']}:{post['id']}"
        lookup = {"keys": [key], "sha256s": {key: seen["sha256"]}}
        self.assertEqual(self.ben.post("/api/booru-search/in-library", json=lookup).json()["found"], {})
        fetched = self.ben.post("/api/uploads/from-booru", json={"booruId": saved["id"], "postId": post["id"]}).json()
        own = self.ben.post("/api/posts", json={"contentToken": fetched["token"], "autoTag": False}).json()
        self.addCleanup(self.ben.delete, f"/api/posts/{own['id']}")
        self.assertEqual(own["sha256"], post["sha256"])
        self.assertEqual(self.ben.post("/api/booru-search/in-library", json=lookup).json()["found"][key]["postId"], own["id"])

        # Paging back asks nothing again. A closed booru says so and stays on the list.
        asked = len(self.asked)
        self.ben.get(f"{booru}/posts?q=cat")
        self.assertEqual(len(self.asked), asked)
        self._publish(enabled=False)
        self.assertEqual(self._code(self.ben.get(f"{booru}/posts?q=other")), (404, "booru_gone"))
        self.assertEqual(self._on_the_list(self.ben)[0]["state"], "gone")

    def test_hidden_ratings_are_not_shown_from_another_server_either(self):
        safe, unsafe = (self._added(self.ann, tags=["public"], safety=safety)["id"] for safety in ("safe", "unsafe"))
        self._publish(ratings=["safe", "unsafe"])
        booru = f"/api/boorus/{self._save()['id']}"
        there = httpx.ASGITransport(app=self.client.app)

        def an_older_server(request):  # which has never heard of "hide"
            request.url = request.url.copy_remove_param("hide")
            return there.handle_async_request(request)

        def found(**search):
            return {post["id"] for post in self.ben.get(f"{booru}/posts", params=search).json()["posts"]}

        for server in (there.handle_async_request, an_older_server):
            with self._ask_there(server):
                self.assertEqual(found(q="public OR cat"), {safe, unsafe})
                self.assertEqual(found(q="public OR cat", hide="unsafe"), {safe})
                self.assertEqual(found(hide="safe,sketchy"), {unsafe})
        self.assertEqual(self.ben.get(f"{booru}/posts?hide=explicit").status_code, 422)

    def test_the_list_keeps_the_order_it_is_given(self):
        self._publish()
        self._publish(self.client, "server", name="dogs")
        first, second = self._save(), self._save(address="https://cats.example/b/dogs")
        self.ben.put("/api/boorus/order", json={"ids": [second["id"], 999]})
        self.assertEqual([each["name"] for each in self._on_the_list(self.ben)], ["dogs", "cats"])
        self.assertEqual(self.ben.delete(f"/api/boorus/{first['id']}").status_code, 200)
        self.assertEqual([each["name"] for each in self._on_the_list(self.ben)], ["dogs"])

    def test_a_saved_booru_is_its_accounts_alone(self):
        post = self._added(self.ann, tags=["public"])
        self._publish()
        saved = self._save()
        booru = f"/api/boorus/{saved['id']}"
        paths = [
            f"{booru}/posts", f"{booru}/posts/{post['id']}", f"{booru}/tags?q=pub",
            f"{booru}/media/thumbs/{post['sha256']}.jpg", f"{booru}/media/posts/{post['sha256']}.png",
        ]
        importing = {"booruId": saved["id"], "postId": post["id"]}
        asked = len(self.asked)
        self.ann.put("/api/boorus/order", json={"ids": [saved["id"]]})
        for person, status in ((self.ann, 404), (self.stranger, 401)):
            answers = [*(person.get(path) for path in paths), person.delete(booru), person.post("/api/uploads/from-booru", json=importing)]
            self.assertEqual({answer.status_code for answer in answers}, {status})
        self.assertEqual((self._on_the_list(self.ann), self._on_the_list(self.ben)), ([], [saved]))
        self.client.patch(f"/api/auth/users/{self.ben.user_id}", json={"may": {"browseBoorus": False}})
        self.addCleanup(self.client.patch, f"/api/auth/users/{self.ben.user_id}", json={"may": {"browseBoorus": True}})
        address = {"address": CATS}
        for answer in (
            *(self.ben.get(path) for path in ["/api/boorus", *paths]), self.ben.post("/api/boorus", json=address),
            self.ben.post("/api/boorus/preview", json=address), self.ben.post("/api/uploads/from-booru", json=importing),
        ):
            self.assertEqual(self._code(answer), (403, "booru_search_disabled"))
        self.assertEqual(len(self.asked), asked)

    def test_only_the_address_of_a_booru_is_asked(self):
        for address in ("", "https://cats.example/", "https://cats.example/b/Cats", "ftp://cats.example/b/cats",
                        "https://me:secret@cats.example/b/cats", "https://cats.example/invite", "https://cats.example/b/../api"):
            for path in ("/api/boorus", "/api/boorus/preview"):
                self.assertEqual(self._code(self.ben.post(path, json={"address": address})), (422, "booru_address_wrong"), address)
        self.assertEqual(self.asked, [])
        self._publish()
        self._save(address="http://cats.example/b/cats")
        self.assertEqual({request.url.scheme for request in self.asked}, {"https"})

    def test_no_address_leads_into_the_home_network(self):
        with socket.create_server(("127.0.0.1", 0)) as inside, patch("app.core.public_fetch._test_transport", None):
            self._forget_answers()
            inside.settimeout(0.5)
            address = f"https://127.0.0.1:{inside.getsockname()[1]}/b/cats"
            self.assertEqual(self._code(self.ben.post("/api/boorus/preview", json={"address": address})), (502, "booru_unreachable"))
            with self.assertRaises(TimeoutError):
                inside.accept()
        # Nor does a redirect lead anywhere else.
        elsewhere = lambda request: httpx.Response(302, headers={"Location": "https://inside.example/api"})  # noqa: E731
        with self._ask_there(elsewhere):
            self.asked.clear()
            self.assertEqual(self._code(self.ben.post("/api/boorus", json={"address": CATS})), (502, "booru_unreachable"))
            self.assertEqual([request.url.host for request in self.asked], ["cats.example"])

    def test_what_another_server_says_is_not_believed(self):
        self._publish()
        booru = f"/api/boorus/{self._save()['id']}"
        good = {"id": 1, "sha256": "a" * 64, "extension": ".png", "rating": "fine", "tags": [
            {"name": "<b>\u202ecat\n</b>" + "x" * 999, "category": [], "color": "url(x)"}, "tag", {"name": 1},
        ], "source": "javascript:alert(1)", "width": -1, "height": True, "duration": float("nan"), "createdAt": "soon",
            "fileUrl": "https://evil.example/x", "thumbUrl": "https://evil.example/x?v=3", "secret": "x"}
        posts = [good, {**good, "sha256": "../x"}, {**good, "extension": ".svg"}, {**good, "extension": []}, {**good, "id": "1"}, None]
        for answer in ({"posts": posts, "total": "9", "page": 1, "pages": 10**9}, {"posts": 1}):
            with self._ask_there(lambda _: httpx.Response(200, content=json.dumps(answer))):
                found = self.ben.get(f"{booru}/posts").json()
        self.assertEqual(found, {"posts": [], "total": 0, "page": 1, "pages": 0})
        with self._ask_there(lambda _: httpx.Response(200, content=json.dumps({"posts": posts, "total": "9", "pages": 10**9}))):
            found = self.ben.get(f"{booru}/posts").json()
        self.assertEqual((found["total"], found["pages"], len(found["posts"])), (0, 1000, 1))
        (post,) = found["posts"]
        (tag,) = post.pop("tags")
        self.assertEqual((tag["name"][:12], len(tag["name"]), tag["category"], tag["color"]), ("<b> cat </b>", 255, "general", "#808080"))
        self.assertEqual(post, {
            "id": 1, "sha256": "a" * 64, "md5": None, "extension": ".png", "fileSize": None, "width": None, "height": None,
            "duration": None, "rating": "unsafe", "createdAt": None, "source": None, "fileChanged": True,
            "fileUrl": f"{booru}/media/posts/{'a' * 64}.png", "thumbUrl": f"{booru}/media/thumbs/{'a' * 64}.jpg?v=3",
        })
        packed = {"Content-Encoding": "gzip"}
        for answer in (
            httpx.Response(200, content=b"<html>"), httpx.Response(200, content=b"[]"),
            httpx.Response(200, content=b" " * (5 * 1024**2 + 1)),
            httpx.Response(302, headers={"Location": "javascript:1"}), httpx.Response(302, headers={"Location": "https://x:port/"}),
            httpx.Response(200, stream=httpx.ByteStream(gzip.compress(b" " * (20 * 1024**2))), headers=packed),
        ):
            with self._ask_there(lambda _: answer):
                self.assertEqual(self._code(self.ben.get(f"{booru}/posts")), (502, "booru_unreachable"))

    def test_nothing_but_pictures_and_videos_is_passed_on(self):
        self._publish()
        booru = f"/api/boorus/{self._save()['id']}"
        file = "b" * 64
        svg, video = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', MP4_START + b"x" * 5000

        def sends(content):
            def answer(request):
                asked = request.headers.get("range", "")[len("bytes="):].partition("-")
                if not asked[1]:
                    return httpx.Response(200, content=content, headers={"Content-Type": "image/png"})
                first, last = int(asked[0]), min(int(asked[2] or len(content)), len(content) - 1)
                part = {"Content-Range": f"bytes {first}-{last}/{len(content)}", "Content-Type": "image/png"}
                return httpx.Response(206, content=content[first:last + 1], headers=part)
            return self._ask_there(answer)

        for content in (svg, b"<html><script>alert(1)</script>", b""):
            with sends(content):
                for path in (f"thumbs/{file}.jpg", f"posts/{file}.png"):
                    for headers in ({}, {"Range": "bytes=9-"}):
                        answer = self.ben.get(f"{booru}/media/{path}", headers=headers)
                        self.assertEqual(self._code(answer), (502, "booru_unreachable"))
        with sends(video):
            self.assertEqual(self.ben.get(f"{booru}/media/thumbs/{file}.jpg").status_code, 502)
            for asked, part in (("bytes=0-1", video[:2]), ("bytes=4900-", video[4900:]), ("", video)):
                answer = self.ben.get(f"{booru}/media/posts/{file}.mp4", headers={"Range": asked} if asked else {})
                self.assertEqual((answer.content, answer.headers["content-type"]), (part, "video/mp4"))
                self.assertEqual((answer.headers["x-content-type-options"], answer.headers["cache-control"][:7]), ("nosniff", "private"))
            asked = len(self.asked)
            for path in (f"posts/{file}.svg", f"thumbs/{file}.png", "posts/..%2F..%2Fserver", f"other/{file}.jpg"):
                self.assertEqual(self.ben.get(f"{booru}/media/{path}").status_code, 404)
            self.assertEqual(len(self.asked), asked)

    def test_one_account_takes_neither_all_connections_nor_all_memory(self):
        from app.boorus import saved
        from app.core import FairSlots

        self._publish()
        mine, theirs = (f"/api/boorus/{self._save(person)['id']}/tags" for person in (self.ben, self.client))
        go_on, waiting = threading.Event(), []
        self.addCleanup(go_on.set)

        def answer(request):
            async def once_told():
                waiting.append(request.url.params["q"])
                await asyncio.to_thread(go_on.wait, 10)
                return httpx.Response(200, stream=httpx.ByteStream(b'{"tags": [{"name": "cat"}]}'))
            return once_told()

        with self._ask_there(answer), patch.object(saved, "_questions", FairSlots(3, each=2)), \
                patch.object(saved, "_MOST_KEPT_BYTES", 200), ThreadPoolExecutor() as pool:
            answers = [pool.submit(self.ben.get, mine, params={"q": f"mine{each}"}) for each in range(4)]
            while len(waiting) < 2:
                time.sleep(0.01)
            answers.append(pool.submit(self.client.get, theirs, params={"q": "theirs"}))
            while "theirs" not in waiting:
                time.sleep(0.01)
            self.assertEqual(len(waiting), 3)
            go_on.set()
            self.assertEqual([each.result().status_code for each in answers], [200] * 5)
            # An answer is about a hundred bytes, so most are not there any more.
            for each in range(4):
                self.ben.get(mine, params={"q": f"mine{each}"})
            self.assertGreaterEqual(len(waiting), 5 + 3)

    def test_a_server_that_asks_to_slow_down_is_left_alone(self):
        self._publish()
        booru = f"/api/boorus/{self._save()['id']}"
        for there, expected in (
            (lambda _: httpx.Response(429, headers={"Retry-After": "120"}), (503, "booru_busy")),
            (lambda _: httpx.Response(500), (502, "booru_unreachable")),
        ):
            with self._ask_there(there):
                self.asked.clear()
                answers = [self.ben.get(f"{booru}/{path}") for path in ("posts", "tags?q=cat", f"media/thumbs/{'c' * 64}.jpg")]
                self.assertEqual({self._code(answer) for answer in answers}, {expected})
                self.assertEqual(len(self.asked), 1)
        self.assertEqual(self._on_the_list(self.ben)[0]["state"], "unreachable")


if __name__ == "__main__":
    unittest.main()
