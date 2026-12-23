"""Shared by the tests of published boorus (not a test module itself)."""
from server_library_support import ServerLibraryTestCase

API = "/api/public/v1"


class PublishingTestCase(ServerLibraryTestCase):
    """Publishing is on, and "ann" has a library to publish. ``stranger`` has no account."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.stranger = type(cls.client)(cls.client.app)
        cls.stranger.portal = cls.client.portal

    def setUp(self):
        super().setUp()
        self._switch(True)
        self.addCleanup(self._forget_visitors)

    def _forget_visitors(self):
        from app.publishing import posts
        from app.publishing.routes import public

        posts._counted.clear()  # another test's library may have the same owner id
        for limit in (public._SEARCHES, public._PICTURES):
            limit._clean_at.clear()

    def _added(self, person, content=None, **body):
        post = super()._added(person, content, **body)
        self.addCleanup(person.delete, f"/api/posts/{post['id']}")
        return post

    def _switch(self, enabled):
        answer = self.client.put("/api/admin/publishing", json={"enabled": enabled})
        self.assertEqual(answer.status_code, 200, answer.text)

    def _publish(self, person=None, library="mine", **form):
        """Safe posts with the tag "public" as the booru "cats", unless the form says otherwise."""
        person = person or self.ann
        form = {"name": "cats", "ratings": ["safe"], "requiredTags": ["public"], "enabled": True, **form}
        answer = person.put(f"/api/publishing/booru?library={library}", json=form)
        self.assertEqual(answer.status_code, 200, answer.text)
        self.addCleanup(person.delete, f"/api/publishing/booru?library={library}")
        return answer.json()

    def _seen(self, path="/boorus/cats/posts", **query):
        answer = self.stranger.get(f"{API}{path}", params=query)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def _seen_ids(self, **query):
        return {post["id"] for post in self._seen(**query)["posts"]}

    def _gone(self, *paths):
        for path in paths:
            answer = self.stranger.get(path)
            self.assertEqual((answer.status_code, answer.json()), (404, {"detail": "Not found"}), path)
