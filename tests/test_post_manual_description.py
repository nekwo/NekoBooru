import unittest

import auto_tag_support as support


class ManualDescriptionApiTests(support.AutoTagApiTestCase):
    def test_a_post_without_a_description_can_get_one(self):
        post = self._upload_image_post(tags=["manual_description_probe"])
        self.assertEqual(self.client.get(f"/api/posts/{post['id']}/ai-analysis").json()["results"], [])

        empty = self.client.post(f"/api/posts/{post['id']}/ai-analysis/manual", json={"description": "   "})
        self.assertEqual(empty.status_code, 422, empty.text)

        saved = self.client.post(
            f"/api/posts/{post['id']}/ai-analysis/manual",
            json={"description": "A cat asleep on a keyboard"},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        [analysis] = saved.json()["results"]
        self.assertEqual(analysis["modelId"], "manual")
        self.assertEqual(analysis["rationale"], "A cat asleep on a keyboard")

        # Saving again replaces the manual description rather than adding a second one.
        again = self.client.post(f"/api/posts/{post['id']}/ai-analysis/manual", json={"description": "A dog"})
        self.assertEqual([row["rationale"] for row in again.json()["results"]], ["A dog"])

    def test_uploader_tag_follows_the_booru_user_shape(self):
        from app.services.upload_jobs import uploader_tag

        self.assertEqual(uploader_tag("youtube", "@thebluehorizon_ai"), "youtube_user_thebluehorizon_ai")
        self.assertEqual(uploader_tag("reddit", "Some-User"), "reddit_user_some_user")
        self.assertIsNone(uploader_tag("youtube", None))
        self.assertIsNone(uploader_tag("youtube", "@"))

    def test_source_description_is_the_title_then_the_video_id(self):
        from app.routers.upload_jobs import source_description

        source = {"title": "GTA 6 Anime Edition", "videoId": "BdGpTc_VzJw", "provider": "youtube"}
        self.assertEqual(source_description(source), "GTA 6 Anime Edition\nBdGpTc_VzJw")
        self.assertEqual(source_description({"title": "Only a title"}), "Only a title")
        self.assertEqual(source_description({}), "")

    def test_missing_post_is_not_found(self):
        response = self.client.post("/api/posts/999999/ai-analysis/manual", json={"description": "x"})
        self.assertEqual(response.status_code, 404, response.text)


if __name__ == "__main__":
    unittest.main()
