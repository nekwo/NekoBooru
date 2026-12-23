"""The key a server signs with: what it proves, and that its private half is told to nobody."""
import importlib.util
import unittest
from pathlib import Path

from publishing_support import PublishingTestCase


@unittest.skipUnless(importlib.util.find_spec("cryptography"), "The cryptography package is not installed")
class ServerKeyTests(PublishingTestCase):
    def test_a_signature_holds_for_one_message_and_the_key_everybody_can_read(self):
        from app.core import is_signed_by, settings, sign

        signature, key = sign(b"hello")
        self.assertEqual(self._seen("/server")["publicKey"], key)
        self.assertEqual(sign(b"hello"), (signature, key))  # it is kept
        self.assertTrue(is_signed_by(key, signature, b"hello"))
        other = ("B" if key[0] == "A" else "A") + key[1:]
        for wrong in ((key, signature, b"hello!"), (other, signature, b"hello"), (key, key, b"hello"), ("", "", b""), ("é", signature, b"hello")):
            self.assertFalse(is_signed_by(*wrong))
        private = Path(settings.config_file).with_name("server.key").read_text().strip()
        self.assertNotIn(private, self.stranger.get("/api/public/v1/server").text)

    def test_a_key_that_cannot_be_read_is_not_replaced(self):
        from app.core import NoServerKey, settings, sign

        sign(b"")
        file = Path(settings.config_file).with_name("server.key")
        self.addCleanup(file.write_text, file.read_text())
        file.write_text("damaged")
        with self.assertRaises(NoServerKey):
            sign(b"")
        self.assertEqual((file.read_text(), self._seen("/server")["publicKey"]), ("damaged", None))


if __name__ == "__main__":
    unittest.main()
