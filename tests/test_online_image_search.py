import asyncio
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class OnlineImageSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)

    def test_parses_danbooru_and_gelbooru_matches(self):
        from app.services import online_image_search

        danbooru = online_image_search.parse_danbooru_matches([
            {
                "id": 42,
                "file_url": "https://cdn.example/danbooru.jpg",
                "source": "https://artist.example/work",
                "image_width": 1200,
                "image_height": 900,
                "rating": "g",
                "md5": "a" * 32,
            }
        ])
        gelbooru = online_image_search.parse_gelbooru_matches({
            "post": [
                {
                    "id": "84",
                    "file_url": "https://cdn.example/gelbooru.png",
                    "source": "https://artist.example/other",
                    "width": 800,
                    "height": 1000,
                    "rating": "safe",
                    "md5": "b" * 32,
                }
            ]
        })

        self.assertEqual(danbooru[0]["postUrl"], "https://danbooru.donmai.us/posts/42")
        self.assertEqual(danbooru[0]["width"], 1200)
        self.assertEqual(gelbooru[0]["postUrl"], "https://gelbooru.com/index.php?page=post&s=view&id=84")
        self.assertEqual(gelbooru[0]["height"], 1000)

    def test_parses_sankaku_matches_with_string_ids(self):
        from app.services import online_image_search

        sankaku = online_image_search.parse_sankaku_matches([
            {
                "id": "y0abNDZNoa2",
                "file_url": "",
                "sample_url": "https://s.sankakucomplex.com/o/62/4e/sample.jpg",
                "width": 373,
                "height": 900,
                "rating": "s",
                "md5": "d" * 32,
            },
            {"id": "../evil"},
        ])

        self.assertEqual(len(sankaku), 1)
        self.assertEqual(sankaku[0]["postUrl"], "https://sankaku.app/posts/y0abNDZNoa2")
        self.assertEqual(sankaku[0]["fileUrl"], "https://s.sankakucomplex.com/o/62/4e/sample.jpg")
        self.assertEqual(sankaku[0]["rating"], "safe")

    def test_exact_lookup_combines_every_board_and_remembers_the_answer(self):
        import httpx
        from app.services import online_image_search

        online_image_search._cache.clear()
        data = b"nekobooru exact lookup"
        md5 = hashlib.md5(data).hexdigest()
        answers = {
            "danbooru.donmai.us": [{"id": 1, "md5": md5}],
            "gelbooru.com": {"post": [{"id": 2, "md5": md5}]},
            "sankakuapi.com": [{"id": "abc3", "md5": md5}],
        }
        real_client, seen = httpx.AsyncClient, {}

        def board(request):
            self.assertNotIn(request.url.host, seen, "a remembered answer must not be asked for again")
            seen[request.url.host] = request.url
            return httpx.Response(200, json=answers[request.url.host])

        def client(**kwargs):
            return real_client(transport=httpx.MockTransport(board), **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            file_path = Path(tmp) / "sample.png"
            file_path.write_bytes(data)
            with patch.object(online_image_search.httpx, "AsyncClient", client), patch.object(
                online_image_search, "gelbooru_credentials", return_value=("9455", "gelbooru_test_secret")
            ):
                result = asyncio.run(online_image_search.find_exact_online_matches(file_path))
                again = asyncio.run(online_image_search.find_exact_online_matches(file_path))

        self.assertEqual(again, result)
        self.assertEqual(result["md5"], md5)
        self.assertEqual([row["provider"] for row in result["matches"]], ["danbooru", "gelbooru", "sankaku"])
        self.assertEqual([row["count"] for row in result["providers"]], [1, 1, 1])
        self.assertEqual({url.params["tags"] for url in seen.values()}, {f"md5:{md5}"})
        self.assertEqual(seen["gelbooru.com"].params["user_id"], "9455")
        self.assertEqual(seen["gelbooru.com"].params["api_key"], "gelbooru_test_secret")
        self.assertNotIn("gelbooru_test_secret", str(result))


if __name__ == "__main__":
    unittest.main()
