"""Updating yt-dlp from Settings, with pip and in a packaged app, which has none. Nothing is really installed."""
import hashlib
import io
import json
import threading
import time
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

import auto_tag_support as support

FILES = "https://files.pythonhosted.org/packages/"


def _package(version, node="20.17.0"):
    """The files of a yt-dlp that knows no more than to say what it is."""
    runtime = f"""
from types import SimpleNamespace as Some
info = Some(name="node", version="{node}", supported={int(node.split(".")[0]) >= 22})
supported_js_runtimes = Some(value={{"node": lambda: Some(info=info)}})
"""
    return {
        "yt_dlp/__init__.py": "from . import version", "yt_dlp/version.py": f"__version__ = '{version}'\n",
        "yt_dlp/globals.py": runtime, "yt_dlp/dependencies.py": "import yt_dlp_ejs",
    }


class YtdlpUpdateTests(support.AutoTagApiTestCase):
    def setUp(self):
        from app.system.ytdlp_updates import YtdlpUpdateJob

        self.wheels, self.releases = {}, {}
        own_job = patch("app.system.ytdlp_updates._job", YtdlpUpdateJob())
        own_job.start()
        self.addCleanup(own_job.stop)

    def _publish(self, name, version, files, requires=()):
        content = io.BytesIO()
        with zipfile.ZipFile(content, "w") as archive:
            for path, text in files.items():
                archive.writestr(path, text)
        url = f"{FILES}{name}-{version}.whl"
        self.wheels[url] = content.getvalue()
        file = {"packagetype": "bdist_wheel", "url": url, "filename": f"{name}.whl",
                "digests": {"sha256": hashlib.sha256(content.getvalue()).hexdigest()}}
        release = {"info": {"name": name, "version": version, "requires_dist": list(requires)}, "urls": [file]}
        for address in (f"https://pypi.org/pypi/{name}/json", f"https://pypi.org/pypi/{name}/{version}/json"):
            self.releases[address] = json.dumps(release).encode()

    def _pypi(self, request, timeout=None):
        content = {**self.releases, **self.wheels}.get(request.full_url)
        if content is None:
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)
        return io.BytesIO(content)

    def _update(self, target="latest"):
        started = self.client.post("/api/settings/ytdlp/update", json={"target": target})
        self.assertEqual(started.status_code, 200, started.text)
        deadline = time.monotonic() + 40
        while (status := self.client.get("/api/settings/ytdlp").json())["job"]["status"] in {"queued", "running"}:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        return status

    def test_pip_also_brings_the_part_for_youtube_that_fits(self):
        commands = []

        def pip(command, **_options):
            commands.append(command)
            return SimpleNamespace(poll=lambda: 0, returncode=0)

        with patch("app.system.ytdlp_updates.subprocess", SimpleNamespace(Popen=pip, STDOUT=None)):
            self.assertEqual(self._update()["job"]["status"], "completed")
            self.assertEqual(self._update("2026.3.17")["job"]["status"], "completed")
            self.assertEqual([command[-1] for command in commands], ["yt-dlp[default,deno]", "yt-dlp[default,deno]==2026.3.17"])
            # A 32-bit Raspberry Pi, for one, has no Deno, and still gets its yt-dlp.
            with patch("app.system.ytdlp_updates.platform.machine", return_value="armv7l"):
                self._update()
            self.assertEqual(commands[-1][-1], "yt-dlp[default]")

    def test_a_packaged_app_uses_an_update_only_when_it_is_whole_and_runs(self):
        fits = ['yt-dlp-ejs==0.9.0; extra == "default"']
        self._publish("yt-dlp-ejs", "0.9.0", {"yt_dlp_ejs/__init__.py": "version = '0.9.0'"})
        self._publish("yt-dlp-ejs", "1.0.0", {"yt_dlp_ejs/__init__.py": "version = '1.0.0'"})
        self._publish("yt-dlp", "3000.1.1", _package("3000.1.1"), fits)
        with patch("app.system.ytdlp_updates.is_frozen", return_value=True), \
                patch("app.system.ytdlp_wheels.urlopen", self._pypi):
            status = self._update()
            self.assertEqual((status["job"]["status"], status["version"]), ("completed", "3000.1.1"), status["job"])
            self.assertIn("yt-dlp-ejs 0.9.0", status["job"]["output"])
            too_old = {"name": "Node.js", "version": "20.17.0"}
            self.assertEqual(status["javascript"], {"runtime": None, "tooOld": too_old, "part": True})

            self._publish("yt-dlp", "3000.2.2", {**_package("3000.2.2"), "yt_dlp/__init__.py": "import not_in_this_app"}, fits)
            broken = self._update()
            self._publish("yt-dlp", "3000.3.3", _package("3000.3.3"), fits)
            self.wheels[f"{FILES}yt-dlp-3000.3.3.whl"] += b"changed on the way"
            damaged = self._update("3000.3.3")
            for status in (broken, damaged):
                self.assertEqual((status["job"]["status"], status["version"]), ("failed", "3000.1.1"), status["job"])

            self._publish("yt-dlp", "3000.4.4", _package("3000.4.4", node="24.1.0"), fits)
            reading = threading.Thread(target=self._read_which_one_until_it_changes)
            reading.start()
            status = self._update()
            reading.join()
            self.assertEqual((status["job"]["status"], status["version"]), ("completed", "3000.4.4"), status["job"])
            self.assertEqual(status["javascript"]["runtime"]["version"], "24.1.0")

    def _read_which_one_until_it_changes(self):
        """As a page that is open does. Windows replaces no file while somebody reads it."""
        from app.core import settings

        copies, deadline = settings.runtimes_dir / "yt-dlp", time.monotonic() + 40
        with open(copies / "current", "rb"):
            while not (copies / "current.new").exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            time.sleep(0.2)


if __name__ == "__main__":
    unittest.main()
