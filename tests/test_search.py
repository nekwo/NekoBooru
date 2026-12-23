import asyncio
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path


class AliasAwareSearchTests(unittest.TestCase):
    """A tag alias must be honored by search, not just by tag writes.

    Tagging a post with an alias already resolves to its target (see
    app.tags.process_tags_for_post). Search matched Tag rows directly with no
    equivalent lookup, so searching the alias spelling silently returned
    nothing even though the post was findable under its target tag.
    """

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls._env_keys = [
            "NEKO_CONFIG_DIR",
            "NEKO_CONFIG_FILE",
            "NEKO_DATA_DIR",
            "NEKO_LOGS_DIR",
            "NEKO_MODELS_DIR",
            "NEKO_RUNTIMES_DIR",
            "NEKO_CACHE_DIR",
        ]
        cls._previous_env = {key: os.environ.get(key) for key in cls._env_keys}
        root = Path(cls.tmp.name)
        os.environ.update({
            "NEKO_CONFIG_DIR": str(root / "config"),
            "NEKO_CONFIG_FILE": str(root / "config" / "settings.json"),
            "NEKO_DATA_DIR": str(root / "data"),
            "NEKO_LOGS_DIR": str(root / "logs"),
            "NEKO_MODELS_DIR": str(root / "models"),
            "NEKO_RUNTIMES_DIR": str(root / "runtimes"),
            "NEKO_CACHE_DIR": str(root / "cache"),
        })
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)
        from fastapi.testclient import TestClient
        from app.main import app
        from app.core.database import reset_engine_for_tests

        # app.core.database's engine is a module-level singleton fixed at first
        # import; under `unittest discover` every test class in the process
        # would otherwise share whichever class's database happened to be
        # created first, regardless of this class's own NEKO_DATA_DIR above.
        reset_engine_for_tests()

        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()
        cls.post_id = asyncio.run(cls._seed_aliased_post())

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)
        from app.core import get_engine

        asyncio.run(get_engine().dispose())
        sys.path.pop(0)
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.tmp.cleanup()

    @staticmethod
    async def _seed_aliased_post():
        from app.core import async_session
        from app.models import Post, Tag, TagAlias, TagCategory

        async with async_session() as session:
            # Categories are seeded per-user now (ensure_default_categories),
            # and this test never creates a user - so seed the one category
            # it needs directly rather than relying on a global default.
            category = TagCategory(name="character", color="#00c853")
            session.add(category)
            await session.flush()
            target = Tag(name="coral_pokemon", display_name="coral (pokemon)", category_id=category.id)
            session.add(target)
            await session.flush()

            digest = hashlib.sha256(b"alias-search-test").hexdigest()
            post = Post(sha256=digest, filename="alias.jpg", extension=".jpg", file_size=1)
            post.tags.append(target)
            session.add(post)
            session.add(TagAlias(alias_name="sango_pokemon", target_id=target.id))
            await session.commit()
            return post.id

    def test_searching_an_alias_finds_posts_tagged_with_its_target(self):
        """Semantic search replaces the tag conditions outright, so it needs its
        own alias lookup and its own handling of the booru spelling."""
        from app.core import async_session
        from app.library.search import search_posts

        async def _search(query, semantic):
            async with async_session() as session:
                return await search_posts(session, query=query, semantic_search=semantic)

        for query in ("sango", "sango_(pokemon)", "Coral_(Pokemon)", "coral_pokemon"):
            for semantic in (False, True):
                with self.subTest(query=query, semantic=semantic):
                    posts, total = asyncio.run(_search(query, semantic))
                    self.assertEqual(total, 1)
                    self.assertEqual(posts[0].id, self.post_id)

    def test_a_partly_matching_alias_does_not_hide_the_searched_tag(self):
        """The series tag "pokemon" also matches the alias "sango_pokemon";
        that used to swap the whole search for the alias's one character."""
        from app.core import async_session
        from app.models import Post, Tag
        from app.library.search import search_posts

        async def _run():
            async with async_session() as session:
                post = Post(sha256="e" * 64, filename="series.jpg", extension=".jpg", file_size=1)
                post.tags.append(Tag(name="pokemon"))
                session.add(post)
                await session.commit()
                found = [
                    {p.id for p in (await search_posts(session, query="pokemon", semantic_search=semantic))[0]}
                    for semantic in (False, True)
                ]
                series_id = post.id
                await session.delete(post)
                await session.commit()
                return series_id, found

        series_id, found = asyncio.run(_run())
        for ids in found:
            self.assertEqual(ids, {series_id, self.post_id})

    def test_a_filter_name_without_a_colon_is_a_tag(self):
        """ "pool" is a common tag; semantic expansion used to drop the word."""
        from app.core import async_session
        from app.library.search import search_posts

        async def _search(semantic):
            async with async_session() as session:
                return (await search_posts(session, query="sango pool", semantic_search=semantic))[1]

        self.assertEqual([asyncio.run(_search(semantic)) for semantic in (False, True)], [0, 0])

    def test_semantic_search_keeps_the_rating_filters(self):
        """The gallery's rating checkboxes append -safety:<rating>; semantic
        expansion used to drop them, so unticking "safe" filtered nothing once
        a tag was typed. The fixture post is safe."""
        from app.core import async_session
        from app.library.search import search_posts

        async def _search(query):
            async with async_session() as session:
                return await search_posts(session, query=query, semantic_search=True)

        _, hidden = asyncio.run(_search("sango -safety:safe"))
        self.assertEqual(hidden, 0)
        posts, shown = asyncio.run(_search("sango -safety:unsafe"))
        self.assertEqual(shown, 1)
        self.assertEqual(posts[0].id, self.post_id)


