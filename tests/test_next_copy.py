import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import auto_tag_support as support

support.add_backend_path()

from app.next_copy import SUCCESSOR_ARG, why_it_failed

# What a launcher does: its imports come after the call.
LAUNCHER = """
import sys
from app.next_copy import tell_previous_copy_why
tell_previous_copy_why(sys.argv[1:])
import neko_not_there
"""


class NextCopyTests(unittest.TestCase):
    def test_the_previous_copy_learns_why_the_next_one_did_not_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            ready = Path(tmp) / "ready"
            following = subprocess.run(
                [sys.executable, "-c", LAUNCHER, SUCCESSOR_ARG, "1", str(ready)], cwd=support.BACKEND_PATH, timeout=60
            )
            self.assertNotEqual(following.returncode, 0)
            self.assertIn("neko_not_there", why_it_failed(ready) or "")
            self.assertEqual(list(Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
