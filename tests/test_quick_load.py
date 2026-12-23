import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
# What a launcher does: its imports between the two calls.
LAUNCHER = """
from app.quick_load import quick_load
loaded = quick_load(hurry=True)
import neko_probe
loaded()
print(neko_probe.VALUE)
"""


class QuickLoadTests(unittest.TestCase):
    def test_a_start_loads_the_files_as_they_are_now(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp) / "neko_probe.py"
            env = {**os.environ, "NEKO_CACHE_DIR": tmp, "PYTHONPATH": os.pathsep.join([str(BACKEND), tmp])}
            env.pop("PYTHONDONTWRITEBYTECODE", None)

            def start() -> str:
                result = subprocess.run(
                    [sys.executable, "-c", LAUNCHER], env=env, capture_output=True, text=True, timeout=60
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout.strip()

            module.write_text("VALUE = 1\n", encoding="utf-8")
            self.assertEqual(start(), "1")
            listed = Path(tmp) / "loaded-modules.txt"
            self.assertIn(str(module), listed.read_text(encoding="utf-8").splitlines())
            self.assertEqual(start(), "1")  # read ahead this time

            module.write_text("VALUE = 2\n", encoding="utf-8")
            os.utime(module, (1, 1))
            self.assertEqual(start(), "2")

            for broken in (b"\xff\x00 no list", f"{tmp}\n{tmp}/gone.py\n\0.py\n".encode()):
                listed.write_bytes(broken)
                self.assertEqual(start(), "2")


if __name__ == "__main__":
    unittest.main()