class BooruSuggestRateLimitTests(unittest.TestCase):
    """Typing must not turn into a request per keystroke against public boorus.

    Everything here is about what does *not* leave the machine: the guards in
    app.boorus.suggest that stand between the keyboard and Danbooru/Gelbooru.
    """

    @classmethod
    def setUpClass(cls):
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)

    def setUp(self):
        from app.boorus import suggest

        suggest.clear_cache()
        self.addCleanup(suggest.clear_cache)

    def _rows(self, *names):
        return [
            {
                "name": name,
                "displayName": name.replace("_", " "),
                "category": "character",
                "usageCount": 0,
                "remoteCount": 10,
                "remote": True,
                "source": "danbooru",
            }
            for name in names
        ]

    def _found(self, *names):
        from app.boorus.suggest import BooruTags

        return BooruTags(self._rows(*names))

    def test_gelbooru_is_asked_when_danbooru_has_nothing_that_fits(self):
        from unittest.mock import AsyncMock, patch

        from app.boorus import suggest

        # Danbooru corrects spelling: a full list, and none of it is what was typed.
        danbooru = [{"value": f"other_{index}", "category": 0, "post_count": 10} for index in range(10)]
        gelbooru = [{"value": "hoshino_ai", "category": "character", "post_count": 5}]
        with patch.object(suggest, "get_json", AsyncMock(side_effect=[danbooru, gelbooru])):
            found = asyncio.run(suggest.suggest_tags("hoshino"))
        self.assertEqual((found.tags[0]["name"], found.tags[0]["source"]), ("hoshino_ai", "gelbooru"))
        self.assertEqual((len(found.tags), found.unanswered), (10, ()))

    def test_repeat_queries_are_served_from_cache(self):
        from unittest.mock import AsyncMock, patch

        from app.boorus import suggest

        fetch = AsyncMock(return_value=self._found("hoshino_ai"))
        with patch.object(suggest, "_fetch_suggestions", fetch):
            first = asyncio.run(suggest.suggest_tags("hoshino"))
            second = asyncio.run(suggest.suggest_tags("hoshino"))
        self.assertEqual([row["name"] for row in first.tags], ["hoshino_ai"])
        self.assertEqual(first, second)
        self.assertEqual(fetch.await_count, 1)

    def test_a_name_is_asked_for_although_its_beginning_found_nothing(self):
        """Danbooru corrects a misspelled name once enough of it is there."""
        from unittest.mock import AsyncMock, patch

        from app.boorus import suggest

        fetch = AsyncMock(side_effect=[self._found(), self._found("hatsune_miku")])
        with patch.object(suggest, "_fetch_suggestions", fetch):
            self.assertEqual(asyncio.run(suggest.suggest_tags("hatsunw_mi")).tags, [])
            found = asyncio.run(suggest.suggest_tags("hatsunw_miku"))

        self.assertEqual([row["name"] for row in found.tags], ["hatsune_miku"])

    def test_a_failed_lookup_is_not_remembered_as_no_matches(self):
        """A timeout answers empty like a real miss, but caching it would blank
        the term for the whole TTL."""
        from unittest.mock import AsyncMock, patch

        from app.boorus import suggest

        fetch = AsyncMock(side_effect=[suggest.BooruTags([], ("danbooru",)), self._found("hoshino_ai")])
        with patch.object(suggest, "_fetch_suggestions", fetch):
            self.assertEqual(asyncio.run(suggest.suggest_tags("hoshino")).tags, [])
            retried = asyncio.run(suggest.suggest_tags("hoshino"))
        self.assertEqual([row["name"] for row in retried.tags], ["hoshino_ai"])
        self.assertEqual(fetch.await_count, 2)

    def test_one_silent_board_does_not_make_a_tag_unknown(self):
        """Danbooru fails and Gelbooru has never heard of it: the next try asks again."""
        from unittest.mock import AsyncMock, patch

        from app.boorus import suggest

        danbooru = [{"value": "hoshino_ai", "category": 4, "post_count": 10}]
        with patch.object(suggest, "get_json", AsyncMock(side_effect=[None, [], danbooru, []])):
            self.assertEqual(asyncio.run(suggest.suggest_tags("hoshino")), ([], ("danbooru",)))
            retried = asyncio.run(suggest.suggest_tags("hoshino"))
        self.assertEqual([row["name"] for row in retried.tags], ["hoshino_ai"])

    def test_the_budget_stops_a_burst_of_distinct_queries(self):
        from unittest.mock import AsyncMock, patch

        from app.boorus import suggest

        fetch = AsyncMock(return_value=self._found("anything"))
        with patch.object(suggest, "_fetch_suggestions", fetch):
            for index in range(suggest.RATE_LIMIT_BURST + 5):
                asyncio.run(suggest.suggest_tags(f"term{index}x"))
        # The bucket refills while the loop runs, so the exact number is timing
        # dependent; what matters is that it is bounded well below the demand.
        self.assertLessEqual(fetch.await_count, suggest.RATE_LIMIT_BURST + 2)
        self.assertGreaterEqual(fetch.await_count, suggest.RATE_LIMIT_BURST)

    def test_concurrent_identical_queries_make_one_request(self):
        from unittest.mock import patch

        from app.boorus import suggest

        calls = 0

        async def slow_fetch(term, *, limit, timeout):
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return self._found("hoshino_ai")

        async def _race():
            return await asyncio.gather(
                *(suggest.suggest_tags("hoshino") for _ in range(5))
            )

        with patch.object(suggest, "_fetch_suggestions", slow_fetch):
            results = asyncio.run(_race())
        self.assertEqual(calls, 1)
        for rows in results:
            self.assertEqual([row["name"] for row in rows.tags], ["hoshino_ai"])

    def test_a_rate_limited_board_is_left_alone_until_its_cooldown_expires(self):
        import httpx

        from app.boorus import outbound, suggest

        # A past HTTP-date or missing Retry-After falls back to a default wait.
        for header in ({"Retry-After": "120"}, {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}, {}):
            suggest.clear_cache()
            requests = []

            def handler(request: httpx.Request) -> httpx.Response:
                requests.append(str(request.url))
                return httpx.Response(429, headers=header, json=[])

            async def _call():
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    return [
                        await outbound.get_json(client, "https://example.test/a", "danbooru"),
                        await outbound.get_json(client, "https://example.test/b", "danbooru"),
                        # A different board is not punished for this one's answer.
                        await outbound.get_json(client, "https://example.test/c", "gelbooru"),
                    ]

            with self.subTest(header=header):
                self.assertEqual(asyncio.run(_call()), [None, None, None])
                # The second danbooru call never went out; gelbooru's did.
                self.assertEqual(requests, ["https://example.test/a", "https://example.test/c"])

    def test_gelbooru_is_asked_with_the_saved_credentials_or_anonymously(self):
        from unittest.mock import patch

        from app.boorus import suggest

        for saved, sent in ((("9455", "gelbooru_test_secret"), ("9455", "gelbooru_test_secret")), (None, (None, None))):
            with patch.object(suggest, "gelbooru_credentials", return_value=saved):
                params = suggest._gelbooru_query("hoshino", 10)
            self.assertEqual((params.get("user_id"), params.get("api_key")), sent)

    def test_httpx_access_log_redacts_gelbooru_api_key(self):
        import logging

        from app.boorus import outbound

        record = logging.LogRecord(
            "httpx",
            logging.INFO,
            __file__,
            1,
            "HTTP Request: GET %s",
            ("https://gelbooru.com/index.php?user_id=9455&api_key=gelbooru_test_secret",),
            None,
        )
        self.assertTrue(outbound._HttpxCredentialFilter().filter(record))
        self.assertNotIn("gelbooru_test_secret", record.getMessage())
        self.assertIn("api_key=%5Bredacted%5D", record.getMessage())


class HashSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)

    def test_hash_and_colon_queries_find_the_right_posts(self):
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core import Base
        from app.models import Post, Tag
        from app.library.search import search_posts

        filename_md5 = "5b0a745707109a96fe76320c74aa04ab"
        source_md5 = "bf25b66d031d7658d9790cdf73a73e2e"
        content_sha = "abcdef12" + "3" * 56
        file_md5 = "0123456789abcdef" * 2

        async def exercise():
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
                sessions = async_sessionmaker(engine, expire_on_commit=False)
                async with sessions() as session:
                    session.add_all([
                        Post(
                            sha256=content_sha,
                            filename=f"sample_{filename_md5}.jpg",
                            extension=".jpg",
                            file_size=1,
                            safety="safe",
                        ),
                        Post(
                            sha256="4" * 64,
                            filename="renamed.jpg",
                            extension=".jpg",
                            file_size=1,
                            safety="unsafe",
                            source=f"https://img4.gelbooru.com/images/bf/25/{source_md5}.png",
                        ),
                        Post(
                            sha256="5" * 64,
                            filename="unrelated.jpg",
                            md5=file_md5,
                            extension=".jpg",
                            file_size=1,
                            safety="safe",
                            tags=[Tag(name="beatrice_re:zero"), Tag(name="deadbeef")],
                        ),
                    ])
                    await session.commit()

                    cases = {
                        filename_md5: 1,
                        filename_md5.upper(): 1,
                        f"md5:{filename_md5}": 1,
                        f"hash:{filename_md5}": 1,
                        source_md5: 1,
                        f"md5:{source_md5}": 1,
                        f"md5:{file_md5.upper()}": 1,
                        f"-md5:{file_md5}": 2,
                        file_md5: 1,
                        f"hash:{file_md5.upper()}": 1,
                        f"-hash:{file_md5}": 2,
                        f"sha256:{file_md5}": 0,
                        f"hash:{file_md5[:8]}": 0,
                        f"hash:{content_sha[:32]}": 1,
                        content_sha: 1,
                        "hash:abcdef12": 1,
                        "sha256:abcdef12": 1,
                        f"hash:{filename_md5} safety:safe": 1,
                        f"hash:{filename_md5} safety:unsafe": 0,
                        f"-hash:{filename_md5}": 2,
                        "hash:not-a-hash": 0,
                        "md5:abcdef12": 0,
                        # Too short for a hash, and a colon that is no filter: both are tags.
                        "deadbeef": 1,
                        "beatrice_re:zero": 1,
                        "beatrice_re:zero safety:unsafe": 0,
                        "-beatrice_re:zero": 2,
                        "-beatrice_re:zero -safety:unsafe": 1,
                    }
                    for query, expected in cases.items():
                        with self.subTest(query=query):
                            posts, total = await search_posts(session, query=query)
                            self.assertEqual(total, expected)
                            self.assertEqual(len(posts), expected)
            finally:
                await engine.dispose()

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
