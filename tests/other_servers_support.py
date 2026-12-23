"""Shared by the tests that have a second NekoBooru to ask (not a test module itself)."""
from contextlib import contextmanager
from unittest.mock import patch

import httpx

from publishing_support import PublishingTestCase

CATS = "https://cats.example/b/cats"


class _Body(httpx.AsyncByteStream):
    def __init__(self, stream):
        self._stream = stream

    async def __aiter__(self):
        for chunk in self._stream:
            yield chunk


class OtherServersTestCase(PublishingTestCase):
    """Accounts may browse boorus. "ann" publishes, and "ben" sees it as a booru of another server."""

    def setUp(self):
        super().setUp()
        self.client.put("/api/settings/booru-search", json={"enabled": True})
        self.addCleanup(self.client.put, "/api/settings/booru-search", json={"enabled": False})
        self.addCleanup(self._forget_answers)
        self.asked = []
        there = self._ask_there(httpx.ASGITransport(app=self.client.app).handle_async_request)
        there.__enter__()
        self.addCleanup(there.__exit__, None, None, None)

    def _forget_answers(self):
        from app.boorus import close_other_servers, outbound, relay, saved
        from app.boorus.routes import saved as saved_routes

        outbound.clear_cooldowns()
        saved_routes._ADDRESSES._clean_at.clear()
        for kept in (saved._kept, saved._previews, relay._known):
            kept.clear()
        self.client.portal.call(close_other_servers)

    @contextmanager
    def _ask_there(self, answer):
        """Whatever another server is asked goes to ``answer``, and to the list of what was asked."""
        async def heard(request):
            self.asked.append(request)
            answered = answer(request)
            if isinstance(answered, httpx.Response):  # which has read its body already, as none from a server has
                return httpx.Response(answered.status_code, headers=answered.headers, stream=_Body(answered.stream))
            return await answered

        with patch("app.core.public_fetch._test_transport", httpx.MockTransport(heard)):
            self._forget_answers()
            yield
            self._forget_answers()

    def _save(self, person=None, address=CATS):
        person = person or self.ben
        answer = person.post("/api/boorus", json={"address": address})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.addCleanup(person.delete, f"/api/boorus/{answer.json()['id']}")
        return answer.json()

    def _code(self, answer):
        return answer.status_code, answer.json()["detail"]["code"]
