import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch


class SiteImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)

    def setUp(self):
        from app.boorus import gelbooru

        gelbooru._tag_category_cache.clear()

    def test_gelbooru_search_replays_the_page_and_keeps_its_order(self):
        from app.boorus import dapi, gelbooru

        def post(post_id, tags, file_url=True):
            return {
                "id": post_id,
                "file_url": f"https://img.example/{post_id}.png" if file_url else "",
                "tags": tags,
                "rating": "general",
                "width": 100,
                "height": 200,
            }

        fetch = AsyncMock(side_effect=[
            {"post": [post(3, "templus solo"), post(1, "templus azur_lane"), post(2, "templus", file_url=False)]},
            {"post": [post(7, "templus azur_lane")]},
            {"tag": [
                {"name": "templus", "type": 1},
                {"name": "azur_lane", "type": 3},
                {"name": "solo", "type": 0},
            ]},
        ])
        with patch.object(dapi, "gelbooru_credentials", return_value=("10", "secret")), patch.object(
            gelbooru, "fetch_json", fetch
        ):
            result = asyncio.run(gelbooru.gelbooru_search_for_import("templus  rating:general", 84, [1, 7, 3, 2, 1]))

        page_call = fetch.await_args_list[0].args[0]
        self.assertEqual(page_call["tags"], "templus rating:general")
        self.assertEqual(page_call["pid"], 2)
        self.assertEqual(page_call["limit"], 42)
        self.assertEqual(page_call["api_key"], "secret")
        self.assertEqual(fetch.await_args_list[1].args[0]["id"], 7)
        self.assertEqual(len(fetch.await_args_list), 3)
        self.assertEqual([item["postId"] for item in result["posts"]], [1, 7, 3])
        self.assertEqual(result["posts"][0]["fileUrl"], "https://img.example/1.png")
        self.assertEqual(result["posts"][0]["tagCategories"]["templus"], "artist")
        self.assertEqual(result["posts"][0]["tagCategories"]["azur_lane"], "copyright")
        self.assertIn("gelbooru_7", result["posts"][1]["tags"])
        self.assertEqual([item["postId"] for item in result["missing"]], [2])

    def test_gelbooru_tag_types_are_cached_between_pages(self):
        from app.boorus import dapi, gelbooru

        fetch = AsyncMock(side_effect=[
            {"post": [{"id": 1, "file_url": "https://img.example/1.png", "tags": "templus"}]},
            {"tag": [{"name": "templus", "type": 1}]},
            {"post": [{"id": 2, "file_url": "https://img.example/2.png", "tags": "templus"}]},
        ])
        with patch.object(dapi, "gelbooru_credentials", return_value=("10", "secret")), patch.object(
            gelbooru, "fetch_json", fetch
        ):
            asyncio.run(gelbooru.gelbooru_search_for_import("templus", 0, [1]))
            second = asyncio.run(gelbooru.gelbooru_search_for_import("templus", 42, [2]))

        self.assertEqual(len(fetch.await_args_list), 3)
        self.assertEqual(second["posts"][0]["tagCategories"]["templus"], "artist")

    def test_gelbooru_search_needs_posts_and_credentials(self):
        from app.boorus import dapi, gelbooru

        with self.assertRaises(ValueError):
            asyncio.run(gelbooru.gelbooru_search_for_import("x", 0, []))
        with patch.object(dapi, "gelbooru_credentials", return_value=None):
            with self.assertRaises(PermissionError):
                asyncio.run(gelbooru.gelbooru_search_for_import("x", 0, [1]))
            with self.assertRaisesRegex(PermissionError, "needs an API user id and key"):
                asyncio.run(gelbooru.gelbooru_post_for_import(123))

    def test_gelbooru_import_uses_original_file_and_categories(self):
        import httpx
        from app.boorus import dapi, gelbooru

        real_client, seen = httpx.AsyncClient, []

        def board(request):
            seen.append(request.url)
            if request.url.params["s"] == "post":
                return httpx.Response(200, json={"post": [{
                    "id": 123,
                    "file_url": "https://img.example/original.png",
                    "sample_url": "https://img.example/sample.jpg",
                    "tags": "asuka_soryu_langley neon_genesis_evangelion solo",
                    "rating": "explicit",
                    "source": "https://artist.example/work",
                    "width": 2400,
                    "height": 3200,
                }]})
            return httpx.Response(200, json={"tag": [
                {"name": "asuka_soryu_langley", "type": 4},
                {"name": "neon_genesis_evangelion", "type": 3},
                {"name": "solo", "type": 0},
            ]})

        def client(**kwargs):
            return real_client(transport=httpx.MockTransport(board), **kwargs)

        with patch.object(dapi, "gelbooru_credentials", return_value=("10", "secret")), patch.object(
            gelbooru.httpx, "AsyncClient", client
        ):
            result = asyncio.run(gelbooru.gelbooru_post_for_import(123))

        self.assertEqual(result["fileUrl"], "https://img.example/original.png")
        self.assertEqual(result["safety"], "unsafe")
        self.assertEqual(result["tagCategories"]["asuka_soryu_langley"], "character")
        self.assertEqual(result["tagCategories"]["neon_genesis_evangelion"], "copyright")
        self.assertIn("gelbooru_123", result["tags"])
        self.assertEqual((seen[0].host, seen[0].path), ("gelbooru.com", "/index.php"))
        self.assertEqual((seen[0].params["user_id"], seen[0].params["api_key"]), ("10", "secret"))

    def test_gelbooru_import_decodes_html_escaped_tags_and_source(self):
        from app.boorus import dapi, gelbooru

        fetch = AsyncMock(side_effect=[
            {"post": [{
                "id": 5,
                "file_url": "https://img.example/5.png",
                "tags": "girls&#039;_frontline &gt;_&lt; tom_&amp;_jerry solo &gt;_&lt;",
                "rating": "general",
                "source": "https://example.com/a?x=1&amp;y=2",
            }]},
            {"tag": [
                {"name": "girls&#039;_frontline", "type": 3},
                {"name": "&gt;_&lt;", "type": 0},
                {"name": "tom_&amp;_jerry", "type": 3},
            ]},
        ])
        with patch.object(dapi, "gelbooru_credentials", return_value=("10", "secret")), patch.object(
            gelbooru, "fetch_json", fetch
        ):
            result = asyncio.run(gelbooru.gelbooru_post_for_import(5))

        self.assertEqual(result["tags"], ["girls'_frontline", ">_<", "tom_&_jerry", "solo", "gelbooru_5"])
        self.assertEqual(fetch.await_args_list[1].args[0]["names"], "girls'_frontline >_< tom_&_jerry solo")
        self.assertEqual(result["tagCategories"]["girls'_frontline"], "copyright")
        self.assertEqual(result["tagCategories"]["tom_&_jerry"], "copyright")
        self.assertEqual(result["remoteSource"], "https://example.com/a?x=1&y=2")
        # Unescaped text is left alone.
        self.assertEqual(gelbooru._post_tags({"tags": "a&b c;d &unknown;"}), ["a&b", "c;d", "&unknown;"])

    def test_a_slow_gelbooru_is_waited_for_and_told_apart_from_an_unreachable_one(self):
        import httpx
        from app.boorus import dapi, gelbooru

        real_client = httpx.AsyncClient
        for error, message in (
            (httpx.ReadTimeout, "responding too slowly"),
            (httpx.ConnectTimeout, "could not be reached"),
            (httpx.ConnectError, "could not be reached"),
            # The extension waits and retries when it reads this status.
            (None, "HTTP 429"),
        ):
            seen = []

            def fail(request):
                seen.append(request.extensions["timeout"])
                if error is None:
                    return httpx.Response(429)
                raise error("failed", request=request)

            def client(**kwargs):
                return real_client(transport=httpx.MockTransport(fail), **kwargs)

            with self.subTest(message=message), patch.object(
                dapi, "gelbooru_credentials", return_value=("10", "secret")
            ), patch.object(gelbooru.httpx, "AsyncClient", client):
                with self.assertRaisesRegex(RuntimeError, message):
                    asyncio.run(gelbooru.gelbooru_post_for_import(123))
                self.assertEqual(seen[0]["read"], 30.0)
                self.assertEqual(seen[0]["connect"], 10.0)


if __name__ == "__main__":
    unittest.main()
